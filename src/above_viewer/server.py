"""Threaded HTTP/1.1 dev server with RFC 9110 Range (206 Partial Content) support.

Serves the static OpenLayers web app from `web/`, streams dataset files from
every configured local directory in `datasets.json` (default: `above_tifs/` plus
optional root `*_cog.tif` fallback) via HTTP Range requests, and sets CORS
headers matching AWS S3 / Cloudflare R2.
"""

from __future__ import annotations

import email.utils
import hashlib
import http.server
import mimetypes
import re
import socketserver
import sys
from collections.abc import Iterable
from pathlib import Path
from urllib.parse import unquote, urlsplit

RANGE_RE = re.compile(r"^bytes=(\d*)-(\d*)$")

mimetypes.add_type("image/tiff", ".tif")
mimetypes.add_type("image/tiff", ".tiff")
mimetypes.add_type("application/json", ".json")
mimetypes.add_type("application/geo+json", ".geojson")
mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("text/css", ".css")


def _parse_range(header: str, file_size: int) -> tuple[int, int] | None:
    """Parse a single byte Range header; return (start, end) inclusive or None if invalid."""
    match = RANGE_RE.match(header.strip())
    if not match:
        return None
    start_str, end_str = match.groups()
    if start_str == "" and end_str == "":
        return None
    if start_str == "":
        suffix = int(end_str)
        if suffix <= 0:
            return None
        start = max(0, file_size - suffix)
        end = file_size - 1
    else:
        start = int(start_str)
        end = int(end_str) if end_str else file_size - 1
        if start >= file_size or end < start:
            return None
        end = min(end, file_size - 1)
    return start, end


def _is_within(path: Path, directory: Path) -> bool:
    try:
        path.resolve().relative_to(directory.resolve())
        return True
    except ValueError:
        return False


def make_handler(
    web_dir: Path,
    data_dir: Path | None = None,
    root_dir: Path | None = None,
    data_dirs: Iterable[Path] | None = None,
) -> type[http.server.BaseHTTPRequestHandler]:
    """Create an HTTP request handler bound to web_dir and one or more data dirs."""

    web_root = web_dir.resolve()
    repo_root = (root_dir or Path(".")).resolve()

    mounted_dirs: list[tuple[str, Path]] = []
    seen_prefixes: set[str] = set()
    raw_dirs: list[Path] = []
    if data_dir is not None:
        raw_dirs.append(data_dir)
    if data_dirs is not None:
        raw_dirs.extend(data_dirs)
    for d in raw_dirs:
        name = d.name
        if name and name not in seen_prefixes:
            seen_prefixes.add(name)
            mounted_dirs.append((f"{name}/", d.resolve()))

    class CogRangeHandler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _add_cors_headers(self) -> None:
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, HEAD, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Range, If-Range")
            self.send_header(
                "Access-Control-Expose-Headers",
                "Accept-Ranges, Content-Range, Content-Length, ETag",
            )

        def _resolve_file(self, url_path: str) -> Path | None:
            clean = unquote(urlsplit(url_path).path)
            if "\x00" in clean or not clean.startswith("/"):
                return None
            if clean == "/":
                clean = "/index.html"
            rel = clean.lstrip("/")

            # 1) Serve /<dataset_dir>/<file> from any configured dataset directory
            for prefix, mount_root in mounted_dirs:
                if rel.startswith(prefix):
                    candidate = (mount_root / rel[len(prefix) :]).resolve()
                    if _is_within(candidate, mount_root) and candidate.is_file():
                        return candidate
                    return None

            # 2) Serve static web app assets from web_dir
            candidate = (web_root / rel).resolve()
            if _is_within(candidate, web_root) and candidate.is_file():
                return candidate

            # 3) Allow root-level *_cog.tif fallback files
            if "/" not in rel and rel.lower().endswith((".tif", ".tiff")) and "_cog" in rel.lower():
                root_candidate = (repo_root / rel).resolve()
                if _is_within(root_candidate, repo_root) and root_candidate.is_file():
                    return root_candidate

            return None

        def handle_one_request(self) -> None:
            try:
                super().handle_one_request()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError):
                self.close_connection = True

        def do_OPTIONS(self) -> None:
            self.send_response(204)
            self._add_cors_headers()
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_HEAD(self) -> None:
            self._serve(send_body=False)

        def do_GET(self) -> None:
            self._serve(send_body=True)

        def _serve(self, send_body: bool) -> None:
            target = self._resolve_file(self.path)
            if target is None:
                body = b"Not Found"
                self.send_response(404)
                self._add_cors_headers()
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if send_body:
                    self.wfile.write(body)
                return

            stat = target.stat()
            file_size = stat.st_size
            ctype, _ = mimetypes.guess_type(target.name)
            if ctype is None:
                ctype = "application/octet-stream"
            elif ctype.startswith("text/") or ctype in (
                "application/json",
                "application/geo+json",
                "application/javascript",
            ):
                ctype = f"{ctype}; charset=utf-8"

            etag_src = f"{target.name}:{file_size}:{stat.st_mtime_ns}".encode()
            etag = f'"{hashlib.sha256(etag_src).hexdigest()[:16]}"'
            last_mod = email.utils.formatdate(stat.st_mtime, usegmt=True)

            range_header = self.headers.get("Range")
            if range_header:
                parsed = _parse_range(range_header, file_size)
                if parsed is None:
                    self.send_response(416)
                    self._add_cors_headers()
                    self.send_header("Content-Range", f"bytes */{file_size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                start, end = parsed
                length = end - start + 1
                self.send_response(206)
                self._add_cors_headers()
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
                self.send_header("Content-Length", str(length))
                self.send_header("ETag", etag)
                self.send_header("Last-Modified", last_mod)
                self.send_header("Cache-Control", "public, max-age=3600")
                self.end_headers()
            else:
                start = 0
                length = file_size
                self.send_response(200)
                self._add_cors_headers()
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(length))
                self.send_header("ETag", etag)
                self.send_header("Last-Modified", last_mod)
                if target.suffix.lower() in (".json", ".html", ".js", ".css"):
                    self.send_header("Cache-Control", "no-store")
                else:
                    self.send_header("Cache-Control", "public, max-age=3600")
                self.end_headers()

            if not send_body or length == 0:
                return

            remaining = length
            chunk_size = 64 * 1024
            try:
                with target.open("rb") as fh:
                    if start:
                        fh.seek(start)
                    while remaining > 0:
                        chunk = fh.read(min(chunk_size, remaining))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        remaining -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def log_message(self, format: str, *args: object) -> None:
            # Suppress noisy 206 tile requests so logs stay readable.
            if len(args) >= 2 and str(args[1]) == "206":
                return
            super().log_message(format, *args)

    return CogRangeHandler


class ThreadedHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def handle_error(self, request: object, client_address: object) -> None:
        exc = sys.exc_info()[1]
        if isinstance(
            exc, (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError)
        ):
            return
        super().handle_error(request, client_address)


def serve(
    web_dir: str | Path = "web",
    data_dir: str | Path = "above_tifs",
    root_dir: str | Path = ".",
    host: str = "127.0.0.1",
    port: int = 8080,
    data_dirs: Iterable[str | Path] | None = None,
) -> None:
    """Start the Range-capable local HTTP server."""
    mounted = [Path(p) for p in data_dirs] if data_dirs is not None else [Path(data_dir)]
    handler = make_handler(Path(web_dir), root_dir=Path(root_dir), data_dirs=mounted)
    for offset in range(10):
        try:
            with ThreadedHTTPServer((host, port + offset), handler) as httpd:
                actual = port + offset
                print(f"ABoVE Land Cover Viewer serving http://localhost:{actual}/")
                print(f"  Static web dir : {Path(web_dir).resolve()}")
                print(f"  Data dirs      : {', '.join(str(p.resolve()) for p in mounted)}")
                print("  HTTP 206 Range requests & CORS enabled.")
                print("Press Ctrl+C to stop.")
                try:
                    httpd.serve_forever()
                except KeyboardInterrupt:
                    print("\nStopped.")
                return
        except OSError:
            continue
    raise OSError(f"Could not bind any port in range {port}–{port + 9}")

"""Tests for the HTTP Range (206 Partial Content) dev server."""

from __future__ import annotations

import threading
import urllib.error
import urllib.request
from pathlib import Path

from above_viewer.server import ThreadedHTTPServer, _parse_range, make_handler


def test_parse_range() -> None:
    assert _parse_range("bytes=0-15", 100) == (0, 15)
    assert _parse_range("bytes=90-", 100) == (90, 99)
    assert _parse_range("bytes=-10", 100) == (90, 99)
    assert _parse_range("bytes=100-120", 100) is None
    assert _parse_range("bytes=20-10", 100) is None
    assert _parse_range("items=0-5", 100) is None


def test_server_range_and_cors(tmp_path: Path) -> None:
    web_dir = tmp_path / "web"
    data_dir = tmp_path / "above_tifs"
    web_dir.mkdir()
    data_dir.mkdir()
    (web_dir / "index.html").write_text("<h1>ok</h1>", encoding="utf-8")
    (data_dir / "ABoVE_1995_cog.tif").write_bytes(bytes(range(100)))
    (tmp_path / "Root_1996_cog.tif").write_bytes(b"ABCDEFGHIJ")

    handler = make_handler(web_dir=web_dir, data_dir=data_dir, root_dir=tmp_path)
    server = ThreadedHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{port}"

        with urllib.request.urlopen(f"{base}/") as resp:
            assert resp.status == 200
            assert resp.read() == b"<h1>ok</h1>"

        req = urllib.request.Request(
            f"{base}/above_tifs/ABoVE_1995_cog.tif",
            headers={"Range": "bytes=10-19"},
        )
        with urllib.request.urlopen(req) as resp:
            assert resp.status == 206
            assert resp.headers["Content-Range"] == "bytes 10-19/100"
            assert resp.headers["Access-Control-Allow-Origin"] == "*"
            assert resp.read() == bytes(range(10, 20))

        root_req = urllib.request.Request(
            f"{base}/Root_1996_cog.tif",
            headers={"Range": "bytes=2-5"},
        )
        with urllib.request.urlopen(root_req) as resp:
            assert resp.status == 206
            assert resp.read() == b"CDEF"

        bad_req = urllib.request.Request(
            f"{base}/above_tifs/ABoVE_1995_cog.tif",
            headers={"Range": "bytes=500-600"},
        )
        try:
            urllib.request.urlopen(bad_req)
            raise AssertionError("Expected HTTP 416")
        except urllib.error.HTTPError as err:
            assert err.code == 416
    finally:
        server.shutdown()
        server.server_close()


def test_server_suppresses_client_reset_errors(tmp_path: Path, capsys) -> None:
    import socket
    import struct
    import time

    web_dir = tmp_path / "web"
    data_dir = tmp_path / "above_tifs"
    web_dir.mkdir()
    data_dir.mkdir()
    (web_dir / "index.html").write_text("<h1>ok</h1>", encoding="utf-8")

    handler = make_handler(web_dir=web_dir, data_dir=data_dir, root_dir=tmp_path)
    server = ThreadedHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        sock = socket.create_connection(("127.0.0.1", port))
        sock.sendall(b"GET / HTTP/1.1\r\nHost: localhost\r\n\r\n")
        sock.recv(1024)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        sock.close()
        time.sleep(0.1)
    finally:
        server.shutdown()
        server.server_close()

    captured = capsys.readouterr()
    assert "ConnectionResetError" not in captured.err
    assert "Exception occurred" not in captured.err


def test_server_mounts_multiple_dataset_dirs(tmp_path: Path) -> None:
    web_dir = tmp_path / "web"
    veg_dir = tmp_path / "above_tifs"
    fire_dir = tmp_path / "fire_perimeters"
    for d in (web_dir, veg_dir, fire_dir):
        d.mkdir()
    (veg_dir / "v_1995_cog.tif").write_bytes(b"0123456789")
    (fire_dir / "f_2004.geojson").write_text('{"type":"FeatureCollection","features":[]}')

    handler = make_handler(web_dir=web_dir, root_dir=tmp_path, data_dirs=[veg_dir, fire_dir])
    server = ThreadedHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{port}"
        with urllib.request.urlopen(f"{base}/fire_perimeters/f_2004.geojson") as resp:
            assert resp.status == 200
            assert "geo+json" in resp.headers["Content-Type"]
        req = urllib.request.Request(
            f"{base}/above_tifs/v_1995_cog.tif",
            headers={"Range": "bytes=2-5"},
        )
        with urllib.request.urlopen(req) as resp:
            assert resp.status == 206
            assert resp.read() == b"2345"
    finally:
        server.shutdown()
        server.server_close()

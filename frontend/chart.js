/**
 * Config-driven SVG time-series chart supporting both:
 *  - categorical step plots (any dynamic set of class IDs)
 *  - continuous line plots (any valueRange + unit + colorRamp)
 */

export function computeAxisYears(years, maxTicks = 6) {
  if (!years.length) return [];
  const yMin = years[0];
  const yMax = years[years.length - 1];
  const span = yMax - yMin;
  if (span <= maxTicks) return [...years];
  const rawStep = Math.ceil(span / (maxTicks - 1));
  const step = Math.max(1, rawStep);
  const out = [yMin];
  for (let y = yMin + step; y < yMax; y += step) {
    out.push(y);
  }
  if (out[out.length - 1] !== yMax) out.push(yMax);
  return out;
}

function escapeXml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function sampleRampColor(colorRamp, value) {
  if (!Array.isArray(colorRamp) || colorRamp.length === 0) return "#1d5b4c";
  if (value <= colorRamp[0][0]) {
    const c = colorRamp[0][1];
    return `rgb(${c[0]}, ${c[1]}, ${c[2]})`;
  }
  for (let i = 1; i < colorRamp.length; i++) {
    const [v0, c0] = colorRamp[i - 1];
    const [v1, c1] = colorRamp[i];
    if (value <= v1) {
      const t = (value - v0) / Math.max(1e-9, v1 - v0);
      const r = Math.round(c0[0] + (c1[0] - c0[0]) * t);
      const g = Math.round(c0[1] + (c1[1] - c0[1]) * t);
      const b = Math.round(c0[2] + (c1[2] - c0[2]) * t);
      return `rgb(${r}, ${g}, ${b})`;
    }
  }
  const last = colorRamp[colorRamp.length - 1][1];
  return `rgb(${last[0]}, ${last[1]}, ${last[2]})`;
}

export function renderTimeSeriesChart(svg, wrapEl, opts) {
  const {
    dataset,
    years,
    availableYears,
    activeYear,
    hoverYear,
    values,
    classesById,
    hasSelection,
  } = opts;

  const rect = wrapEl.getBoundingClientRect();
  const W = Math.max(300, Math.round(rect.width || 520));
  const H = Math.max(210, Math.round(rect.height || 270));
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);

  if (!years.length) {
    svg.innerHTML = "";
    return;
  }

  const yMin = years[0];
  const yMax = years[years.length - 1];
  const span = Math.max(1, yMax - yMin);
  const isContinuous = dataset?.dataKind === "continuous";

  const pad = { top: 24, right: 16, bottom: 28, left: isContinuous ? 52 : 74 };
  const plotW = W - pad.left - pad.right;
  const plotH = H - pad.top - pad.bottom;

  let vMin = 0;
  let vMax = 15;
  let sortedClasses = [];
  if (isContinuous) {
    const vr = dataset.valueRange || [0, 100];
    vMin = vr[0];
    vMax = vr[1];
  } else {
    sortedClasses = (dataset?.classes || []).slice().sort((a, b) => a.id - b.id);
    if (sortedClasses.length) {
      vMin = sortedClasses[0].id;
      vMax = sortedClasses[sortedClasses.length - 1].id;
    }
  }
  const vSpan = Math.max(1e-9, vMax - vMin);

  const xOf = (year) => pad.left + ((year - yMin) / span) * plotW;
  const yOf = (val) => pad.top + ((vMax - val) / vSpan) * plotH;
  const stepW = plotW / span;

  const parts = [
    '<defs><pattern id="gapHatch" width="6" height="6" patternTransform="rotate(45)" patternUnits="userSpaceOnUse">' +
      '<rect width="6" height="6" fill="#f8fafc"/>' +
      '<line x1="0" y1="0" x2="0" y2="6" stroke="#e2e8f0" stroke-width="2"/></pattern></defs>',
    `<rect x="${pad.left}" y="${pad.top}" width="${plotW}" height="${plotH}" fill="#ffffff" stroke="#d5dde6" stroke-width="1"/>`,
  ];

  // Hatching for years without data in the focused dataset
  for (const yr of years) {
    if (!availableYears.has(yr)) {
      const cx = xOf(yr);
      parts.push(
        `<rect x="${(cx - stepW * 0.45).toFixed(1)}" y="${pad.top}" width="${(stepW * 0.9).toFixed(1)}" height="${plotH}" fill="url(#gapHatch)" opacity="0.75"/>`
      );
    }
  }

  // Y-axis gridlines & labels
  if (isContinuous) {
    const ticks = 5;
    for (let i = 0; i <= ticks; i++) {
      const val = vMin + (vSpan * i) / ticks;
      const y = yOf(val);
      const dec = dataset.decimals ?? 1;
      parts.push(
        `<line x1="${pad.left}" y1="${y.toFixed(1)}" x2="${W - pad.right}" y2="${y.toFixed(1)}" ` +
          `stroke="${i === 0 || i === ticks ? "#cbd5e1" : "#edf1f5"}" stroke-width="${i === 0 || i === ticks ? 1 : 0.75}"/>`
      );
      parts.push(
        `<text x="${pad.left - 8}" y="${(y + 3.2).toFixed(1)}" text-anchor="end" font-size="9.5" ` +
          `fill="#475569" font-family="ui-monospace, SFMono-Regular, Menlo, monospace">${val.toFixed(dec)}</text>`
      );
    }
  } else {
    for (const cls of sortedClasses) {
      const v = cls.id;
      const y = yOf(v);
      parts.push(
        `<line x1="${pad.left}" y1="${y.toFixed(1)}" x2="${W - pad.right}" y2="${y.toFixed(1)}" ` +
          `stroke="${v % 5 === 0 ? "#cbd5e1" : "#edf1f5"}" stroke-width="${v % 5 === 0 ? 1 : 0.75}"/>`
      );
      if (v > 0) {
        parts.push(
          `<rect x="${pad.left - 13}" y="${(y - 3.5).toFixed(1)}" width="7" height="7" rx="1.5" fill="${cls.color}"/>`
        );
      }
      const lbl = escapeXml(`${v} ${cls.short || cls.label}`);
      parts.push(
        `<text x="${pad.left - 16}" y="${(y + 3.2).toFixed(1)}" text-anchor="end" font-size="9.5" ` +
          `fill="${v === 0 ? "#94a3b8" : "#475569"}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace">${lbl}</text>`
      );
    }
  }

  // Dynamic X-axis year ticks
  const axisYears = new Set(computeAxisYears(years, 6));
  for (const yr of years) {
    const major = axisYears.has(yr) || availableYears.has(yr);
    if (!major && yr % 2 !== 0) continue;
    const x = xOf(yr);
    parts.push(
      `<line x1="${x.toFixed(1)}" y1="${pad.top + plotH}" x2="${x.toFixed(1)}" y2="${pad.top + plotH + (axisYears.has(yr) ? 5 : 3)}" stroke="#94a3b8"/>`
    );
    if (axisYears.has(yr)) {
      parts.push(
        `<text x="${x.toFixed(1)}" y="${H - 9}" text-anchor="middle" font-size="10" fill="#475569" font-family="ui-monospace, SFMono-Regular, Menlo, monospace">${yr}</text>`
      );
    }
  }

  // Active year highlight band
  const ax = xOf(activeYear);
  const activeOk = availableYears.has(activeYear);
  parts.push(
    `<rect x="${(ax - Math.max(4, stepW * 0.48)).toFixed(1)}" y="${pad.top}" width="${Math.max(8, stepW * 0.96).toFixed(1)}" height="${plotH}" ` +
      `fill="${activeOk ? "rgba(29, 91, 76, 0.14)" : "rgba(100, 116, 139, 0.12)"}"/>`
  );
  parts.push(
    `<line x1="${ax.toFixed(1)}" y1="${pad.top}" x2="${ax.toFixed(1)}" y2="${pad.top + plotH}" ` +
      `stroke="${activeOk ? "#1d5b4c" : "#64748b"}" stroke-width="1.6" stroke-dasharray="4 3"/>`
  );

  // Series line + points
  if (hasSelection && values) {
    let pathD = "";
    let prevPt = null;
    for (const yr of years) {
      const v = values.get(yr);
      if (v === null || v === undefined) {
        prevPt = null;
        continue;
      }
      const x = xOf(yr);
      const y = yOf(Math.max(vMin, Math.min(vMax, v)));
      if (!prevPt) {
        pathD += `M ${x.toFixed(1)} ${y.toFixed(1)}`;
      } else if (isContinuous) {
        pathD += ` L ${x.toFixed(1)} ${y.toFixed(1)}`;
      } else {
        pathD += ` L ${x.toFixed(1)} ${prevPt.y.toFixed(1)} L ${x.toFixed(1)} ${y.toFixed(1)}`;
      }
      prevPt = { x, y };
    }
    if (pathD) {
      parts.push(
        `<path d="${pathD}" fill="none" stroke="#334155" stroke-width="2" stroke-linejoin="round" opacity="0.72"/>`
      );
    }

    for (const yr of years) {
      const v = values.get(yr);
      if (v === null || v === undefined) continue;
      const x = xOf(yr);
      const y = yOf(Math.max(vMin, Math.min(vMax, v)));
      const fill = isContinuous
        ? sampleRampColor(dataset.colorRamp, v)
        : v === 0
        ? "#cbd5e1"
        : classesById.get(v)?.color || "#475569";

      if (yr === activeYear) {
        parts.push(`<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="11" fill="${fill}" opacity="0.24"/>`);
        parts.push(`<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="6.5" fill="${fill}" stroke="#0f172a" stroke-width="2.2"/>`);
      } else {
        const r = yr === hoverYear ? 5.5 : 4;
        parts.push(`<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${r}" fill="${fill}" stroke="#ffffff" stroke-width="1.4"/>`);
      }
    }

    const av = values.get(activeYear);
    let pillText;
    if (!activeOk) {
      pillText = `${activeYear}: no data`;
    } else if (av === null || av === undefined) {
      pillText = `${activeYear}: loading…`;
    } else if (isContinuous) {
      const dec = dataset.decimals ?? 1;
      const unit = dataset.unit ? ` ${dataset.unit}` : "";
      pillText = `${activeYear}: ${av.toFixed(dec)}${unit}`;
    } else {
      const cls = classesById.get(av);
      pillText = `${activeYear}: ${av} ${cls ? cls.short || cls.label : ""}`;
    }
    const pillW = pillText.length * 6.4 + 14;
    const pillX = Math.max(pad.left, Math.min(W - pad.right - pillW, ax - pillW / 2));
    parts.push(
      `<rect x="${pillX.toFixed(1)}" y="3" width="${pillW.toFixed(1)}" height="17" rx="4" fill="${activeOk ? "#1d5b4c" : "#64748b"}"/>`
    );
    parts.push(
      `<text x="${(pillX + pillW / 2).toFixed(1)}" y="14.5" text-anchor="middle" font-size="10" font-weight="700" fill="#ffffff" font-family="ui-monospace, SFMono-Regular, Menlo, monospace">${escapeXml(pillText)}</text>`
    );
  } else {
    const pillText = activeOk ? `${activeYear}` : `${activeYear} (no data)`;
    const pillW = pillText.length * 6.4 + 16;
    const pillX = Math.max(pad.left, Math.min(W - pad.right - pillW, ax - pillW / 2));
    parts.push(
      `<rect x="${pillX.toFixed(1)}" y="3" width="${pillW.toFixed(1)}" height="17" rx="4" fill="${activeOk ? "#1d5b4c" : "#64748b"}"/>`
    );
    parts.push(
      `<text x="${(pillX + pillW / 2).toFixed(1)}" y="14.5" text-anchor="middle" font-size="10" font-weight="700" fill="#ffffff" font-family="ui-monospace, SFMono-Regular, Menlo, monospace">${escapeXml(pillText)}</text>`
    );
    const prompt = isContinuous
      ? "Click any location to plot values over time"
      : `Click any location to plot values (${vMin}–${vMax})`;
    parts.push(
      `<text x="${pad.left + plotW / 2}" y="${pad.top + plotH / 2}" text-anchor="middle" font-size="12" fill="#64748b" font-weight="600">${escapeXml(prompt)}</text>`
    );
  }

  svg.innerHTML = parts.join("");
  svg._geom = { pad, plotW, yMin, yMax, span };
}

export function yearFromChartEvent(svg, evt) {
  const g = svg._geom;
  if (!g) return null;
  const rect = svg.getBoundingClientRect();
  const x = evt.clientX - rect.left;
  const t = (x - g.pad.left) / g.plotW;
  if (t < -0.02 || t > 1.02) return null;
  return Math.max(g.yMin, Math.min(g.yMax, Math.round(g.yMin + t * g.span)));
}

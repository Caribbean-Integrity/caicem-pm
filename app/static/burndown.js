// Budget burndown chart for the Finance page. Plain SVG, no libraries.
// series: [{date: "2026-12-01", planned: 1234, actual: 1200 | null}, ...]
function drawBurndown(figure, series, opts) {
  const area = figure.querySelector(".chart-area");
  const tip = figure.querySelector(".chart-tip");
  const PLANNED = "#5f4fa0", ACTUAL = "#b8860b", INK = "#1d1828", MUTED = "#6a6474", GRID = "#ebe7dc";
  const cur = opts.currency || "$";
  // Words and date style come from the page, so the chart follows the visitor's language.
  const WORDS = Object.assign({today: "Today", planned: "Planned", actual: "Actual",
    planned_remaining: "Planned remaining", actual_remaining: "Actual remaining",
    work_remaining: "Work remaining", chart: "Planned versus actual budget remaining over time"}, opts.words || {});
  const locale = opts.locale || undefined;
  const money = v => (v < 0 ? "-" : "") + cur + Math.abs(Math.round(v)).toLocaleString("en-US");
  const short = v => {
    const a = Math.abs(v);
    const s = a >= 1e6 ? (a / 1e6).toFixed(1).replace(/\.0$/, "") + "M" : a >= 1e3 ? Math.round(a / 1e3) + "k" : Math.round(a);
    return (v < 0 ? "-" : "") + cur + s;
  };
  const fmtDate = iso => new Date(iso + "T00:00:00").toLocaleDateString(locale, {month: "short", day: "numeric"});
  const NS = "http://www.w3.org/2000/svg";
  const el = (tag, attrs, parent) => {
    const n = document.createElementNS(NS, tag);
    for (const k in attrs) n.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(n);
    return n;
  };

  function render() {
    area.innerHTML = "";
    const W = Math.max(320, area.clientWidth), H = W < 560 ? 240 : 300;
    const m = {top: 16, right: W < 560 ? 16 : 150, bottom: 30, left: 60};
    const iw = W - m.left - m.right, ih = H - m.top - m.bottom;
    const values = series.flatMap(p => [p.planned, p.actual]).filter(v => v !== null);
    values.push(opts.workRemaining, 0);
    let lo = Math.min(...values), hi = Math.max(...values);
    if (hi === lo) hi = lo + 1;
    const n = series.length - 1;
    const x = i => m.left + (i / n) * iw;
    const y = v => m.top + (1 - (v - lo) / (hi - lo)) * ih;

    const svg = el("svg", {viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: "img",
      "aria-label": WORDS.chart}, area);

    // Grid and y-axis labels (4 steps)
    for (let k = 0; k <= 4; k++) {
      const v = lo + (hi - lo) * k / 4, yy = y(v);
      el("line", {x1: m.left, x2: m.left + iw, y1: yy, y2: yy, stroke: GRID, "stroke-width": 1}, svg);
      el("text", {x: m.left - 8, y: yy + 4, "text-anchor": "end", "font-size": 11, fill: MUTED}, svg).textContent = short(v);
    }
    // x-axis labels (about 5)
    const steps = Math.min(5, n);
    for (let k = 0; k <= steps; k++) {
      const i = Math.round(n * k / steps);
      el("text", {x: x(i), y: H - 8, "text-anchor": k === 0 ? "start" : k === steps ? "end" : "middle",
        "font-size": 11, fill: MUTED}, svg).textContent = fmtDate(series[i].date);
    }

    // Today line
    const todayIdx = series.findIndex(p => p.date === opts.today);
    if (todayIdx >= 0) {
      el("line", {x1: x(todayIdx), x2: x(todayIdx), y1: m.top, y2: m.top + ih, stroke: MUTED,
        "stroke-width": 1, "stroke-dasharray": "2 3"}, svg);
      el("text", {x: x(todayIdx) + 4, y: m.top + 10, "font-size": 11, fill: MUTED}, svg).textContent = WORDS.today;
    }

    const path = key => series.map((p, i) => p[key] === null ? null : `${x(i)},${y(p[key])}`)
      .filter(Boolean).map((pt, i) => (i ? "L" : "M") + pt).join(" ");
    el("path", {d: path("planned"), fill: "none", stroke: PLANNED, "stroke-width": 2,
      "stroke-dasharray": "6 4", "stroke-linejoin": "round"}, svg);
    el("path", {d: path("actual"), fill: "none", stroke: ACTUAL, "stroke-width": 2, "stroke-linejoin": "round"}, svg);

    // Direct labels at the line ends (wide screens only; the legend covers narrow ones)
    const lastActual = series.map((p, i) => [p, i]).filter(([p]) => p.actual !== null).pop();
    if (m.right > 100) {
      el("text", {x: x(n) + 8, y: y(series[n].planned) + 4, "font-size": 12, fill: INK}, svg).textContent = WORDS.planned;
      if (lastActual) {
        el("text", {x: x(lastActual[1]) + 8, y: y(lastActual[0].actual) + (lastActual[1] === n ? 18 : 4),
          "font-size": 12, fill: INK}, svg).textContent = WORDS.actual + " " + short(lastActual[0].actual);
      }
    }

    // Earned value marker: work remaining today, drawn as a brand diamond
    if (todayIdx >= 0) {
      const cx = x(todayIdx), cy = y(opts.workRemaining), r = 7;
      el("polygon", {points: `${cx},${cy - r} ${cx + r},${cy} ${cx},${cy + r} ${cx - r},${cy}`,
        fill: INK, stroke: "#fff", "stroke-width": 2}, svg);
    }

    // Hover: crosshair + readout
    const cross = el("line", {y1: m.top, y2: m.top + ih, stroke: INK, "stroke-width": 1, opacity: 0}, svg);
    const dotP = el("circle", {r: 4, fill: PLANNED, stroke: "#fff", "stroke-width": 2, opacity: 0}, svg);
    const dotA = el("circle", {r: 4, fill: ACTUAL, stroke: "#fff", "stroke-width": 2, opacity: 0}, svg);
    const hit = el("rect", {x: m.left, y: m.top, width: iw, height: ih, fill: "transparent"}, svg);
    const show = evt => {
      const box = svg.getBoundingClientRect();
      const px = (evt.clientX - box.left) * (W / box.width);
      const i = Math.max(0, Math.min(n, Math.round(((px - m.left) / iw) * n)));
      const p = series[i];
      cross.setAttribute("x1", x(i)); cross.setAttribute("x2", x(i)); cross.setAttribute("opacity", 0.35);
      dotP.setAttribute("cx", x(i)); dotP.setAttribute("cy", y(p.planned)); dotP.setAttribute("opacity", 1);
      if (p.actual !== null) { dotA.setAttribute("cx", x(i)); dotA.setAttribute("cy", y(p.actual)); dotA.setAttribute("opacity", 1); }
      else dotA.setAttribute("opacity", 0);
      tip.hidden = false;
      tip.innerHTML = `<strong>${fmtDate(p.date)}</strong>` +
        `<span><i style="background:${PLANNED}"></i>${WORDS.planned_remaining} ${money(p.planned)}</span>` +
        (p.actual !== null ? `<span><i style="background:${ACTUAL}"></i>${WORDS.actual_remaining} ${money(p.actual)}</span>` : "") +
        (i === todayIdx ? `<span><i style="background:${INK}"></i>${WORDS.work_remaining} ${money(opts.workRemaining)}</span>` : "");
      const left = (x(i) / W) * box.width;
      tip.style.left = Math.min(box.width - tip.offsetWidth - 4, Math.max(4, left + 12)) + "px";
    };
    const hide = () => { tip.hidden = true; [cross, dotP, dotA].forEach(n => n.setAttribute("opacity", 0)); };
    hit.addEventListener("pointermove", show);
    hit.addEventListener("pointerdown", show);
    hit.addEventListener("pointerleave", hide);
  }

  render();
  let t;
  window.addEventListener("resize", () => { clearTimeout(t); t = setTimeout(render, 150); });
}

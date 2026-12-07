// 報表互動：深色模式、圖表（原生 SVG）、表格檢視、ticket 篩選。不依賴任何外部套件。
(function () {
  "use strict";
  const data = JSON.parse(document.getElementById("report-data").textContent);
  const SVG = "http://www.w3.org/2000/svg";

  // ------------------------------------------------------------ 共用
  function el(tag, attrs, parent) {
    const node = document.createElementNS(SVG, tag);
    for (const [k, v] of Object.entries(attrs || {})) node.setAttribute(k, v);
    if (parent) parent.appendChild(node);
    return node;
  }
  function text(parent, x, y, str, cls, anchor) {
    const t = el("text", { x, y, class: cls, "text-anchor": anchor || "start" }, parent);
    t.textContent = str;
    return t;
  }
  function niceStep(max, count) {
    const raw = Math.max(max, 1) / count;
    const mag = Math.pow(10, Math.floor(Math.log10(raw)));
    const norm = raw / mag;
    return (norm <= 1 ? 1 : norm <= 2 ? 2 : norm <= 5 ? 5 : 10) * mag;
  }
  function yTicks(max) {
    const step = niceStep(max, 4);
    const top = Math.max(step, Math.ceil(max / step) * step);
    const ticks = [];
    for (let v = 0; v <= top + 1e-9; v += step) ticks.push(v);
    return { top, ticks };
  }
  // 圓角在資料端（上方）、底部方角的長條
  function columnPath(x, y, w, h) {
    const r = Math.min(4, w / 2, h);
    return `M${x},${y + h}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h}Z`;
  }

  // ------------------------------------------------------------ tooltip（只用 textContent）
  const tip = document.createElement("div");
  tip.className = "tooltip";
  tip.hidden = true;
  tip.setAttribute("role", "status");
  document.body.appendChild(tip);

  function showTip(evt, title, rows, note) {
    tip.replaceChildren();
    const t = document.createElement("div");
    t.className = "tt-title";
    t.textContent = title;
    tip.appendChild(t);
    for (const r of rows) {
      const row = document.createElement("div");
      row.className = "tt-row";
      if (r.cls) {
        const key = document.createElement("span");
        key.className = "line-key " + r.cls;
        row.appendChild(key);
      }
      const v = document.createElement("strong");
      v.textContent = r.value;
      row.appendChild(v);
      const l = document.createElement("span");
      l.textContent = r.label;
      row.appendChild(l);
      tip.appendChild(row);
    }
    if (note) {
      const n = document.createElement("div");
      n.className = "tt-note";
      n.textContent = note;
      tip.appendChild(n);
    }
    tip.hidden = false;
    let x, y;
    if (evt.clientX !== undefined && evt.type !== "focus") {
      x = evt.clientX; y = evt.clientY;
    } else {
      const box = evt.target.getBoundingClientRect();
      x = box.left + box.width / 2; y = box.top;
    }
    const w = tip.offsetWidth, h = tip.offsetHeight;
    tip.style.left = Math.min(x + 14, window.innerWidth - w - 8) + "px";
    tip.style.top = Math.max(8, y - h - 12) + "px";
  }
  function hideTip() { tip.hidden = true; }

  // ------------------------------------------------------------ 圖一：每週完成與新進（分組長條）
  function drawThroughput() {
    const fig = document.getElementById("chart-throughput");
    const plot = fig.querySelector(".plot");
    plot.replaceChildren();
    const rows = data.history;
    if (!rows.length) return;
    const W = plot.clientWidth, H = 240;
    const m = { t: 18, r: 8, b: 28, l: 32 };
    const pw = W - m.l - m.r, ph = H - m.t - m.b;
    const series = [
      { key: "completed", label: "完成", cls: "s1" },
      { key: "created", label: "新進", cls: "s2" },
    ];
    const max = Math.max(...rows.map(r => Math.max(r.completed, r.created)));
    const { top, ticks } = yTicks(max);
    const y = v => m.t + ph - (v / top) * ph;
    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, height: H }, plot);

    for (const t of ticks) {
      el("line", { x1: m.l, x2: W - m.r, y1: y(t), y2: y(t), class: t === 0 ? "axis-line" : "grid-line" }, svg);
      text(svg, m.l - 6, y(t) + 4, String(t), "tick", "end");
    }
    const band = pw / rows.length;
    const barW = Math.min(24, (band * 0.72 - 2) / 2);
    const labelEvery = band < 34 ? 2 : 1;
    rows.forEach((r, i) => {
      const cx = m.l + band * i + band / 2;
      series.forEach((s, j) => {
        const v = r[s.key];
        const x = j === 0 ? cx - 1 - barW : cx + 1; // 兩條之間 2px 間隔
        if (v > 0) el("path", { d: columnPath(x, y(v), barW, y(0) - y(v)), class: s.cls }, svg);
        if (i === rows.length - 1) text(svg, x + barW / 2, y(v) - 4, String(v), "data-label", "middle");
      });
      if ((rows.length - 1 - i) % labelEvery === 0) {
        text(svg, cx, H - 8, r.week.split("-")[1], "tick", "middle");
      }
      const hit = el("rect", { x: m.l + band * i, y: m.t, width: band, height: ph, class: "band-hit", tabindex: 0,
        "aria-label": `${r.week}：完成 ${r.completed}，新進 ${r.created}` }, svg);
      const show = evt => showTip(evt, `${r.week}（${r.start} 起）`,
        series.map(s => ({ cls: s.cls + "-bg", value: String(r[s.key]), label: s.label })));
      hit.addEventListener("pointermove", show);
      hit.addEventListener("focus", show);
      hit.addEventListener("pointerleave", hideTip);
      hit.addEventListener("blur", hideTip);
    });
  }

  // ------------------------------------------------------------ 圖二：cycle time 散布圖
  function drawCycle() {
    const fig = document.getElementById("chart-cycle");
    const plot = fig.querySelector(".plot");
    plot.replaceChildren();
    const pts = data.cycle_scatter.map(p => ({ ...p, t: new Date(p.resolved).getTime() }));
    if (!pts.length) return;
    const W = plot.clientWidth, H = 240;
    const m = { t: 18, r: 80, b: 28, l: 32 };
    const pw = W - m.l - m.r, ph = H - m.t - m.b;
    const end = new Date(data.period.end + "T23:59").getTime();
    const start = end - data.settings.history_weeks * 7 * 86400000;
    const ref = data.cycle_reference;
    const { top, ticks } = yTicks(Math.max(...pts.map(p => p.cycle_days), ref.p85 || 0));
    const x = t => m.l + ((t - start) / (end - start)) * pw;
    const y = v => m.t + ph - (v / top) * ph;
    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, height: H }, plot);

    for (const t of ticks) {
      el("line", { x1: m.l, x2: m.l + pw, y1: y(t), y2: y(t), class: t === 0 ? "axis-line" : "grid-line" }, svg);
      text(svg, m.l - 6, y(t) + 4, String(t), "tick", "end");
    }
    // x 軸：每兩週一個刻度
    for (let i = 0; i <= data.settings.history_weeks; i += 2) {
      const t = end - (data.settings.history_weeks - i) * 7 * 86400000;
      const d = new Date(t);
      text(svg, x(t), H - 8, `${d.getMonth() + 1}/${d.getDate()}`, "tick", "middle");
    }
    // 參考線：中位數與 85 百分位，直接標在右側
    for (const [k, label] of [["p50", "中位數"], ["p85", "85%"]]) {
      if (ref[k] == null) continue;
      el("line", { x1: m.l, x2: m.l + pw, y1: y(ref[k]), y2: y(ref[k]), class: "ref-line" }, svg);
      text(svg, m.l + pw + 6, y(ref[k]) + 4, `${label} ${ref[k]} 天`, "tick");
    }
    const dots = pts.map(p => {
      p.cx = x(p.t); p.cy = y(p.cycle_days);
      return el("circle", { cx: p.cx, cy: p.cy, r: 4, class: "dot" }, svg);
    });
    // 最近點 hover：不必精準指到 8px 的點
    const hit = el("rect", { x: m.l, y: m.t - 8, width: pw, height: ph + 16, fill: "transparent" }, svg);
    let active = null;
    hit.addEventListener("pointermove", evt => {
      const box = svg.getBoundingClientRect();
      const sx = W / box.width;
      const px = (evt.clientX - box.left) * sx, py = (evt.clientY - box.top) * sx;
      let best = -1, bestD = Infinity;
      pts.forEach((p, i) => {
        const d = (p.cx - px) ** 2 + (p.cy - py) ** 2;
        if (d < bestD) { bestD = d; best = i; }
      });
      if (active !== null) dots[active].classList.remove("active");
      if (best < 0 || bestD > 30 * 30) { active = null; hideTip(); return; }
      active = best;
      dots[best].classList.add("active");
      svg.appendChild(dots[best]); // 移到最上層
      const p = pts[best];
      showTip(evt, `${p.key}${p.commitment ? "｜" + p.commitment : ""}`,
        [{ value: `${p.cycle_days} 天`, label: "" }], `${p.summary}（${p.resolved.slice(0, 10)} 完成）`);
    });
    hit.addEventListener("pointerleave", () => {
      if (active !== null) dots[active].classList.remove("active");
      active = null;
      hideTip();
    });
  }

  function drawAll() { drawThroughput(); drawCycle(); }
  drawAll();
  let resizeTimer;
  window.addEventListener("resize", () => { clearTimeout(resizeTimer); resizeTimer = setTimeout(drawAll, 150); });

  // ------------------------------------------------------------ 表格檢視
  document.querySelectorAll(".table-toggle").forEach(btn => {
    btn.addEventListener("click", () => {
      const box = btn.nextElementSibling;
      box.hidden = !box.hidden;
      btn.setAttribute("aria-expanded", String(!box.hidden));
      btn.textContent = box.hidden ? "顯示表格" : "隱藏表格";
    });
  });

  // ------------------------------------------------------------ 深色模式
  const root = document.documentElement;
  const toggle = document.getElementById("theme-toggle");
  function isDark() {
    if (root.dataset.theme) return root.dataset.theme === "dark";
    return window.matchMedia("(prefers-color-scheme: dark)").matches;
  }
  function syncToggle() {
    toggle.textContent = isDark() ? "淺色模式" : "深色模式";
    toggle.setAttribute("aria-pressed", String(isDark()));
  }
  const requested = new URLSearchParams(location.search).get("theme");
  if (requested === "light" || requested === "dark") root.dataset.theme = requested;
  toggle.addEventListener("click", () => { root.dataset.theme = isDark() ? "light" : "dark"; syncToggle(); });
  syncToggle();

  // ------------------------------------------------------------ ticket 篩選
  const select = document.getElementById("f-commitment");
  const search = document.getElementById("f-search");
  const count = document.getElementById("f-count");
  const rows = Array.from(document.querySelectorAll("#ticket-rows tr"));
  function applyFilter() {
    const c = select.value, q = search.value.trim().toLowerCase();
    let shown = 0;
    for (const r of rows) {
      const okC = !c || (c === "__unplanned" ? r.dataset.unplanned === "true" : r.dataset.commitment === c);
      const okQ = !q || r.textContent.toLowerCase().includes(q);
      r.hidden = !(okC && okQ);
      if (!r.hidden) shown++;
    }
    count.textContent = `顯示 ${shown} / ${rows.length} 張`;
  }
  select.addEventListener("change", applyFilter);
  search.addEventListener("input", applyFilter);
  applyFilter();

  // 點承諾列 → 篩選本期完成的 ticket
  document.querySelectorAll("tr[data-commitment][tabindex]").forEach(tr => {
    const go = () => {
      const id = tr.dataset.commitment;
      if (!Array.from(select.options).some(o => o.value === id)) {
        const opt = document.createElement("option");
        opt.value = id;
        opt.textContent = id;
        select.appendChild(opt);
      }
      select.value = id;
      applyFilter();
      document.getElementById("tickets").scrollIntoView({ behavior: "smooth", block: "start" });
    };
    tr.addEventListener("click", go);
    tr.addEventListener("keydown", e => { if (e.key === "Enter") go(); });
  });
})();

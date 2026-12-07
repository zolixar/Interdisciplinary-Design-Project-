/* WareSync - draws the 5 x 5 grid (R5).
   Cells with their marker ID, blocked aisles, each robot's pickup (P) and drop (D),
   the path still to drive, cells a robot waits for (cell lock), the 5 virtual
   robots with their numbers, and the real robot's cell (dashed square, REAL).
   Robots glide from cell to cell (they stay in their own layer); the rest is redrawn each update. */
const WareMap = (() => {
  const C = 100;                                   // one cell in SVG units
  const NS = "http://www.w3.org/2000/svg";
  const COLORS = ["var(--r1)", "var(--r2)", "var(--r3)", "var(--r4)", "var(--r5)"];
  let svg, layer, botLayer, tapLayer, bots = {}, onCell = () => {}, n = 5;

  const el = (tag, attrs = {}, text) => {
    const e = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
    if (text !== undefined) e.textContent = text;
    return e;
  };
  const mid = c => [c[0] * C + C / 2, c[1] * C + C / 2];

  function init(svgEl, cellClick) {
    svg = svgEl;
    onCell = cellClick;
    svg.setAttribute("viewBox", "-4 -4 508 508");
    const defs = el("defs");
    const pat = el("pattern", {id: "hatch", width: 14, height: 14, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)"});
    pat.append(el("rect", {width: 14, height: 14, fill: "var(--zone)"}), el("line", {x1: 0, y1: 0, x2: 0, y2: 14, stroke: "var(--red)", "stroke-width": 5}));
    defs.append(pat);
    layer = el("g");
    botLayer = el("g");
    tapLayer = el("g");
    svg.append(defs, layer, botLayer, tapLayer);
  }

  function draw(sim, real) {
    if (!svg || !sim) return;
    n = sim.n;
    layer.replaceChildren();
    const blocked = new Set(sim.blocked.map(c => c.join(",")));
    // cells
    for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
      const isB = blocked.has(x + "," + y);
      layer.append(el("rect", {x: x * C, y: y * C, width: C, height: C, class: isB ? "map-cell map-blocked" : "map-cell"}));
      layer.append(el("text", {x: x * C + 8, y: y * C + 20, class: "map-id"}, y * n + x));
      if (isB) layer.append(el("text", {x: x * C + C / 2, y: y * C + C / 2 + 5, "text-anchor": "middle", class: "map-block-txt"}, "blocked"));
    }
    // paths still to drive
    sim.robots.forEach((r, i) => {
      if (r.path.length < 2) return;
      layer.append(el("polyline", {points: r.path.map(c => mid(c).join(",")).join(" "), class: "map-path", stroke: COLORS[i]}));
    });
    // pickup and drop targets
    sim.robots.forEach((r, i) => {
      if (r.done) return;
      const tgt = (c, label) => {
        const [cx, cy] = mid(c);
        layer.append(el("rect", {x: cx - 36, y: cy - 36, width: 72, height: 72, rx: 8, class: "map-target", stroke: COLORS[i]}));
        layer.append(el("text", {x: cx + 30, y: cy + 32, "text-anchor": "end", class: "map-target-txt", fill: COLORS[i]}, label + r.id));
      };
      if (!r.pod) tgt(r.pick, "P");
      tgt(r.drop, "D");
    });
    // cells a robot waits for (cell lock)
    sim.locked.forEach(l => {
      const [cx, cy] = mid(l.cell);
      layer.append(el("rect", {x: cx - 46, y: cy - 46, width: 92, height: 92, rx: 6, class: "map-lock"}));
      layer.append(el("text", {x: cx, y: cy - 30, "text-anchor": "middle", class: "map-lock-txt"}, "locked"));
    });
    // the real robot
    if (real) {
      const [cx, cy] = mid(real);
      layer.append(el("rect", {x: cx - 42, y: cy - 42, width: 84, height: 84, rx: 12, class: "map-real"}));
      layer.append(el("text", {x: cx, y: cy + 38, "text-anchor": "middle", class: "map-real-txt"}, "REAL"));
    }
    // the virtual robots (kept between updates so they glide)
    sim.robots.forEach((r, i) => {
      let g = bots[r.id];
      if (!g) {
        g = el("g", {class: "map-bot"});
        g.append(el("circle", {r: 28, fill: COLORS[i], stroke: "#fff", "stroke-width": 3}),
                 el("text", {y: 9, "text-anchor": "middle", class: "map-bot-num"}, r.id),
                 el("rect", {x: 14, y: -34, width: 20, height: 20, rx: 3, class: "map-pod"}),
                 el("circle", {r: 36, class: "map-late"}));
        bots[r.id] = g;
        botLayer.append(g);
      }
      const [cx, cy] = mid(r.cell);
      g.style.transform = `translate(${cx}px, ${cy}px)`;
      g.children[2].style.display = r.pod ? "" : "none";
      g.children[3].style.display = r.late ? "" : "none";
      g.setAttribute("aria-label", `Robot ${r.id}`);
    });
    // invisible tap targets on top (made once)
    if (!tapLayer.childElementCount) for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
      const t = el("rect", {x: x * C, y: y * C, width: C, height: C, class: "map-click"});
      t.append(el("title", {}, `Cell ${y * n + x}`));
      t.addEventListener("click", () => onCell([x, y]));
      tapLayer.append(t);
    }
  }

  return {init, draw, COLORS};
})();

// The map: every conversation is a small constellation, and those of one person lie together. It only looks; the play is where one works.

import {beginnings, isAlone, mark, shape, short} from "./graph.js";

const GAP = 70;             // between two linked lines
const SERIF = '"Palatino Linotype", Palatino, "Book Antiqua", Georgia, serif';
const COLOURS = {
  approved: ["#f2c85b", "#fff0c2"], open: ["#46536a", "#a9b8cc"], missing: ["#14181e", "#6c7889"],
  waits: ["#d9542b", "#ffb199"], fix: ["#7b62d6", "#cfc2ff"], source: ["#4a6572", "#a9c6d3"],
};
const HOW = {approved: "approved", open: "not approved yet", missing: "missing or out of date", waits: "waiting for you", fix: "with a note for the agent"};

// Where everything lies. The same graph always gives the same map.

/** Puts circles side by side, each as near to the middle as it still fits. Returns how far they reach. */
function pack(circles, wide = 1) {
  const step = Math.min(...circles.map(each => each.r)) / 2, placed = [];
  for (const circle of circles) {
    for (let turn = 0; ; turn += Math.min(0.5, 6 / Math.max(6, turn))) {
      const away = turn * step / 6;
      circle.x = Math.cos(turn) * away * wide;
      circle.y = Math.sin(turn) * away;
      if (placed.every(other => Math.hypot(other.x - circle.x, other.y - circle.y) >= other.r + circle.r)) break;
    }
    placed.push(circle);
  }
  const x = (Math.min(...circles.map(each => each.x - each.r)) + Math.max(...circles.map(each => each.x + each.r))) / 2;
  const y = (Math.min(...circles.map(each => each.y - each.r)) + Math.max(...circles.map(each => each.y + each.r))) / 2;
  for (const circle of circles) { circle.x -= x; circle.y -= y; }
  return Math.max(...circles.map(each => Math.hypot(each.x, each.y) + each.r));
}

/** One conversation around its own middle: in each part the beginning inside and what follows further out, and labels on the rim. */
function constellation(scene, lines) {
  const alone = scene.lines.filter(isAlone), parts = partsOf(scene, lines).map(part => arrange(part, lines));
  if (parts.length) pack(parts);
  for (const part of parts) for (const node of part.nodes) { node.x += part.x; node.y += part.y; }
  const nodes = parts.flatMap(part => part.nodes);
  let rim = nodes.length ? Math.max(...nodes.map(node => Math.hypot(node.x, node.y))) : -GAP * 0.7;
  for (let index = 0; index < alone.length;) {
    rim += GAP * 0.7;
    const room = Math.max(1, Math.floor(2 * Math.PI * rim / (GAP * 0.6))), here = Math.min(room, alone.length - index);
    for (let each = 0; each < here; each++) {
      const angle = Math.PI / 2 + (each - (here - 1) / 2) * (2 * Math.PI / room);
      nodes.push({line: alone[index++], x: Math.cos(angle) * rim, y: Math.sin(angle) * rim});
    }
  }
  return {scene, nodes, rim, r: rim + GAP * 0.75};
}

/** The lines of a conversation that hang together. Mostly that is one part. */
function partsOf(scene, lines) {
  const seen = new Set(), parts = [];
  for (const first of scene.lines) if (!isAlone(first) && !seen.has(first.id)) {
    const part = [first];
    seen.add(first.id);
    for (const line of part) for (const id of [...line.next, ...line.after]) {
      const other = lines.get(id);
      if (other.scene === scene && !seen.has(id)) { seen.add(id); part.push(other); }
    }
    parts.push(part);
  }
  return parts;
}

function arrange(part, lines) {
  const nodes = part.map(line => ({line, x: 0, y: 0})), by = new Map(nodes.map(node => [node.line.id, node]));
  const starts = beginnings({...part[0].scene, lines: part}), depth = new Map(starts.map(id => [id, 0])), queue = [...starts];
  for (const id of queue) for (const next of lines.get(id).next) if (by.has(next) && !depth.has(next)) { depth.set(next, depth.get(id) + 1); queue.push(next); }
  for (const id of by.keys()) if (!depth.has(id)) { depth.set(id, 1); queue.push(id); }
  const rings = [];
  for (const id of queue) (rings[depth.get(id)] ??= []).push(by.get(id));
  rings.forEach((ring, far) => ring.forEach((node, index) => {
    const angle = (index + 0.5 * (far % 2)) / ring.length * 2 * Math.PI - Math.PI / 2, away = (far + (starts.length > 1 ? 0.5 : 0)) * GAP;
    Object.assign(node, {x: Math.cos(angle) * away, y: Math.sin(angle) * away, inner: starts.includes(node.line.id)});
  }));
  relax(nodes, part.flatMap(line => line.next.filter(next => by.has(next)).map(next => [by.get(line.id), by.get(next)])));
  return {nodes, r: Math.max(...nodes.map(node => Math.hypot(node.x, node.y))) + GAP / 2, x: 0, y: 0};
}

/** Linked lines pull, all others push. */
function relax(nodes, links) {
  if (nodes.length < 3) return;
  for (let round = 0, heat = GAP / 3; round < 200; round++, heat *= 0.975) {
    for (const node of nodes) { node.dx = 0; node.dy = 0; }
    for (let a = 0; a < nodes.length; a++) for (let b = a + 1; b < nodes.length; b++) {
      const x = nodes[a].x - nodes[b].x || 0.01 * (a - b), y = nodes[a].y - nodes[b].y || 0.013 * (a + b), push = GAP * GAP / (x * x + y * y);
      nodes[a].dx += x * push; nodes[a].dy += y * push; nodes[b].dx -= x * push; nodes[b].dy -= y * push;
    }
    for (const [a, b] of links) {
      const x = a.x - b.x, y = a.y - b.y, pull = Math.hypot(x, y) / GAP;
      a.dx -= x * pull; a.dy -= y * pull; b.dx += x * pull; b.dy += y * pull;
    }
    for (const node of nodes) {
      const far = Math.hypot(node.dx, node.dy) || 1, go = Math.min(far, heat) / far;
      node.x += node.dx * go; node.y += node.dy * go;
    }
  }
  let near = Infinity;
  for (let a = 0; a < nodes.length; a++) for (let b = a + 1; b < nodes.length; b++) near = Math.min(near, Math.hypot(nodes[a].x - nodes[b].x, nodes[a].y - nodes[b].y));
  const size = Math.max(1, GAP * 0.8 / near), x = nodes.reduce((all, node) => all + node.x, 0) / nodes.length, y = nodes.reduce((all, node) => all + node.y, 0) / nodes.length;
  for (const node of nodes) { node.x = (node.x - x) * size; node.y = (node.y - y) * size; }
}

/** Conversations whose names begin alike, such as `smith_asks` and `smith_buys`, belong together. */
function layOut(texts, lines) {
  const families = new Map();
  for (const scene of texts.scenes) {
    const name = scene.id.split(/[_\-. ]/)[0];
    if (!families.has(name)) families.set(name, []);
    families.get(name).push(constellation(scene, lines));
  }
  const groups = [...families].map(([name, members]) => {
    if (members.length === 1) return {name: "", members: [Object.assign(members[0], {x: 0, y: 0})], r: members[0].r + GAP * 0.3, single: true};
    return {name, members, r: pack(members) + GAP * 0.6};
  });
  groups.sort((a, b) => b.r - a.r);
  if (groups.length) pack(groups, 1.5);
  const nodes = [];
  for (const group of groups) for (const star of group.members) {
    star.x += group.x; star.y += group.y;
    for (const node of star.nodes) { node.x += star.x; node.y += star.y; node.star = star; nodes.push(node); }
  }
  return {groups, stars: groups.flatMap(group => group.members), nodes, by: new Map(nodes.map(node => [node.line.id, node]))};
}

const sizeOf = node => isAlone(node.line) ? 7 : node.line.kind === "choice" ? 12 : node.inner ? 17 : 12;

export class WorldMap {
  constructor(root, open) {
    this.root = root;
    this.open = open;
    this.canvas = root.querySelector("canvas");
    this.pen = this.canvas.getContext("2d");
    this.card = root.querySelector(".card");
    this.input = root.querySelector("input");
    this.results = root.querySelector(".results");
    this.legend = root.querySelector(".legend");
    this.view = null;           // {x, y, scale}: what is in the middle, and how large
    this.found = null;          // IDs that are lit up by the search or the legend
    this.only = "";
    this.over = null;
    this.here = null;           // where the reader comes from
    this.glow = this.light();
    this.listen();
    new ResizeObserver(() => this.resize()).observe(this.canvas);
  }

  show(texts, lines) {
    const now = shape(texts);
    this.texts = texts;
    this.lines = lines;
    this.isSource = texts.language === texts.source;
    if (now !== this.shape) {
      this.shape = now;
      this.plan = layOut(texts, lines);
      this.home();
    } else {
      for (const node of this.plan.nodes) node.line = lines.get(node.line.id);
    }
    this.over = this.over && this.plan.by.get(this.over.line.id);
    this.search();
    this.showLegend();
  }

  // Moving about

  get size() { return {wide: this.canvas.clientWidth, high: this.canvas.clientHeight}; }

  home() {
    const {wide, high} = this.size, stars = this.plan.stars;
    if (!stars.length || !wide) { this.view = null; return; }
    const left = Math.min(...stars.map(each => each.x - each.r)), right = Math.max(...stars.map(each => each.x + each.r));
    const top = Math.min(...stars.map(each => each.y - each.r)), bottom = Math.max(...stars.map(each => each.y + each.r));
    this.least = Math.min(wide / (right - left), high / (bottom - top)) * 0.94;
    this.view = {x: (left + right) / 2, y: (top + bottom) / 2, scale: Math.min(this.least, 2)};
    this.later();
  }

  resize() {
    const sharp = devicePixelRatio || 1, {wide, high} = this.size;
    if (!wide) return;
    this.canvas.width = wide * sharp;
    this.canvas.height = high * sharp;
    if (!this.view && this.plan) this.home();
    this.later();
  }

  zoom(by, x = this.size.wide / 2, y = this.size.high / 2) {
    const {wide, high} = this.size, view = this.view, scale = Math.min(4.5, Math.max(Math.min(this.least, 2) * 0.8, view.scale * by));
    view.x += (x - wide / 2) * (1 / view.scale - 1 / scale);
    view.y += (y - high / 2) * (1 / view.scale - 1 / scale);
    view.scale = scale;
    this.later();
  }

  /** Flies to a line and shows what it says and what follows. */
  fly(id, scale = 1.9) {
    const node = this.plan.by.get(id);
    if (!node) return;
    if (!this.view) this.home();
    const from = {...this.view}, begin = performance.now(), calm = matchMedia("(prefers-reduced-motion: reduce)").matches || document.hidden;
    const to = {x: node.x, y: node.y, scale: Math.max(scale, from.scale)};
    const go = now => {
      const part = calm ? 1 : Math.min(1, (now - begin) / 450), soft = part * part * (3 - 2 * part);
      for (const each of ["x", "y", "scale"]) this.view[each] = from[each] + (to[each] - from[each]) * soft;
      this.draw();
      if (part < 1) this.flight = requestAnimationFrame(go);
      else this.point(node);
    };
    cancelAnimationFrame(this.flight);
    this.point(null);
    go(begin);
  }

  place(node) {
    const {wide, high} = this.size, view = this.view;
    return [(node.x - view.x) * view.scale + wide / 2, (node.y - view.y) * view.scale + high / 2];
  }

  nearest(x, y) {
    const {wide, high} = this.size, view = this.view, mapX = (x - wide / 2) / view.scale + view.x, mapY = (y - high / 2) / view.scale + view.y;
    let best = null, least = Math.max(20, 12 / view.scale);
    for (const node of this.plan.nodes) {
      const away = Math.hypot(node.x - mapX, node.y - mapY);
      if (away < least) { best = node; least = away; }
    }
    return best;
  }

  listen() {
    const canvas = this.canvas, at = event => { const box = canvas.getBoundingClientRect(); return [event.clientX - box.left, event.clientY - box.top]; };
    let drag = null;
    canvas.addEventListener("pointerdown", event => {
      if (!this.view || event.button) return;
      cancelAnimationFrame(this.flight);
      canvas.setPointerCapture(event.pointerId);
      drag = {x: event.clientX, y: event.clientY, moved: false};
    });
    canvas.addEventListener("pointermove", event => {
      if (!this.view) return;
      if (!drag) { this.point(this.nearest(...at(event))); return; }
      const x = event.clientX - drag.x, y = event.clientY - drag.y;
      if (!drag.moved && Math.hypot(x, y) < 5) return;
      if (!drag.moved) { drag.moved = true; this.point(null); canvas.classList.add("held"); }
      this.view.x -= x / this.view.scale;
      this.view.y -= y / this.view.scale;
      Object.assign(drag, {x: event.clientX, y: event.clientY});
      this.later();
    });
    canvas.addEventListener("pointerup", event => {
      const clicked = drag && !drag.moved ? this.nearest(...at(event)) : null;
      drag = null;
      canvas.classList.remove("held");
      if (clicked) this.open(clicked.line.id);
    });
    canvas.addEventListener("pointercancel", () => { drag = null; canvas.classList.remove("held"); });
    canvas.addEventListener("pointerleave", () => { if (!drag) this.point(null); });
    canvas.addEventListener("wheel", event => {
      event.preventDefault();
      if (!this.view) return;
      cancelAnimationFrame(this.flight);
      this.zoom(Math.exp(-event.deltaY * (event.deltaMode ? 0.05 : 0.0016)), ...at(event));
      this.point(this.nearest(...at(event)));
    }, {passive: false});
    canvas.addEventListener("keydown", event => {
      const go = {ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1]}[event.key];
      if (go && this.view) { this.view.x += go[0] * 80 / this.view.scale; this.view.y += go[1] * 80 / this.view.scale; this.later(); }
      else if (event.key === "+" || event.key === "=") this.zoom(1.3);
      else if (event.key === "-") this.zoom(1 / 1.3);
      else if (event.key === "Enter" && this.over) this.open(this.over.line.id);
      else return;
      event.preventDefault();
    });
    this.root.querySelector("[data-zoom=in]").addEventListener("click", () => this.zoom(1.5));
    this.root.querySelector("[data-zoom=out]").addEventListener("click", () => this.zoom(1 / 1.5));
    this.root.querySelector("[data-zoom=all]").addEventListener("click", () => this.home());
    this.input.addEventListener("input", () => { this.only = ""; this.search(); this.showLegend(); });
    this.input.addEventListener("keydown", event => {
      if (event.key === "Enter" && this.hits.length) {
        event.preventDefault();
        if (this.at >= 0 && event.ctrlKey) return this.open(this.hits[this.at].id);
        this.pick((this.at + (event.shiftKey ? -1 : 1) + this.hits.length) % this.hits.length);
      } else if (event.key === "ArrowDown" && this.results.firstChild) { event.preventDefault(); this.results.querySelector("button").focus(); }
      else if (event.key === "Escape") { this.input.value = ""; this.only = ""; this.search(); this.showLegend(); }
    });
  }

  // Searching

  search() {
    const words = this.input.value.trim().replace(/\s+/g, " ").toLocaleLowerCase();
    const has = text => text && text.replace(/\s+/g, " ").toLocaleLowerCase().includes(words);
    const all = [...this.lines.values()];
    this.hits = this.only ? all.filter(line => mark(line, this.isSource) === this.only)
      : words.length > 1 ? all.filter(line => has(line.text) || has(line.source) || has(line.id) || has(line.speaker) || has(line.scene.id)) : [];
    this.found = this.only || words.length > 1 ? new Set(this.hits.map(line => line.id)) : null;
    this.at = -1;
    const most = 40, li = (...inside) => { const made = document.createElement("li"); made.append(...inside); return made; };
    this.results.replaceChildren(...this.hits.slice(0, most).map((line, index) => {
      const button = document.createElement("button"), who = document.createElement("b");
      who.textContent = line.speaker ?? line.scene.id;
      button.append(who, " ", short(line.text || line.source, 80));
      button.addEventListener("click", () => this.pick(index));
      button.addEventListener("dblclick", () => this.open(line.id));
      return li(button);
    }), ...this.found && !this.hits.length ? [li("Nothing found")] : [], ...this.hits.length > most ? [li(`and ${this.hits.length - most} more on the map`)] : []);
    this.later();
  }

  pick(index) {
    this.at = index;
    [...this.results.querySelectorAll("button")].forEach((button, each) => button.toggleAttribute("aria-current", each === index));
    this.results.querySelector("[aria-current]")?.scrollIntoView({block: "nearest"});
    this.fly(this.hits[index].id);
  }

  showLegend() {
    const numbers = {};
    for (const line of this.lines.values()) { const each = mark(line, this.isSource); numbers[each] = (numbers[each] ?? 0) + 1; }
    this.legend.replaceChildren(...Object.keys(HOW).filter(each => numbers[each]).map(each => {
      const button = document.createElement("button"), dot = document.createElement("i");
      dot.className = each;
      button.append(dot, `${numbers[each]} ${HOW[each]}`);
      button.setAttribute("aria-pressed", String(this.only === each));
      button.addEventListener("click", () => {
        this.only = this.only === each ? "" : each;
        this.input.value = "";
        this.search();
        this.showLegend();
      });
      return button;
    }));
  }

  // The line under the mouse: what it says, and what comes next

  point(node) {
    if (node === this.over && (!node || !this.card.hidden)) return;
    this.over = node;
    this.canvas.classList.toggle("over", Boolean(node));
    this.card.hidden = !node;
    if (node) {
      const line = node.line, p = (kind, text) => { const made = document.createElement("p"); made.className = kind; made.textContent = text; made.dir = "auto"; return made; };
      const inside = [p("where", line.scene.id), p("who", line.speaker ?? "Label"), p("says", line.text || line.source)];
      if (!this.isSource && line.text) inside.push(p("source", line.source));
      for (const [what, text] of [["For the agent", line.fix], ["The agent asks", !line.fix && line.flag], ["Changed as you asked", !line.fix && line.fixed]]) if (text) inside.push(p("note", `${what}: ${text}`));
      for (const id of line.next.slice(0, 6)) { const next = this.lines.get(id); inside.push(p("next", `${next.speaker ?? ""}: ${short(next.text || next.source, 70)}`)); }
      if (line.next.length > 6) inside.push(p("next", `and ${line.next.length - 6} more`));
      this.card.replaceChildren(...inside);
      const [x, y] = this.place(node), {wide, high} = this.size, away = 24 + 14 * this.view.scale;
      const box = this.card.getBoundingClientRect();
      this.card.style.left = `${Math.max(8, x + away + box.width < wide ? x + away : x - away - box.width)}px`;
      this.card.style.top = `${Math.max(8, Math.min(high - box.height - 8, y - box.height / 2))}px`;
    }
    this.later();
  }

  // Drawing

  later() { this.waiting ??= requestAnimationFrame(() => this.draw()); }

  light() {
    const made = document.createElement("canvas"), pen = made.getContext("2d");
    made.width = made.height = 128;
    const shine = pen.createRadialGradient(64, 64, 4, 64, 64, 64);
    shine.addColorStop(0, "rgba(255, 205, 100, .55)");
    shine.addColorStop(0.35, "rgba(240, 170, 60, .2)");
    shine.addColorStop(1, "rgba(240, 170, 60, 0)");
    pen.fillStyle = shine;
    pen.fillRect(0, 0, 128, 128);
    return made;
  }

  draw() {
    this.waiting = null;
    if (!this.view || !this.plan) return;
    const {pen, view} = this, {wide, high} = this.size, sharp = devicePixelRatio || 1, scale = view.scale;
    pen.setTransform(sharp, 0, 0, sharp, 0, 0);
    pen.clearRect(0, 0, wide, high);
    pen.translate(wide / 2 - view.x * scale, high / 2 - view.y * scale);
    pen.scale(scale, scale);
    const left = view.x - wide / 2 / scale, right = view.x + wide / 2 / scale, top = view.y - high / 2 / scale, bottom = view.y + high / 2 / scale;
    const seen = each => each.x + each.r > left && each.x - each.r < right && each.y + each.r > top && each.y - each.r < bottom;
    const ring = (each, r) => { pen.moveTo(each.x + r, each.y); pen.arc(each.x, each.y, r, 0, 2 * Math.PI); };
    const thin = 1 / scale;

    for (const group of this.plan.groups) if (!group.single && seen(group)) {
      pen.beginPath(); ring(group, group.r - GAP * 0.3);
      pen.fillStyle = "rgba(120, 145, 180, .055)"; pen.fill();
      pen.lineWidth = 1.5 * thin; pen.strokeStyle = "rgba(170, 185, 210, .2)"; pen.stroke();
      pen.beginPath(); ring(group, group.r - GAP * 0.3 - 5 * thin);
      pen.lineWidth = thin; pen.strokeStyle = "rgba(170, 185, 210, .08)"; pen.stroke();
    }
    const stars = this.plan.stars.filter(seen);
    pen.beginPath();
    for (const star of stars) ring(star, star.rim + GAP * 0.35);
    pen.lineWidth = thin; pen.strokeStyle = "rgba(170, 185, 210, .1)"; pen.stroke();

    this.links(stars, scale);
    this.dots(stars, scale);
    pen.setTransform(sharp, 0, 0, sharp, 0, 0);
    this.names(stars, scale);
  }

  links(stars, scale) {
    const {pen} = this, lit = [], dim = [], chosen = [];
    for (const star of stars) for (const node of star.nodes) for (const id of node.line.next) {
      const to = this.plan.by.get(id);
      const both = mark(node.line, this.isSource) === "approved" && mark(to.line, this.isSource) === "approved";
      (this.over === node || this.over === to ? chosen : both ? lit : dim).push([node, to]);
    }
    const width = Math.max(2.5, 1 / scale);
    for (const [links, colour, by] of [[dim, this.found ? "rgba(90, 102, 120, .35)" : "#5d6b80", 1], [lit, this.found ? "rgba(190, 150, 60, .4)" : "#c99a3a", 1.3], [chosen, "#f4ecd8", 1.6]]) {
      if (!links.length) continue;
      pen.beginPath();
      for (const [a, b] of links) { pen.moveTo(a.x, a.y); pen.quadraticCurveTo(...this.bend(a, b), b.x, b.y); }
      pen.lineWidth = width * by; pen.strokeStyle = colour; pen.stroke();
      if (scale < 0.55) continue;
      pen.beginPath();
      for (const [a, b] of links) {      // an arrow in the middle
        const [cx, cy] = this.bend(a, b), x = (a.x + 2 * cx + b.x) / 4, y = (a.y + 2 * cy + b.y) / 4, far = Math.hypot(b.x - a.x, b.y - a.y) || 1;
        const u = (b.x - a.x) / far * 7, v = (b.y - a.y) / far * 7;
        pen.moveTo(x + u, y + v); pen.lineTo(x - u - v * 0.8, y - v + u * 0.8); pen.lineTo(x - u + v * 0.8, y - v - u * 0.8);
      }
      pen.fillStyle = colour; pen.fill();
    }
  }

  bend(a, b) { return [(a.x + b.x) / 2 - (b.y - a.y) * 0.1, (a.y + b.y) / 2 + (b.x - a.x) * 0.1]; }

  dots(stars, scale) {
    const {pen} = this, kinds = {};
    const followers = new Set(this.over?.line.next);
    for (const star of stars) for (const node of star.nodes) (kinds[mark(node.line, this.isSource)] ??= []).push(node);
    const path = (nodes, more = 0) => {
      pen.beginPath();
      for (const node of nodes) {
        const r = Math.max(sizeOf(node), 1.7 / scale) + more;
        if (node.line.kind === "choice") { pen.moveTo(node.x, node.y - r * 1.25); pen.lineTo(node.x + r * 1.25, node.y); pen.lineTo(node.x, node.y + r * 1.25); pen.lineTo(node.x - r * 1.25, node.y); pen.closePath(); }
        else { pen.moveTo(node.x + r, node.y); pen.arc(node.x, node.y, r, 0, 2 * Math.PI); }
      }
    };
    const shining = this.found ? stars.flatMap(star => star.nodes).filter(node => this.found.has(node.line.id)) : kinds.approved ?? [];
    pen.globalCompositeOperation = "lighter";
    for (const node of shining) { const r = Math.max(sizeOf(node) * 3.4, (this.found ? 20 : 7) / scale); pen.drawImage(this.glow, node.x - r, node.y - r, 2 * r, 2 * r); }
    pen.globalCompositeOperation = "source-over";
    for (const [kind, nodes] of Object.entries(kinds)) {
      const [inside, edge] = COLOURS[kind];
      for (const [some, clear] of this.found ? [[nodes.filter(node => !this.found.has(node.line.id)), 0.22], [nodes.filter(node => this.found.has(node.line.id)), 1]] : [[nodes, 1]]) {
        if (!some.length) continue;
        path(some); pen.fillStyle = "#0c0f14"; pen.fill();
        pen.globalAlpha = clear;
        path(some, -1); pen.fillStyle = inside; pen.fill();
        if (scale > 0.25) { path(some); pen.lineWidth = Math.max(2, 1 / scale); pen.strokeStyle = edge; pen.stroke(); }
        if ((kind === "waits" || kind === "fix") && clear === 1) { path(some, 6); pen.lineWidth = Math.max(1.5, 1 / scale); pen.strokeStyle = edge; pen.stroke(); }
        pen.globalAlpha = 1;
      }
    }
    if (this.found?.size) {
      path(shining, Math.max(8, 5 / scale)); pen.lineWidth = Math.max(2.5, 1.5 / scale); pen.strokeStyle = "#8fe3ff"; pen.stroke();
    }
    const special = [[this.over, "#fff8e6", 7], ...[...followers].map(id => [this.plan.by.get(id), "#f4ecd8", 5]), [this.here && this.plan.by.get(this.here), "#8fe3ff", 11]];
    for (const [node, colour, more] of special) if (node) { path([node], Math.max(more, 4 / scale)); pen.lineWidth = Math.max(2, 1.5 / scale); pen.strokeStyle = colour; pen.stroke(); }
  }

  names(stars, scale) {
    const {pen} = this;
    pen.textAlign = "center";
    pen.textBaseline = "top";
    pen.lineJoin = "round";
    const write = (text, x, y, colour) => { pen.lineWidth = 4; pen.strokeStyle = "rgba(10, 12, 17, .85)"; pen.strokeText(text, x, y); pen.fillStyle = colour; pen.fillText(text, x, y); };
    const near = Math.min(1, Math.max(0, (scale - 1.05) / 0.2));
    if (near) {
      pen.font = `13px ${SERIF}`;
      pen.globalAlpha = near;
      for (const star of stars) for (const node of star.nodes) {
        const [x, y] = this.place(node), {wide, high} = this.size;
        if (x < -80 || x > wide + 80 || y < -60 || y > high + 20) continue;
        const faint = this.found && !this.found.has(node.line.id);
        this.rows(node.line.text || node.line.source, Math.max(84, GAP * (isAlone(node.line) ? 0.62 : 0.98) * scale), isAlone(node.line) ? 2 : 3)
          .forEach((row, index) => write(row, x, y + sizeOf(node) * scale * 1.2 + 4 + index * 15, faint ? "#5d6775" : "#d9dde3"));
      }
      pen.globalAlpha = 1;
    }
    for (const star of stars) {
      const wide = 2 * star.r * scale;
      if (wide < 74) continue;
      pen.font = `italic ${Math.min(17, 11 + wide / 90)}px ${SERIF}`;
      const [x, y] = this.place(star);
      write(this.fitting(star.scene.id, wide * 1.05), x, near ? y - (star.rim + GAP * 0.35) * scale - 22 : y + (star.rim + GAP * 0.38) * scale, "#a8b3c2");
    }
    for (const group of this.plan.groups) {
      const high = Math.min(30, group.r * scale * 0.3);
      if (!group.name || high < 9 || scale > 1.1) continue;
      pen.font = `${high}px ${SERIF}`;
      pen.globalAlpha = Math.min(1, (1.1 - scale) * 3);
      const [x, y] = this.place(group);
      write(group.name, x, y - (group.r - GAP * 0.3) * scale - high * 0.55, "#e9d9ae");
      pen.globalAlpha = 1;
    }
  }

  fitting(text, wide) {
    while (text.length > 4 && this.pen.measureText(text).width > wide) text = text.slice(0, -2).trimEnd() + "…";
    return text;
  }

  rows(text, wide, most) {
    const rows = [""], parts = text.replace(/\s+/g, " ").match(/[\u3000-\u9fff\uac00-\ud7af\uff00-\uffef]|[^\s\u3000-\u9fff\uac00-\ud7af\uff00-\uffef]+\s?|\s/g) ?? [];
    for (const part of parts) {
      if (this.pen.measureText(part).width > wide) { rows[rows.length - 1] += "… "; continue; }
      if (rows.at(-1) && this.pen.measureText(rows.at(-1) + part.trimEnd()).width > wide) rows.push("");
      rows[rows.length - 1] += part;
      if (rows.length > most) break;
    }
    if (rows.length > most) { rows.length = most; rows[most - 1] = rows[most - 1].trimEnd() + "…"; }
    return rows;
  }
}

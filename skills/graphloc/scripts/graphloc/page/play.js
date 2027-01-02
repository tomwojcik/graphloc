// The play: one way through a conversation, read from top to bottom. The notes are what the narrator says.

import {count, isAlone, mark, picksTo, short, wayThrough} from "./graph.js";

function h(tag, about = {}, ...inside) {
  const made = document.createElement(tag);
  for (const [name, value] of Object.entries(about)) {
    if (value === undefined || value === null || value === false) continue;
    if (name.startsWith("on")) made.addEventListener(name.slice(2), value);
    else if (name === "class") made.className = value;
    else made.setAttribute(name, value === true ? "" : value);
  }
  made.append(...inside.flat().filter(each => each !== null && each !== undefined && each !== false && each !== ""));
  return made;
}

const ready = line => ["translated", "reviewed"].includes(line.state);

export class Play {
  /** `host` has: call, changed(lines), open(id), texts(), lines() */
  constructor(root, host) {
    this.root = root;
    this.host = host;
    this.rows = [];
    this.drafts = new Map();        // what was typed and isn't saved, such as a text with a mistake
    this.saving = 0;
    this.beside = false;
  }

  get language() { return this.host.texts().language; }
  get isSource() { return this.language === this.host.texts().source; }
  key(id) { return `${this.language} ${id}`; }

  /** Opens the conversation on a way that leads past this line. */
  open(scene, id) {
    this.scene = scene;
    this.picks = id && !isAlone(this.host.lines().get(id)) ? picksTo(scene, this.host.lines(), id) : new Map();
    this.show();
    this.root.scrollTop = 0;
    if (id) this.go(id);
  }

  /** The files have changed. What somebody is typing stays. */
  refresh() {
    const now = document.activeElement, row = this.rows.find(each => each.box.contains(now)), scroll = this.root.scrollTop;
    this.scene = this.host.texts().scenes.find(each => each.id === this.scene.id);
    if (!this.scene) return false;
    const lines = this.host.lines(), steps = JSON.stringify(wayThrough(this.scene, lines, this.picks));
    if (steps === this.steps && this.rows.every(each => lines.has(each.line.id))) {
      for (const each of this.rows) each.set(lines.get(each.line.id));
      this.ending();
      return true;
    }
    this.show();
    this.root.scrollTop = scroll;
    if (row) this.rows.find(each => each.line.id === row.line.id)?.field.focus({preventScroll: true});
    return true;
  }

  show() {
    const lines = this.host.lines(), way = wayThrough(this.scene, lines, this.picks), alone = this.scene.lines.filter(isAlone);
    this.steps = JSON.stringify(way);
    this.rows = [];
    const row = line => { const made = new Row(this, line); this.rows.push(made); return made.box; };
    const title = this.scene.id.replace(/[_-]+/g, " ");
    this.end = h("footer");
    this.root.replaceChildren(h("article", {class: "script"},
      h("h2", {}, title.charAt(0).toUpperCase() + title.slice(1)),
      h("p", {class: "narrator opening"}, this.scene.about),
      ...way.map(step => [
        step.read.length + step.others.length > 1 ? this.fork(step, row) : row(lines.get(step.read[0])),
        ...step.elsewhere.map(id => h("button", {class: "onward", onclick: () => this.host.open(id)}, `It goes on in ${lines.get(id).scene.id}: ${short(lines.get(id).text || lines.get(id).source, 60)}`)),
        step.back && h("p", {class: "narrator"}, `Back to “${short(lines.get(step.back).text || lines.get(step.back).source, 60)}”`),
      ]),
      ...alone.length ? [way.length > 0 && h("h3", {}, "Said or shown on its own"), ...alone.map(row)] : [],
      this.end));
    for (const each of this.rows) each.fit();
    this.ending();
  }

  /** Several lines can follow. One just reads them all. Those that begin another way stand there in small, and a click takes that way. */
  fork(step, row) {
    const lines = this.host.lines(), read = step.read.map(id => lines.get(id)), others = step.others.map(id => lines.get(id));
    const what = [...read, ...others].every(line => line.kind === "choice") ? "The player chooses" : step.from ? "One of these follows" : "It begins with one of these";
    return h("div", {class: "fork"}, h("p", {class: "narrator what"}, `${what}:`), ...read.slice(0, -1).map(row), ...others.map(line =>
      h("button", {class: `other ${mark(line, this.isSource)}`, title: "Read on with this one", onclick: () => this.take(step.from, line.id)},
        h("b", {}, line.speaker ?? ""), " ", h("span", {dir: "auto"}, line.text || line.source))), row(read.at(-1)));
  }

  async take(from, id) {
    await this.saveAll();
    this.picks.set(from, id);
    const before = this.root.scrollTop;
    this.show();
    this.root.scrollTop = before;
    this.go(id, "nearest");
  }

  go(id, where = "center") {
    const row = this.rows.find(each => each.line.id === id);
    if (!row) return;
    this.last = id;
    row.box.scrollIntoView({block: where});
    row.field.focus({preventScroll: true});
  }

  ending() {
    const lines = this.scene.lines, texts = this.host.texts(), place = texts.scenes.indexOf(this.scene), next = texts.scenes[place + 1];
    const read = this.rows.map(each => each.line).filter(line => ready(line) && !line.fix && !line.flag);
    const shown = new Set(this.rows.map(each => each.line.id)), left = lines.filter(line => !shown.has(line.id) && line.state !== "approved");
    this.end.replaceChildren(
      h("p", {class: "ornament", "aria-hidden": "true"}, "❦"),
      ...this.isSource ? [] : [
        read.length > 0 && h("button", {class: "go", onclick: () => this.approve(read)}, `Approve the ${count(read.length, "line")} above`),
        left.length > 0 && h("button", {onclick: () => this.open(this.scene, left[0].id)}, `Read another way: ${count(left.length, "line")} not approved`),
      ].filter(Boolean),
      ...next ? [h("button", {onclick: () => this.host.open(null, next)}, `Next conversation: ${next.id}`)] : []);
  }

  async approve(lines) {
    await this.saveAll();
    await this.send("/api/approve", {ids: lines.map(line => line.id), yes: true}, text => this.end.append(h("p", {class: "wrong", role: "alert"}, text)));
  }

  /** Sends a change. What comes back is how the lines look now. */
  async send(where, body, wrong) {
    this.saving++;
    try {
      const done = await this.host.call(where, {language: this.language, ...body});
      this.host.changed(done);
      for (const line of done.lines) for (const row of this.rows) if (row.line.id === line.id) row.set(row.line);
      this.ending();
      return true;
    } catch (error) {
      wrong(error.message, error);
      return false;
    } finally { this.saving--; }
  }

  /** The line that somebody is reading: where they have clicked, or what is near the top of the screen. */
  place() {
    const {top, bottom} = this.root.getBoundingClientRect(), middle = top + (bottom - top) / 3;
    const seen = row => { const box = row.box.getBoundingClientRect(); return box.bottom > top && box.top < bottom; };
    const row = this.rows.find(each => each.line.id === this.last && seen(each)) ?? this.rows.find(each => each.box.getBoundingClientRect().bottom > middle) ?? this.rows.at(-1);
    return row?.line.id ?? null;
  }

  async saveAll() { for (const row of this.rows) await row.save(); }

  compare(yes) { this.beside = yes; this.root.classList.toggle("beside", yes); }
}

class Row {
  constructor(play, line) {
    this.play = play;
    this.line = line;
    this.base = line.text;
    this.refused = null;
    this.field = h("textarea", {rows: 1, lang: play.language, dir: "auto", spellcheck: "true", placeholder: line.source, "aria-label": `${line.speaker ?? "Label"}: ${line.source}`,
      onfocus: () => { play.last = line.id; }, oninput: () => this.typed(), onblur: () => this.save(), onkeydown: event => this.press(event)});
    this.field.value = play.drafts.get(play.key(line.id)) ?? line.text;
    this.says = h("p", {class: "narrator"});
    this.source = h("p", {class: "source", lang: play.host.texts().source, dir: "auto"});
    this.message = h("div", {role: "alert"});
    this.margin = h("aside");
    this.box = h("div", {}, h("div", {class: "spoken"}, this.says,
      h("p", {class: "who"}, line.speaker ?? "", line.listener ? h("small", {}, ` to ${line.listener}`) : ""), this.field, this.source, this.message), this.margin);
    this.draw();
    if (this.dirty) this.typed();
  }

  get dirty() { return this.field.value !== this.base; }

  draw() {
    const line = this.line, source = this.play.isSource, state = mark(line, source);
    this.box.className = `line ${state}`;
    const notes = [line.context, line.requires.length && `Only if: ${line.requires.join("; ")}`].filter(Boolean).map(each => /[.!?…。]$/.test(each) ? each : `${each}.`);
    this.says.textContent = notes.join(" ");
    this.says.hidden = !notes.length;
    this.source.textContent = source ? "" : line.source;
    const told = (what, text, tone = "") => text ? h("p", {class: tone}, what && h("b", {}, what), what && " ", h("span", {dir: "auto"}, text)) : null;
    const how = {approved: "", missing: "Not translated yet.", stale: line.locked ? "The source text has changed since you approved it." : "The source text has changed.", "": ""}[line.state] ?? "Not approved yet.";
    const urgent = [
      line.fix && told("For the agent:", line.fix, "note"),
      !line.fix && told("The agent asks:", line.flag, "note"),
      !line.fix && told("Changed as you asked:", line.fixed, "note"),
      told("The source text will change:", line.source_fix, "note"),
    ].filter(Boolean);
    this.margin.replaceChildren(...urgent, h("div", {class: "more"},
      !source && told("", line.source, "said"),
      told("It was:", line.old_source), told("It says:", line.back), told("Agent:", line.note), told("At most", line.max_length && `${line.max_length} characters.`),
      ...line.warnings.map(each => told("Is that right?", /^[a-z]/.test(each) ? `It ${each}.` : `${each}.`)),
      how && !source ? h("p", {}, how) : null,
      h("div", {class: "keys"},
        !source && line.state !== "missing" && h("button", {"aria-pressed": String(line.state === "approved"), title: "Ctrl+Enter", onclick: () => this.approve(line.state !== "approved")},
          line.state === "approved" ? "✓ Approved" : line.state === "stale" ? "It still fits" : "Approve"),
        (source || line.state !== "missing") && h("button", {onclick: () => this.wish()}, line.fix ? "Change the note" : "Ask for a fix"),
        line.fix && h("button", {onclick: () => this.ask("")}, "Take it back"))));
  }

  /** The newest from the disk. What somebody is typing stays. */
  set(line) {
    const typed = this.dirty, writing = this.margin.querySelector("textarea");
    this.line = line;
    this.base = line.text;
    if (!typed) this.field.value = line.text;
    if (!this.dirty) { this.play.drafts.delete(this.play.key(line.id)); this.say(""); }
    if (!writing) this.draw();
    this.fit();
  }

  fit() {
    if (CSS.supports("field-sizing", "content")) return;
    this.field.style.height = "auto";
    this.field.style.height = `${this.field.scrollHeight}px`;
  }

  say(text, ...more) { this.message.replaceChildren(...text ? [h("p", {class: "wrong"}, text, ...more)] : []); }

  typed() {
    this.fit();
    clearTimeout(this.later);
    const key = this.play.key(this.line.id);
    if (!this.dirty) { this.play.drafts.delete(key); this.say(""); return; }
    this.play.drafts.set(key, this.field.value);
    this.later = setTimeout(() => this.save(), 900);
  }

  async press(event) {
    const rows = this.play.rows, other = rows[rows.indexOf(this) + (event.key === "ArrowUp" ? -1 : 1)], {selectionStart: from, selectionEnd: to} = this.field;
    if (event.key === "Enter") {
      event.preventDefault();
      if (!event.ctrlKey && !event.metaKey) return event.shiftKey ? this.field.setRangeText("\n", from, to, "end") || this.typed() : other?.field.focus();
      if (this.dirty) await this.save();
      else if (!this.play.isSource && !["approved", "missing"].includes(this.line.state)) await this.approve(true);
      if (this.message.childElementCount) return;
      if (other) this.play.go(other.line.id, "nearest"); else this.play.end.querySelector("button")?.focus();
    } else if (event.key === "ArrowDown" && from === this.field.value.length || event.key === "ArrowUp" && to === 0) {
      if (other) { event.preventDefault(); this.play.go(other.line.id, "nearest"); }
    } else if (event.key === "Escape" && this.dirty) {
      event.stopPropagation();
      this.field.value = this.base;
      this.typed();
    }
  }

  async save() {
    clearTimeout(this.later);
    await this.running;
    if (!this.dirty || this.field.value === this.refused) return;
    const text = this.field.value;
    this.refused = null;
    this.running = this.play.send("/api/save", {id: this.line.id, text, before: this.base}, (message, error) => {
      this.refused = text;
      if (error.code === "changed") this.clash(error.line); else this.say(`Not saved: ${message}.`);
    });
    await this.running;
    if (this.dirty && this.field.value !== this.refused) this.typed();
  }

  clash(theirs) {
    const settle = mine => { this.base = theirs.text; this.refused = null; if (!mine) this.field.value = theirs.text; this.set(Object.assign(this.line, theirs)); if (mine) this.save(); };
    this.say(`Not saved. Somebody else has changed this line in the meantime: “${theirs.text}” `,
      h("button", {onclick: () => settle(false)}, "Take theirs"), " ", h("button", {onclick: () => settle(true)}, "Keep mine"));
  }

  async approve(yes) {
    if (this.dirty) return this.save();
    await this.play.send("/api/approve", {ids: [this.line.id], yes}, text => this.say(`Not approved: ${text}.`));
  }

  async ask(wish) {
    this.margin.querySelector("form")?.remove();
    if (!await this.play.send("/api/ask", {id: this.line.id, wish}, text => this.say(`Not saved: ${text}.`))) this.draw();
  }

  wish() {
    const close = () => { form.remove(); this.draw(); this.field.focus({preventScroll: true}); };
    const field = h("textarea", {rows: 3, "aria-label": "What should change, and why?", placeholder: "What should change, and why? Such as: too polite for her", onkeydown: event => {
      if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); send(); }
      if (event.key === "Escape") { event.stopPropagation(); close(); }
    }});
    field.value = this.line.fix ?? "";
    const send = async () => { const wish = field.value.trim(); if (wish) { await this.ask(wish); this.field.focus({preventScroll: true}); } };
    const form = h("form", {onsubmit: event => { event.preventDefault(); send(); }}, field,
      h("div", {class: "keys"}, h("button", {class: "go", type: "submit"}, "Leave it for the agent"), h("button", {type: "button", onclick: close}, "Cancel")));
    this.margin.replaceChildren(form);
    field.focus();
  }
}

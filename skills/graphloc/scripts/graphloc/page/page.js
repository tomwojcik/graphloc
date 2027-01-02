// Holds the texts, asks for changes on the disk, and switches between the map and the play.

import {connect, count} from "./graph.js";
import {WorldMap} from "./map.js";
import {Play} from "./play.js";

const token = document.querySelector("meta[name=token]").content, at = id => document.getElementById(id);
let texts = null, lines = new Map();

async function call(where, body) {
  const options = {headers: {"X-Graphloc": token}};
  if (body) Object.assign(options, {method: "POST", body: JSON.stringify(body)});
  let answer;
  try {
    answer = await fetch(where, options);
  } catch {
    banner("graphloc isn't running any more. Start it again and load the new page. What isn't saved yet still stands here, so copy it first.");
    throw new Error("graphloc isn't running any more");
  }
  const data = await answer.json();
  if (!answer.ok) throw Object.assign(new Error(data.message), {code: data.error, line: data.line});
  return data;
}

function banner(text) {
  const old = document.querySelector(".banner");
  if (old?.textContent === text) return;
  old?.remove();
  if (!text) return;
  const made = document.createElement("div");
  made.className = "banner";
  made.setAttribute("role", "alert");
  made.textContent = text;
  document.querySelector("header").after(made);
}

const map = new WorldMap(at("map"), id => open(id));
const play = new Play(at("play"), {
  call, texts: () => texts, lines: () => lines, open: (id, scene) => open(id, scene),
  changed(done) {
    if (done.version === texts.version + 1) texts.version = done.version;       // otherwise somebody else has changed something too, and `watch` sees it
    for (const line of done.lines) Object.assign(lines.get(line.id), line);
    showState();
  },
});

async function load(language) {
  texts = await call(`/api/texts?language=${encodeURIComponent(language)}`);
  lines = connect(texts);
  const names = new Intl.DisplayNames(["en"], {type: "language", fallback: "code"}), named = code => { try { return names.of(code); } catch { return code; } };
  at("language").replaceChildren(...texts.languages.map(code => new Option(named(code) + (code === texts.source ? " (source text)" : ""), code, false, code === texts.language)));
  at("beside").querySelector("span").textContent = `Show the ${named(texts.source)}`;
  showState();
}

function showState() {
  const all = [...lines.values()], fixes = all.filter(line => line.fix).length, source = texts.language === texts.source;
  at("state").textContent = (source ? count(all.length, "line") : `${all.filter(line => line.state === "approved").length} of ${count(all.length, "line")} approved`)
    + (fixes ? `. ${count(fixes, "note")} for the agent: tell it “Do the fixes in graphloc”` : "");
}

// The two views. The address says where one is, so the browser's own buttons work too

const reading = () => document.body.dataset.view === "play";
const address = (...parts) => "#" + [texts.language, ...parts].map(encodeURIComponent).join("/");

async function open(id, scene = lines.get(id).scene, how = "pushState") {
  await play.saveAll();
  history[how](null, "", address(scene.id, ...id ? [id] : []));
  document.body.dataset.view = "play";
  at("play").hidden = false;
  at("map").inert = true;
  at("title").textContent = scene.id;
  document.title = `${scene.id} · graphloc`;
  at("beside").hidden = texts.language === texts.source;
  play.open(scene, id);
  if (!id) at("play").focus();
}

async function toMap(how = "pushState") {
  const last = reading() ? play.place() : map.here;
  await play.saveAll();
  if (how) history[how](null, "", address());
  document.body.dataset.view = "map";
  at("play").hidden = true;
  at("map").inert = false;
  at("title").textContent = "graphloc";
  document.title = "graphloc";
  at("beside").hidden = true;
  map.here = last;
  map.show(texts, lines);
  map.canvas.focus({preventScroll: true});
}

async function route(how) {
  const [language, scene, id] = location.hash.slice(1).split("/").map(decodeURIComponent);
  if (!texts || (language && language !== texts.language)) await load(language ?? "");
  const wanted = texts.scenes.find(each => each.id === scene);
  if (wanted) await open(lines.has(id) ? id : null, wanted, how); else await toMap(how);
}

addEventListener("popstate", () => route("replaceState"));
at("back").addEventListener("click", () => toMap());
at("beside").querySelector("input").addEventListener("change", event => play.compare(event.target.checked));
addEventListener("keydown", event => { if (event.key === "Escape" && reading()) toMap(); });
at("language").addEventListener("change", async () => {
  await play.saveAll();
  const scene = reading() ? play.scene.id : null, id = scene && play.place();
  await load(at("language").value);
  if (scene) await open(lines.has(id) ? id : null, texts.scenes.find(each => each.id === scene), "replaceState"); else await toMap("replaceState");
});
addEventListener("beforeunload", event => { if (play.drafts.size) event.preventDefault(); });

/** Looks whether the agent or somebody else has changed a file. */
async function watch() {
  try {
    const now = play.saving ? null : await call("/api/version");
    if (now) banner(now.mistake ? `Nothing can be saved until a mistake in the files is mended. ${now.mistake}` : "");
    if (now && !now.mistake && !play.saving && now.version !== texts.version) {
      await load(texts.language);
      if (!reading()) map.show(texts, lines); else if (!play.refresh()) await toMap("replaceState");
    }
  } catch { /* the banner says it */ }
  setTimeout(watch, 2000);
}

try { await route("replaceState"); watch(); } catch (error) { banner(error.message); }

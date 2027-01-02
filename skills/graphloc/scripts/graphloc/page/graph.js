// What both views need to know about the conversations. Nothing here touches the page.

export const short = (text, most = 60) => { text = text.replace(/\s+/g, " "); return text.length > most ? text.slice(0, most - 1) + "…" : text; };
export const count = (number, what) => `${number} ${what}${number === 1 ? "" : "s"}`;

/** Adds to every line its conversation and the lines before it. Returns all lines by their ID. */
export function connect(texts) {
  const lines = new Map();
  for (const scene of texts.scenes) for (const line of scene.lines) lines.set(line.id, Object.assign(line, {scene, after: []}));
  for (const line of lines.values()) for (const id of line.next) lines.get(id).after.push(line.id);
  return lines;
}

/** Changes only when lines or their links do, not with their texts. */
export const shape = texts => JSON.stringify(texts.scenes.map(scene => [scene.id, scene.start, scene.lines.map(line => [line.id, line.next])]));

/** A label, or a call in passing: nothing leads to it, and it leads nowhere. */
export const isAlone = line => !line.next.length && !line.after.length;

export function beginnings(scene) {
  const talk = scene.lines.filter(line => !isAlone(line));
  const found = talk.filter(line => scene.start.includes(line.id) || !line.after.length);
  return (found.length ? found : talk.slice(0, 1)).map(line => line.id);
}

/** What a line is waiting for, or how far it is. */
export function mark(line, isSource) {
  if (line.fix || (isSource ? null : line.source_fix)) return "fix";
  if (isSource) return "source";
  if (line.waits) return "waits";
  return {approved: "approved", missing: "missing", stale: "missing"}[line.state] ?? "open";
}

/**
 * One way through a conversation, as a play goes: from the beginning to an end, and back to an earlier question while it has answers left.
 * Where several lines can follow, `read` has those that one can simply read on the way, because they lead nowhere else, and `others` those that
 * begin another way. `on` is the one after which it goes on. `picks` says which way to take after a line; without one it is the first that leads on.
 */
export function wayThrough(scene, lines, picks) {
  const steps = [], seen = new Set();
  const left = id => lines.get(id).next.filter(next => lines.get(next).scene === scene && !seen.has(next));
  let options = beginnings(scene), from = "";
  if (picks.get("") && !options.includes(picks.get(""))) options = [...options, picks.get("")];
  while (options.length) {
    const leading = options.filter(id => left(id).some(next => !options.includes(next)));
    const id = leading.includes(picks.get(from)) ? picks.get(from) : leading[0] ?? options.at(-1);
    const others = leading.filter(each => each !== id && left(each).some(next => !options.includes(next) && !lines.get(id).next.includes(next)));
    const read = options.filter(each => !others.includes(each) && (each !== id || !others.length));
    if (others.length) read.push(id);
    const step = {from, on: id, read, others, elsewhere: read.flatMap(each => lines.get(each).next.filter(next => lines.get(next).scene !== scene)), back: null};
    steps.push(step);
    for (const each of read) seen.add(each);
    options = left(id);
    from = id;
    if (!options.length) {
      const question = lines.get(id).next.find(next => seen.has(next) && left(next).length);
      if (question) {
        step.back = question;
        options = left(question);
      }
    }
  }
  return steps;
}

/** The choices that lead from the beginning to this line, on the shortest way. */
export function picksTo(scene, lines, id) {
  const came = new Map(beginnings(scene).map(start => [start, ""])), queue = [...came.keys()];
  for (const each of queue) for (const next of lines.get(each).next) {
    if (lines.get(next).scene === scene && !came.has(next)) { came.set(next, each); queue.push(next); }
  }
  const picks = new Map();
  if (!came.has(id)) return picks.set("", id);
  for (let each = id; each; each = came.get(each)) picks.set(came.get(each), each);
  return picks;
}

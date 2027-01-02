# graphloc

Translates branching game dialogue with a coding agent such as Claude Code.

Most tools hand a translator one line at a time. graphloc keeps your dialogue as a graph, so the agent sees who speaks, to whom, what was said before and what can follow. The agent translates. A small Python tool does everything that must be exact: it hands out the lines, checks every answer, remembers what is done and writes the files for your game.

Two lines show why that matters. Both are from real translations into Polish:

- **"She's burning up."** A father says it about his daughter, and the graph adds: "Fever, not fire". So it becomes "Jest cała rozpalona", she has a fever. The line alone could just as well be about a fire.
- **"One. And it's filthy."** This one answer follows two questions: "How many masks are left?" and "How many knives are left?" In Polish, one mask is "jedna" and one knife is "jeden", so either word is wrong after one of the questions. The agent saw both and wrote "Jedna sztuka", one piece, which is right for both.

**Early development.** Translating works, and so does the export to Unreal Engine. There is none for Unity or Godot yet. So far it's only tested with Claude Code.

## Install

You need Python 3.11 or newer and a coding agent that can use [skills](https://agentskills.io). No API key, no other packages.

With the [GitHub CLI](https://cli.github.com), in the folder of your game:

```
gh skill install tomwojcik/graphloc graphloc --agent claude-code
```

For another agent, put its name there, such as `codex` or `cursor`. `gh skill update graphloc` gets a newer version later.

Without it, download this repository and copy the folder `skills/graphloc` into your game: to `.claude/skills/graphloc` for Claude Code, to `.agents/skills/graphloc` for Codex and many others.

If your agent doesn't know the skill yet, start it again.

## Try it with the example

Everything here is said to your agent, in the folder of your game.

1. **"Set up graphloc here, with its example."** This creates the folder `loc` with a short conversation: a miller brings his sick daughter to a doctor.
2. **"Translate the dialogue into Polish."** The agent goes through the scene, looks at its own work a second time, and tells you what it decided and what it isn't sure about.
3. **"Let me proofread it."** A page opens in your browser. Click a line on the map, read the conversation like a play, correct a line, or write down what should change.
4. **Look at the files.** The translation is in `loc/translations/pl/miller_arrives.json`. The files for a game are in `loc/exports/unreal`: `Dialogue.csv` with the source texts, and `pl/Game.po` with the Polish. That folder is only for the example. In your own game they go to where Unreal looks for them.

Simplified Chinese is set up too. The agent adds other languages when you ask for them.

If you'd rather see it without an agent first: `python .claude/skills/graphloc/scripts/run.py init` does step 1, and `--help` shows the other commands. On macOS and Linux it may be `python3`.

## Your own dialogue

Tell your agent where your texts are: "Put the conversation with the blacksmith from `Blacksmith.cpp` into graphloc, and remove the example." One file in `loc/scenes` holds one conversation:

```json
{
  "$schema": "../schemas/scene.schema.json",
  "id": "blacksmith_hello",
  "scene": "Morning at the forge. The player still owes her money.",
  "start": ["hello"],
  "nodes": [
    {"id": "hello", "speaker": "blacksmith", "listener": "player", "text": "You again.", "next": ["pay", "leave"]},
    {"id": "pay", "kind": "choice", "speaker": "player", "text": "Here's your money.", "next": ["thanks"]},
    {"id": "leave", "kind": "choice", "speaker": "player", "text": "I was just leaving."},
    {"id": "thanks", "speaker": "blacksmith", "text": "Well, look at that.", "context": "She's surprised, and a little ashamed"}
  ]
}
```

If your texts have keys already, such as in Unreal, they become the IDs.

Read through the file afterwards. The translation can only be as good as what it says. What helps most:

- **Who is a man and who is a woman,** in `characters` in `loc/graphloc.json`. Many languages can't say "I'm tired" without it. If the player chooses, write `varies`: then the translation finds words that fit both, or has one form for each if your game can tell it which one to show.
- **`context`,** wherever a line has a second meaning: a lie, a joke, a word that could be two things.
- **How each person talks,** and how each language should sound, in `voice` and `style`.
- **`glossary`** for names and special words.

Thanks to the line with `$schema`, your editor can complete and check these files. The schemas in `loc/schemas` explain every field.

## Proofreading

Say "Let me proofread the Polish", or run `python .claude/skills/graphloc/scripts/run.py proofread`. A page opens in your browser. It has two views:

- **The map** shows every conversation at once, like a skill tree: each line is a dot, and arrows lead to what can follow. Search for a text, a person or an ID, point at a line to see what comes next, and click it to read. Approved lines light up, so you see what is left. Conversations whose names begin alike, such as `smith_asks` and `smith_buys`, lie together.
- **The play** is for reading, line by line. Your notes (`scene` and `context`) are the narrator. Where the conversation can go another way, that way stands there in small, and a click takes it.

In the play you can:

- **Correct a text:** type over it. It is saved in the file at once, and the agent never overwrites it.
- **Leave it to the agent:** press "Ask for a fix" and write what is wrong, such as "too polite for her". Then tell your agent: "Do the fixes in graphloc". The new text shows up on the page with your note beside it, and waits for your yes.
- **Approve a line:** Ctrl+Enter, and you are at the next one. At the end you can approve all you have read.

Choose the source language in the corner to correct your own texts in the same way. A text with a broken placeholder isn't saved, and the page says why. When you are done, say "Export it", so that the game gets your corrections.

The page runs only on your computer. Somebody who proofreads for you needs a copy of your game's repository and Python, and sends you the changes through Git.

## When things change

- **You change a text:** its translations are out of date, and the player reads the source text. Say "Bring the translations up to date". Only that line is done anew. If the text is in your C++ too, change it there as well.
- **You correct a translation:** on the page, or change `text` in the file in `loc/translations`. From then on nobody overwrites it. If its source text changes later, the agent asks you.
- **You answer a question of the agent,** or want something said differently: just say so.
- **You want to know how far it is:** "How far is the Polish?"

Keep `loc` in Git. What needn't be there is already ignored.

If you can't read a language yourself, leave `back_translation` on for it. Then each line also says, word for word, what its translation means. Before you release a game, let somebody who speaks the language read it.

## Into Unreal Engine

The translations become `.po` files, the source texts String Tables. Your code still decides who says what and when. After each change, Unreal has to read the files in, and the game has to be packaged again. Your agent tells you the command.

- **To begin with, your C++ can stay as it is.** The translations work for every `LOCTEXT` that says the same as the graph.
- **Later, let the code name only the keys,** with `LOCTABLE`. Then each text exists once, in the graph, and you can change it there without compiling.

"Set up graphloc for Unreal" makes your agent go through [what has to be set once](skills/graphloc/references/unreal.md): where the files go, which languages are packaged, and how Unreal reads the translations in. Tested with Unreal 5.9.

## Your texts

The tool runs on your computer and sends nothing anywhere. The agent that translates sends the texts to the model you use it with.

## Made a game with it?

Please [open an issue](https://github.com/tomwojcik/graphloc/issues/new?template=made-with-graphloc.yml) and tell us. You don't have to, but it makes our day.

## Licence

[MIT](LICENSE)

# graphloc

Translates branching game dialogue with a coding agent such as Claude Code.

Most translation tools see one line at a time. graphloc keeps your dialogue as a graph, so the agent also sees who speaks, to whom, what was said before and what can follow. The agent translates. A small Python tool does everything that must be exact.

**Early development.** Creating a project, checking it, and the loop that hands out lines and stores their translations work today. The instructions for the agent and the export to Unreal are being built.

## Try it

You need Python 3.11 or newer, and nothing else.

```
git clone https://github.com/tomwojcik/graphloc.git
python graphloc/skills/graphloc/scripts/run.py init
python graphloc/skills/graphloc/scripts/run.py check
```

`init` creates the folder `loc` with a small example. Your editor can use the JSON Schemas in `loc/schemas` to complete and check what you write.

## Your texts

The tool runs on your computer and sends nothing anywhere. The agent that translates sends the texts to the model you use it with.

## Made a game with it?

Please [open an issue](https://github.com/tomwojcik/graphloc/issues/new?template=made-with-graphloc.yml) and tell us. You don't have to, but it makes our day.

## Licence

[MIT](LICENSE)

# How to translate

Write what this person would say here if the game had been made in your language. Translate meaning, tone and intent, not words.

## Before you write

- Read the packet from top to bottom like a play. Who wants what from whom? What does each of them know?
- `brief`, `style` and `scene` count for every line. `context` counts for its line and beats your own guess.
- Lines with a `translation` show how these people talk already. Stay with their words, their way to address each other and their level of politeness.
- If a name or special word isn't in `glossary`, or is there without a `translation`, search the finished files in `translations/<language>/` for how it was translated before. If it is new, decide, and name it in your report.

## The lines

- **Voice:** each character keeps their own. Somebody who speaks roughly in short sentences does so in your language, too. Nobody becomes politer, cleverer, funnier or ruder than in the source.
- **Spoken language:** say it aloud. If nobody would say it like that, write it again. Sayings, jokes and curses become what people there really say.
- **`after` and `next`:** the line must fit after every line in `after`, and every line in `next` must fit after it. If a question is answered by several lines, all of them have to work as an answer. When two branches meet and no wording fits after both, take the best one and explain it in `branch_conflict`.
- **`can_be_first`:** the scene can also begin with this line, without any of the lines in `after`. It has to work without them.
- **`returns_to`:** the conversation goes back to an earlier line, often a menu. That line is heard again, so it must also sound right the second time.
- **`requires`:** this has happened before the line is said. Use it to understand the line.
- **Keep secrets.** If `context` says that somebody lies or hides something, the translation must not show more of it than the source does. The same goes for what the packet tells you and the player doesn't know yet.
- **Glossary:** use the given translation. Its ending may change with the grammar.
- **`max_length`** is a hard limit, also for the longest plural or gender form. Chinese, Japanese and Korean signs and their punctuation count as two. Shorten the sentence, not the words.

## Who is a man, who is a woman

Look at `gender` of the speaker, of the listener, and of whoever the line is about.

| `gender` | What to do |
|---|---|
| `male`, `female`, `neuter` | Use the forms of your language |
| `unknown` | Find words that don't show it: another verb, a noun, the present tense, no pronoun. No slashes or brackets such as "zmęczony/a". If everything sounds forced, take the best one and set a `flag`. A title or trade may show it, too: use one only if your language has it for both, or leave it out |
| `varies` | The game knows it while it runs. If `placeholders` has one for it, such as `{WhoGender}`, choose with it (see placeholders.md). Otherwise treat it as `unknown` |

If `listener` is missing and your language needs to know who is spoken to, work it out from the scene. If you can't, set a `flag`.

## Choices and labels

- `"kind": "choice"` is a button that the player presses, usually with words that their character then says. Keep it as short as the source. All choices after the same line have the same form. Some say what the player does ("Wipe it off") and not what he says: follow the source.
- `"kind": "ui"` is a label, a menu entry or the name of a thing. Use the word that games in your language use.

## Back-translation

If the packet asks for it: what your translation really says, word for word, in the source language. It lets somebody check a language that they can't read. So don't copy the source, and don't make it nicer than it is.

## The second look

`note` says why a wording is the way it is. Don't take its word for it: respect the reason if it is right, and change the line if it is wrong. If your new text makes the note wrong, send a new one.

Read the scene as a player who doesn't know the source. Then compare line by line:

1. Does it say the same? Is anything missing, added or misunderstood?
2. Does each person sound like themselves, in every line?
3. Is the way they address each other the same everywhere?
4. Is every gender right, or hidden where nobody can know it?
5. Does every line fit after each of the lines in `after`?
6. Does it give away something that the source hides?
7. Does it sound like your language, or like a translation? Word order, sayings, punctuation.
8. Is every word spelled right, and does each form really exist? Look at every verb and ending.
9. Are the choices short and of the same form?
10. If the packet has a `back_translation`: does it say what the translation really says? To correct it, send it together with the `text`.

Change what is wrong or clearly better. Leave the rest alone: another good wording is no reason.

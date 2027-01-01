# Placeholders and forms

These are Unreal's rules. `apply` checks them, because a mistake shows the player the code instead of the text.

## Plain placeholders

`{Name}`, `{0}`, `%s`, `<b>...</b>`, `<Style>...</>`, `\n` and line breaks stay exactly as they are and appear as often as in the source. They may move to another place in the sentence. Only `%s` and the like without a number must stay in their order.

The packet's `placeholders` says more about some of them:
- `note`: what the game puts there.
- `may_drop`: you may leave it out, such as "he" where the verb already says it.
- `only_in_translation`: you may use it, although the source doesn't. But only if its note fits this line. If the source has no placeholder at all, the game may not fill in the line, and the player would read the code. Then find words that don't need it. If that isn't possible, use it and name the line in your report: `apply` warns about it.

**A name or word that the game puts in can't change its ending.** Build the sentence so that it stays in its basic form and fits whoever it is: in Polish "Tu mieszka {Name}", not "To dom {Name}".

## One or many

    {Count} {Count}|plural(one=day,other=days)

Translate the words inside and use the forms of your language. The packet lists them in `plural_forms` if a line needs them:

    {Count} {Count}|plural(one=dzień,few=dni,many=dni,other=dnia)

- `other` is always needed. In Polish, Russian and Czech it is the form for fractions.
- If verbs or adjectives change too, put them into a plural as well: `{Count}|plural(one=Został,few=Zostały,many=Zostało,other=Zostało) {Count} ...`
- **Leave the plural out if no word changes with the number.** Then the placeholder alone is enough, such as in Polish `{Count} drzwi`, or in Chinese `{Count}天`. If the packet has no `plural_forms`, you never need one.

## Man or woman

    {WhoGender}|gender(Zamknąć go?,Zamknąć ją?)

First the form for a man, then for a woman, then, if needed, for neither. This works only with a placeholder that holds somebody's gender. Use one only if the source or the packet's `placeholders` has it.

## Korean endings

    {Name}|hpp(은,는)

The first form follows a consonant, the second a vowel.

## Rules for all forms

- The `|` stands directly behind the `}`.
- **No form may be empty.** `był{G}|gender(,a)` shows the player the code. Write whole words: `{G}|gender(był,była)`.
- A form with a comma or a closing bracket needs quotes: `{G}|gender("no, zmęczony","no, zmęczona")`.
- A brace that is only a brace is written `` `{ `` and `` `} ``.

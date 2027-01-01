from __future__ import annotations

import re

import pytest

from graphloc.tokens import Rules, broken, compare, width

RULES = Rules("pl", may_drop=frozenset({"he", "him"}), may_add=frozenset({"Gender"}), patterns=(re.compile(r"\[\w+\]"),))

SOUND = [
    ("no placeholder", "Who's there?", "Kto tam?"),
    ("another order", "{Name} has {0} coins.", "{0} monet ma {Name}."),
    ("may be dropped", "Is {he} ill?", "Choruje?"),
    ("only in the translation", "Lock {him} in?", "Zamknąć {Gender}|gender(go,ją)?"),
    ("plural", "{Count} {Count}|plural(one=day,other=days)", "{Count} {Count}|plural(one=dzień,few=dni,many=dni,other=dnia)"),
    ("one more plural", "{Count} {Count}|plural(one=day,other=days) left",
     "{Count}|plural(one=Został,few=Zostały,many=Zostało,other=Zostało) {Count} {Count}|plural(one=dzień,few=dni,many=dni,other=dnia)"),
    ("number only in one form", "{N}|plural(one=a day,other={N} days)", "{N} d."),
    ("comma in a form", "You're tired.", '{Gender}|gender("no, zmęczony","no, zmęczona (bardzo)")'),
    ("escaped brace", "Press `{E`}", "Naciśnij `{E`}"),
    ("tags", "<b>Stop</b>, {Name}! <br>Now.", "{Name}, <b>stój</b>! <br>Już."),
    ("Unreal's tags", "<Loud>Stop</> or <Soft>run</>", "<Soft>Biegnij</> albo <Loud>stój</>"),
    ("tags inside the forms", "<b>Tired</b>", "{Gender}|gender(<b>Zmęczony</b>,<b>Zmęczona</b>)"),
    ("percent signs", "50% of 100%", "50% ze 100%"),
    ("printf", "%s has %d", "%s ma %d"),
    ("numbered printf", "%1$s has %2$d", "%2$d ma %1$s"),
    ("line breaks", "One\nTwo\\n", "Raz\nDwa\\n"),
    ("own pattern", "Press [USE]", "Naciśnij [USE]"),
    ("less than", "I <3 you, 1 < 2", "1 < 2, <3"),
]


@pytest.mark.parametrize(("source", "text"), [case[1:] for case in SOUND], ids=[case[0] for case in SOUND])
def test_sound(source: str, text: str) -> None:
    assert compare(source, text, RULES) == []


BROKEN = [
    ("missing", "Hello, {Name}", "Cześć", "missing-placeholder"),
    ("misspelled", "Hello, {Name}", "Cześć, {name}", "missing-placeholder"),
    ("translated", "{Name}", "{Name} {Imię}", "added-placeholder"),
    ("twice", "Hello, {Name}", "{Name}, {Name}", "wrong-number"),
    ("no end", "Hello, {Name}", "Cześć, {Name", "broken-placeholder"),
    ("empty form: the player would see the code", "He was here", "Był{Gender}|gender(,a) tu", "broken-placeholder"),
    ("one form", "He was here", "{Gender}|gender(był) tu", "broken-placeholder"),
    ("comma without quotes", "He's tired", "{Gender}|gender(no, zmęczony,no, zmęczona)", "broken-placeholder"),
    ("space before the forms", "He was here", "{Gender} |gender(był,była) tu", "broken-placeholder"),
    ("unknown forms", "He was here", "{Gender}|gendr(był,była) tu", "broken-placeholder"),
    ("no closing bracket", "He was here", "{Gender}|gender(był,była tu", "broken-placeholder"),
    ("placeholder only in one form", "Hello, {Name}", "{Gender}|gender({Name},pani)", "wrong-number"),
    ("English plural forms", "{N} {N}|plural(one=day,other=days)", "{N} {N}|plural(one=dzień,other=dni)", "plural-forms"),
    ("unknown plural form", "{N}|plural(one=day,other=days)", "{N}|plural(jeden=dzień,few=dni,many=dni,other=dnia)", "broken-placeholder"),
    ("tag is gone", "<b>Stop</b>", "Stój", "tags"),
    ("tag changed", "<Loud>Stop</>", "<Głośno>Stój</>", "tags"),
    ("tags in the wrong order", "<b>Stop</b>", "</b>Stój<b>", "tags"),
    ("printf in another order", "%s has %d", "%d ma %s", "printf"),
    ("line break is gone", "One\nTwo", "Raz, dwa", "line-breaks"),
    ("own pattern changed", "Press [USE]", "Naciśnij [UŻYJ]", "pattern"),
]


@pytest.mark.parametrize(("source", "text", "code"), [case[1:] for case in BROKEN], ids=[case[0] for case in BROKEN])
def test_broken(source: str, text: str, code: str) -> None:
    assert code in [found for found, _ in compare(source, text, RULES)]


def test_languages_with_other_plurals() -> None:
    assert compare("{N} {N}|plural(one=day,other=days)", "{N}天", Rules("zh-Hans")) == []
    assert broken("{N}|plural(other=日)", "ja") == [] and broken("{N}|plural(other=Tage)", "de") != []
    assert broken("{N}|ordinal(one=st,two=nd,few=rd,other=th)", "en") == []


def test_width() -> None:
    assert width("Zażółć") == width("Zaz\u0307o\u0301łc\u0301") == 6
    assert width("你好。") == 6
    assert width("<b>Tak</b>") == 3
    assert width("{Gender}|gender(był,była)") == 4

from __future__ import annotations

from pathlib import Path

from graphloc.check import check
from graphloc.init import init


def contents(root: Path) -> dict[str, bytes]:
    return {file.relative_to(root).as_posix(): file.read_bytes() for file in sorted(root.rglob("*")) if file.is_file()}


def test_the_example_is_sound(tmp_path: Path) -> None:
    assert {result for _, result in init(tmp_path / "loc")} == {"created"}
    report = check(tmp_path / "loc")
    assert report.problems == [] and report.nodes == 5


def test_files_end_the_same_everywhere(tmp_path: Path) -> None:
    init(tmp_path)
    for name, content in contents(tmp_path).items():
        assert b"\r" not in content and content.endswith(b"\n") and not content.endswith(b"\n\n"), name
        assert not content.startswith(b"\xef\xbb\xbf"), name


def test_a_second_run_changes_nothing(tmp_path: Path) -> None:
    init(tmp_path)
    before = contents(tmp_path)
    assert {result for _, result in init(tmp_path)} == {"kept"}
    assert contents(tmp_path) == before


def test_keeps_what_somebody_wrote(tmp_path: Path) -> None:
    init(tmp_path)
    (tmp_path / "graphloc.json").write_text("mine", encoding="utf-8")
    (tmp_path / "scenes" / "miller_arrives.json").unlink()
    init(tmp_path)
    assert (tmp_path / "graphloc.json").read_text(encoding="utf-8") == "mine"
    assert not (tmp_path / "scenes" / "miller_arrives.json").exists()


def test_brings_newer_schemas(tmp_path: Path) -> None:
    init(tmp_path)
    (tmp_path / "schemas" / "scene.schema.json").write_text("{}", encoding="utf-8")
    assert (tmp_path / "schemas" / "scene.schema.json", "updated") in init(tmp_path)

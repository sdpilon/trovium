"""Strict metadata-blind placement: mirroring, safety, and CLI contract."""

from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
from typing import Any

import pytest

from trovium import place


def _run(argv: list[str]) -> tuple[int, dict[str, Any], str]:
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = place.main(argv)
    payload = json.loads(out.getvalue()) if out.getvalue() else {}
    return code, payload, err.getvalue()


def _source_tree(tmp_path: Path) -> tuple[Path, Path]:
    source = tmp_path / "source"
    destination = tmp_path / "library"
    destination.mkdir()
    package = source / "book-package"
    nested = package / "extras" / "art"
    nested.mkdir(parents=True)
    (package / "Book Name - Author.epub").write_bytes(b"book")
    (package / "cover image.jpg").write_bytes(b"cover")
    (package / ".hidden-sidecar").write_bytes(b"hidden")
    (nested / "map.pdf").write_bytes(b"map")
    (source / "loose file.pdf").write_bytes(b"loose")
    return source, destination


def test_mirror_preserves_paths_names_and_hardlinks(tmp_path: Path) -> None:
    source, destination = _source_tree(tmp_path)

    code, record, _error = _run(
        [
            "--source",
            str(source),
            "--destination",
            str(destination),
            "--json",
            "compact",
        ]
    )

    assert code == 0
    expected = [
        "book-package/Book Name - Author.epub",
        "book-package/cover image.jpg",
        "book-package/.hidden-sidecar",
        "book-package/extras/art/map.pdf",
        "loose file.pdf",
    ]
    for relative in expected:
        placed = destination / relative
        original = source / relative
        assert placed.read_bytes() == original.read_bytes()
        assert os.path.samefile(placed, original)

    assert record["source"] == "place"
    assert record["dry_run"] is False
    assert record["declared"]["mode"] == "hardlink"
    assert record["counts"]["ingested"] == 2
    assert record["counts"]["total"] == 2
    actions = [action for item in record["items"] for action in item["actions"]]
    assert {action["op"] for action in actions} == {"hardlink"}
    assert all(action.get("note") is None for action in actions)


def test_rerun_is_idempotent_and_reports_already_handled(tmp_path: Path) -> None:
    source, destination = _source_tree(tmp_path)
    _run(["--source", str(source), "--destination", str(destination)])
    before = sorted(
        (path.relative_to(destination), path.stat().st_ino)
        for path in destination.rglob("*")
        if path.is_file()
    )

    code, record, _error = _run(
        ["--source", str(source), "--destination", str(destination)]
    )

    assert code == 0
    assert record["counts"]["already_handled"] == 2
    assert record["counts"]["ingested"] == 0
    assert all(item["actions"] == [] for item in record["items"])
    after = sorted(
        (path.relative_to(destination), path.stat().st_ino)
        for path in destination.rglob("*")
        if path.is_file()
    )
    assert after == before


def test_dry_run_plans_the_same_actions_without_writing(tmp_path: Path) -> None:
    source, destination = _source_tree(tmp_path)

    code, dry, _error = _run(
        [
            "--source",
            str(source),
            "--destination",
            str(destination),
            "--dry-run",
        ]
    )
    assert code == 0
    assert dry["dry_run"] is True
    assert list(destination.iterdir()) == []

    code, real, _error = _run(
        ["--source", str(source), "--destination", str(destination)]
    )
    assert code == 0
    assert real["items"] == dry["items"]
    assert real["counts"] == dry["counts"]


def test_copy_mode_uses_copies_and_keeps_source(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    original = source / "file.mkv"
    original.write_bytes(b"payload")
    destination = tmp_path / "library"
    destination.mkdir()

    code, record, _error = _run(
        [
            "--source",
            str(source),
            "--destination",
            str(destination),
            "--mode",
            "copy",
        ]
    )

    assert code == 0
    placed = destination / "file.mkv"
    assert placed.read_bytes() == b"payload"
    assert original.exists()
    assert not os.path.samefile(placed, original)
    action = record["items"][0]["actions"][0]
    assert action["op"] == "copy"


def test_move_mode_moves_files_and_keeps_layout(tmp_path: Path) -> None:
    source = tmp_path / "source"
    package = source / "package"
    (package / "nested").mkdir(parents=True)
    (package / "nested" / "file.mkv").write_bytes(b"payload")
    destination = tmp_path / "library"
    destination.mkdir()

    code, record, _error = _run(
        [
            "--source",
            str(source),
            "--destination",
            str(destination),
            "--mode",
            "move",
        ]
    )

    assert code == 0
    placed = destination / "package" / "nested" / "file.mkv"
    assert placed.read_bytes() == b"payload"
    assert not (package / "nested" / "file.mkv").exists()
    assert record["items"][0]["actions"][0]["op"] == "move"


def test_existing_matching_files_skip_and_only_missing_files_are_placed(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    package = source / "package"
    package.mkdir(parents=True)
    (package / "already.txt").write_bytes(b"one")
    (package / "missing.txt").write_bytes(b"two")
    destination = tmp_path / "library"
    (destination / "package").mkdir(parents=True)
    (destination / "package" / "already.txt").write_bytes(b"one")

    code, record, _error = _run(
        ["--source", str(source), "--destination", str(destination)]
    )

    assert code == 0
    item = record["items"][0]
    assert item["disposition"] == "ingested"
    assert [action["to"] for action in item["actions"]] == [
        str(destination / "package" / "missing.txt")
    ]
    assert not os.path.samefile(
        destination / "package" / "already.txt",
        package / "already.txt",
    )


def test_collision_is_item_error_without_partial_placement(tmp_path: Path) -> None:
    source = tmp_path / "source"
    package = source / "package"
    package.mkdir(parents=True)
    (package / "a.txt").write_bytes(b"source-a")
    (package / "b.txt").write_bytes(b"source-b")
    (package / "c.txt").write_bytes(b"source-c")
    destination = tmp_path / "library"
    (destination / "package").mkdir(parents=True)
    (destination / "package" / "a.txt").write_bytes(b"existing-a")
    (destination / "package" / "b.txt").write_bytes(b"existing-b")

    code, record, _error = _run(
        ["--source", str(source), "--destination", str(destination)]
    )

    assert code == 0
    item = record["items"][0]
    assert item["disposition"] == "error"
    assert "different content" in item["reason"]
    assert item["actions"] == []
    assert (destination / "package" / "a.txt").read_bytes() == b"existing-a"
    assert (destination / "package" / "b.txt").read_bytes() == b"existing-b"
    assert not (destination / "package" / "c.txt").exists()


def test_destination_only_files_are_never_deleted(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / "incoming.txt").write_bytes(b"new")
    destination = tmp_path / "library"
    destination.mkdir()
    (destination / "keep.txt").write_bytes(b"old")

    code, _record, _error = _run(
        ["--source", str(source), "--destination", str(destination)]
    )

    assert code == 0
    assert (destination / "keep.txt").read_bytes() == b"old"
    assert (destination / "incoming.txt").read_bytes() == b"new"


def test_hardlink_cross_filesystem_is_error_and_never_falls_back_to_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / "file.mkv").write_bytes(b"payload")
    destination = tmp_path / "library"
    destination.mkdir()
    monkeypatch.setattr(place, "same_filesystem", lambda *_args: False)

    code, record, _error = _run(
        ["--source", str(source), "--destination", str(destination)]
    )

    assert code == 0
    item = record["items"][0]
    assert item["disposition"] == "error"
    assert "cross filesystems" in item["reason"]
    assert item["actions"] == []
    assert not (destination / "file.mkv").exists()
    assert (source / "file.mkv").read_bytes() == b"payload"


def test_link_failure_rolls_back_the_item_without_copying(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "source"
    package = source / "package"
    package.mkdir(parents=True)
    (package / "first.txt").write_bytes(b"one")
    (package / "second.txt").write_bytes(b"two")
    destination = tmp_path / "library"
    destination.mkdir()

    real_link = os.link

    def fail_second(src: Path | str, dst: Path | str) -> None:
        if Path(src).name == "second.txt":
            raise OSError(18, "Invalid cross-device link")
        real_link(src, dst)

    monkeypatch.setattr(os, "link", fail_second)

    code, record, _error = _run(
        ["--source", str(source), "--destination", str(destination)]
    )

    assert code == 0
    item = record["items"][0]
    assert item["disposition"] == "error"
    assert item["actions"] == []
    assert not (destination / "package" / "first.txt").exists()
    assert not (destination / "package" / "second.txt").exists()
    assert (package / "first.txt").exists()
    assert (package / "second.txt").exists()


def test_unsupported_symlink_is_item_error_and_nothing_is_placed(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    package = source / "package"
    package.mkdir(parents=True)
    (package / "real.txt").write_bytes(b"real")
    (package / "link.txt").symlink_to(package / "real.txt")
    destination = tmp_path / "library"
    destination.mkdir()

    code, record, _error = _run(
        ["--source", str(source), "--destination", str(destination)]
    )

    assert code == 0
    item = record["items"][0]
    assert item["disposition"] == "error"
    assert "unsupported non-regular entry" in item["reason"]
    assert not (destination / "package").exists()


def test_empty_directory_is_reported_not_placed(tmp_path: Path) -> None:
    source = tmp_path / "source"
    (source / "empty").mkdir(parents=True)
    destination = tmp_path / "library"
    destination.mkdir()

    code, record, _error = _run(
        ["--source", str(source), "--destination", str(destination)]
    )

    assert code == 0
    item = record["items"][0]
    assert item["name"] == "empty"
    assert item["disposition"] == "rejected_out_of_scope"
    assert item["reason"] == "no regular files"
    assert not (destination / "empty").exists()


def test_on_fail_stop_halts_after_first_item_error(tmp_path: Path) -> None:
    source = tmp_path / "source"
    (source / "a-bad").mkdir(parents=True)
    (source / "a-bad" / "file.txt").write_bytes(b"source")
    (source / "b-good").mkdir()
    (source / "b-good" / "file.txt").write_bytes(b"good")
    destination = tmp_path / "library"
    (destination / "a-bad").mkdir(parents=True)
    (destination / "a-bad" / "file.txt").write_bytes(b"different")

    code, record, _error = _run(
        [
            "--source",
            str(source),
            "--destination",
            str(destination),
            "--on-fail",
            "stop",
        ]
    )

    assert code == 0
    assert [item["name"] for item in record["items"]] == ["a-bad"]
    assert not (destination / "b-good").exists()


def test_move_removes_redundant_source_when_destination_already_matches(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / "file.txt").write_bytes(b"same")
    destination = tmp_path / "library"
    destination.mkdir()
    (destination / "file.txt").write_bytes(b"same")

    code, record, _error = _run(
        [
            "--source",
            str(source),
            "--destination",
            str(destination),
            "--mode",
            "move",
        ]
    )

    assert code == 0
    item = record["items"][0]
    assert item["disposition"] == "already_handled"
    assert [action["op"] for action in item["actions"]] == ["delete"]
    assert not (source / "file.txt").exists()
    assert (destination / "file.txt").read_bytes() == b"same"


def test_misuse_refuses_missing_or_overlapping_paths(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "source"
    source.mkdir()
    destination = tmp_path / "library"
    destination.mkdir()

    code = place.main(
        ["--source", str(tmp_path / "missing"), "--destination", str(destination)]
    )
    assert code == place.EXIT_MISUSE
    assert "does not exist" in capsys.readouterr().err

    code = place.main(["--source", str(source), "--destination", str(source)])
    assert code == place.EXIT_MISUSE
    assert "must not overlap" in capsys.readouterr().err

    nested = source / "nested"
    nested.mkdir()
    code = place.main(["--source", str(source), "--destination", str(nested)])
    assert code == place.EXIT_MISUSE
    assert "must not overlap" in capsys.readouterr().err

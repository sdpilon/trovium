"""Configured category routing over the strict placement primitive."""

from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
from typing import Any

import pytest

from trovium import link


@pytest.fixture(autouse=True)
def _clear_source_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(link.SOURCE_ENV, raising=False)
    monkeypatch.delenv(link.LIBRARY_ROOT_ENV, raising=False)


def _run(argv: list[str]) -> tuple[int, dict[str, Any], str]:
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = link.main(argv)
    payload = json.loads(out.getvalue()) if out.getvalue() else {}
    return code, payload, err.getvalue()


def _layout(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    source = tmp_path / "torrents"
    library = tmp_path / "media"
    (source / "books" / "Book Torrent").mkdir(parents=True)
    (source / "books" / "Book Torrent" / "Book.epub").write_bytes(b"book")
    (source / "books" / "Book Torrent" / "cover.jpg").write_bytes(b"cover")
    (source / "movies" / "Movie Torrent").mkdir(parents=True)
    (source / "movies" / "Movie Torrent" / "Movie.mkv").write_bytes(b"movie")
    (source / "unmapped").mkdir(parents=True)
    (source / "unmapped" / "ignore.bin").write_bytes(b"ignore")
    config = tmp_path / "config.ini"
    config.write_text(
        "[meta]\nschema_version = 1\n"
        f"[library]\nroot = {library}\n"
        f"[source]\nmode = disk\npath = {source}\n"
        "[place]\nmode = hardlink\nroutes = books=books, movies=movies\n",
        encoding="utf-8",
    )
    return config, source, library, library


def test_link_reads_routes_from_config_and_mirrors_categories(tmp_path: Path) -> None:
    config, _source, _library_root, library = _layout(tmp_path)
    (library / "books").mkdir(parents=True)
    (library / "movies").mkdir(parents=True)

    code, record, _error = _run(["--config", str(config)])

    assert code == 0
    book = library / "books" / "Book Torrent" / "Book.epub"
    cover = library / "books" / "Book Torrent" / "cover.jpg"
    movie = library / "movies" / "Movie Torrent" / "Movie.mkv"
    assert book.read_bytes() == b"book"
    assert cover.read_bytes() == b"cover"
    assert movie.read_bytes() == b"movie"
    assert os.path.samefile(
        book, tmp_path / "torrents" / "books" / "Book Torrent" / "Book.epub"
    )
    assert not (library / "unmapped").exists()

    assert record["source"] == "link"
    assert record["dry_run"] is False
    assert record["declared"]["mode"] == "hardlink"
    assert [(route["source"], route["destination"]) for route in record["routes"]] == [
        ("books", "books"),
        ("movies", "movies"),
    ]
    assert record["routes"][0]["counts"]["ingested"] == 1
    assert record["routes"][1]["counts"]["ingested"] == 1
    assert record["counts"]["ingested"] == 2
    assert record["counts"]["total"] == 2
    assert book.name == "Book.epub"
    assert cover.name == "cover.jpg"


def test_link_dry_run_changes_nothing(tmp_path: Path) -> None:
    config, _source, _library_root, library = _layout(tmp_path)
    (library / "books").mkdir(parents=True)
    (library / "movies").mkdir(parents=True)

    code, record, _error = _run(["--config", str(config), "--dry-run"])

    assert code == 0
    assert record["dry_run"] is True
    assert list((library / "books").iterdir()) == []
    assert list((library / "movies").iterdir()) == []
    assert record["counts"]["ingested"] == 2
    actions = [
        action
        for route in record["routes"]
        for item in route["items"]
        for action in item["actions"]
    ]
    assert len(actions) == 3
    assert {action["op"] for action in actions} == {"hardlink"}


def test_link_routes_override_config_and_support_explicit_flags(
    tmp_path: Path,
) -> None:
    config, source, library, _library_root = _layout(tmp_path)
    (library / "movies").mkdir(parents=True)

    code, record, _error = _run(
        [
            "--config",
            str(config),
            "--source",
            str(source),
            "--library-root",
            str(library),
            "--route",
            "movies=movies",
            "--json",
            "compact",
        ]
    )

    assert code == 0
    assert [(route["source"], route["destination"]) for route in record["routes"]] == [
        ("movies", "movies")
    ]
    assert (library / "movies" / "Movie Torrent" / "Movie.mkv").exists()
    assert not (library / "books").exists()


def test_link_works_without_config_when_flags_are_explicit(tmp_path: Path) -> None:
    _config, source, library, _library_root = _layout(tmp_path)
    (library / "movies").mkdir(parents=True)

    code, record, _error = _run(
        [
            "--source",
            str(source),
            "--library-root",
            str(library),
            "--route",
            "movies=movies",
        ]
    )

    assert code == 0
    assert record["declared"]["source"] == str(source.resolve())
    assert record["declared"]["routes"] == [
        {"source": "movies", "destination": "movies"}
    ]


def test_link_uses_explicit_copy_mode_from_config(tmp_path: Path) -> None:
    config, source, library, _library_root = _layout(tmp_path)
    (library / "books").mkdir(parents=True)
    (library / "movies").mkdir(parents=True)
    config.write_text(
        config.read_text(encoding="utf-8").replace("mode = hardlink", "mode = copy"),
        encoding="utf-8",
    )

    code, record, _error = _run(["--config", str(config)])

    assert code == 0
    assert record["declared"]["mode"] == "copy"
    placed = library / "books" / "Book Torrent" / "Book.epub"
    assert placed.read_bytes() == b"book"
    assert not os.path.samefile(placed, source / "books" / "Book Torrent" / "Book.epub")


def test_link_validates_all_routes_before_writing(tmp_path: Path) -> None:
    config, _source, library, _library_root = _layout(tmp_path)
    (library / "books").mkdir(parents=True)
    # library/movies is intentionally missing
    config.write_text(
        config.read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    code, record, error = _run(["--config", str(config)])

    assert code == link.EXIT_MISUSE
    assert record == {}
    assert "movies" in error
    assert list((library / "books").iterdir()) == []


def test_link_refuses_missing_routes(tmp_path: Path) -> None:
    config, _source, library, _library_root = _layout(tmp_path)
    (library / "books").mkdir(parents=True)
    (library / "movies").mkdir(parents=True)
    config.write_text(
        "[meta]\nschema_version = 1\n"
        f"[library]\nroot = {library}\n"
        f"[source]\nmode = disk\npath = {tmp_path / 'torrents'}\n",
        encoding="utf-8",
    )

    code, record, error = _run(["--config", str(config)])

    assert code == link.EXIT_MISUSE
    assert record == {}
    assert "no place routes configured" in error


def test_link_refuses_overlapping_routes_before_writing(tmp_path: Path) -> None:
    config, _source, library, _library_root = _layout(tmp_path)
    (library / "books").mkdir(parents=True)
    (library / "movies").mkdir(parents=True)

    code, record, error = _run(
        [
            "--config",
            str(config),
            "--route",
            "books=books",
            "--route",
            "books=movies",
        ]
    )

    assert code == link.EXIT_MISUSE
    assert record == {}
    assert "duplicate" in error
    assert list((library / "books").iterdir()) == []

    code, record, error = _run(
        [
            "--config",
            str(config),
            "--route",
            "books=books",
            "--route",
            "movies=books",
        ]
    )
    assert code == link.EXIT_MISUSE
    assert record == {}
    assert "overlap" in error
    assert list((library / "books").iterdir()) == []

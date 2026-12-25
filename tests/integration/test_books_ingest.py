"""Integration tests: the books-profile disk journey."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests.books_support import make_epub, make_opf
from trovium import cli
from trovium.profiles.base import Classification
from trovium.profiles.books import BooksProfile


@pytest.fixture(autouse=True)
def _isolated_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(cli.CLIENT_URL_ENV, raising=False)


def _run(source: Path, library: Path, *extra: str) -> tuple[int, dict[str, Any]]:
    import contextlib
    import io

    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        code = cli.main(
            [
                "--profile",
                "books",
                "--source",
                str(source),
                "--library-root",
                str(library),
                *extra,
            ]
        )
    payload = json.loads(buffer.getvalue()) if buffer.getvalue() else {}
    return code, payload


def _make_source(tmp_path: Path) -> Path:
    source = tmp_path / "source"
    source.mkdir()

    make_epub(
        source / "Jane Doe - The Great Book (2020).epub",
        title="Embedded Title",
        author="Jane Doe",
        year=2020,
    )
    (source / "Alice Author - The PDF Book (2021).pdf").write_bytes(b"%PDF-1.4")
    (source / "mystery file.epub").write_bytes(b"not a zip")

    solo = source / "Solo Book"
    make_epub(solo / "Solo Book (2018).epub")
    make_opf(
        solo / "metadata.opf",
        title="Solo Book",
        author="Folder Author",
        year=2018,
    )
    (solo / "cover.jpg").write_bytes(b"image")

    pair = source / "Two Books"
    make_epub(pair / "First Author - First Book (2017).epub")
    make_epub(pair / "Second Author - Second Book (2016).epub")
    (pair / "cover.jpg").write_bytes(b"image")
    return source


def test_books_ingest_places_ebooks_and_preserves_names(tmp_path: Path) -> None:
    source, library = _make_source(tmp_path), tmp_path / "library"
    library.mkdir()

    code, record = _run(source, library, "--mode", "copy")

    assert code == 0
    assert record["declared"]["profile"] == "books"
    assert record["declared"]["category"] == "all"
    by_name = {item["name"]: item for item in record["items"]}

    embedded = by_name["Jane Doe - The Great Book (2020)"]
    assert embedded["disposition"] == "ingested"
    assert embedded["kind"] == "book"
    assert embedded["details"]["metadata_source"] == "epub"
    assert embedded["destination"] == str(
        library / "books" / "Jane Doe" / "Embedded Title (2020)"
    )
    assert (
        Path(embedded["destination"]) / "Jane Doe - The Great Book (2020).epub"
    ).read_bytes()

    pdf = by_name["Alice Author - The PDF Book (2021)"]
    assert pdf["disposition"] == "ingested"
    assert pdf["details"]["metadata_source"] == "filename"
    assert pdf["destination"] == str(
        library / "books" / "Alice Author" / "The PDF Book (2021)"
    )

    solo = by_name["Solo Book (2018)"]
    assert solo["disposition"] == "ingested"
    assert solo["details"]["metadata_source"] == "opf"
    solo_dir = Path(solo["destination"])
    assert solo_dir.name == "Solo Book (2018)"
    assert (solo_dir / "cover.jpg").read_bytes() == b"image"
    assert (solo_dir / "metadata.opf").exists()

    first = by_name["First Author - First Book (2017)"]
    second = by_name["Second Author - Second Book (2016)"]
    assert first["destination"] == str(
        library / "books" / "First Author" / "First Book (2017)"
    )
    assert second["destination"] == str(
        library / "books" / "Second Author" / "Second Book (2016)"
    )
    assert not (Path(first["destination"]) / "cover.jpg").exists()

    ambiguous = by_name["mystery file"]
    assert ambiguous["disposition"] == "unresolvable"
    assert ambiguous["reason"]
    assert record["counts"]["total"] == len(record["items"])


def test_books_second_run_is_a_no_op(tmp_path: Path) -> None:
    source, library = _make_source(tmp_path), tmp_path / "library"
    library.mkdir()
    _run(source, library, "--mode", "copy")
    before = sorted(str(path) for path in library.rglob("*"))

    code, record = _run(source, library, "--mode", "copy")
    by_name = {item["name"]: item for item in record["items"]}

    assert code == 0
    assert record["counts"]["ingested"] == 0
    assert sorted(str(path) for path in library.rglob("*")) == before
    assert by_name["Jane Doe - The Great Book (2020)"]["disposition"] == (
        "already_handled"
    )
    assert by_name["Alice Author - The PDF Book (2021)"]["disposition"] == (
        "already_handled"
    )
    assert by_name["mystery file"]["disposition"] == "unresolvable"


def test_books_category_filter_rejects_video_scope(tmp_path: Path) -> None:
    source, library = _make_source(tmp_path), tmp_path / "library"
    library.mkdir()

    code, record = _run(source, library, "--category", "movie")

    assert code == 2
    assert record == {}


def test_sibling_epub_shares_metadata_across_formats(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    library = tmp_path / "library"
    library.mkdir()
    make_epub(
        source / "Sample Title - Sample Author.epub",
        title="Sample Title",
        author="Sample Author",
        year=2020,
    )
    (source / "Sample Title - Sample Author.azw3").write_bytes(b"azw3")

    code, record = _run(source, library, "--mode", "move")

    assert code == 0
    by_format = {
        item["details"]["format"]: item
        for item in record["items"]
        if item.get("details")
    }
    assert by_format["epub"]["details"]["metadata_source"] == "epub"
    assert by_format["azw3"]["details"]["metadata_source"] == "epub+sibling"
    expected = str(library / "books" / "Sample Author" / "Sample Title (2020)")
    assert by_format["epub"]["destination"] == expected
    assert by_format["azw3"]["destination"] == expected
    placed = library / "books" / "Sample Author" / "Sample Title (2020)"
    assert (placed / "Sample Title - Sample Author.epub").exists()
    assert (placed / "Sample Title - Sample Author.azw3").exists()


def test_ambiguous_sibling_pairing_is_unresolvable(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    library = tmp_path / "library"
    library.mkdir()
    make_epub(source / "Book.epub", title="Book", author="Author", year=2020)
    (source / "Book.EPUB").write_bytes(b"not a zip")
    (source / "Book.azw3").write_bytes(b"azw3")
    if len(list(source.glob("Book.*"))) < 3:
        pytest.skip("filesystem cannot hold two same-stem EPUBs")

    code, record = _run(source, library, "--mode", "copy")

    assert code == 0
    assert any(
        item["disposition"] == "unresolvable"
        and "ambiguous" in (item.get("reason") or "")
        for item in record["items"]
    )
    assert any(
        item["disposition"] == "ingested"
        and item.get("details", {}).get("format") == "epub"
        and item["details"]["metadata_source"] == "epub"
        for item in record["items"]
    )
    assert not (library / "books" / "Author" / "Book (2020)" / "Book.azw3").exists()


def test_multi_author_anthology_dry_run_and_ingest_stay_bounded(
    tmp_path: Path,
) -> None:
    source, library = tmp_path / "source", tmp_path / "library"
    source.mkdir()
    library.mkdir()
    authors = [
        "Ray Bradbury",
        "Amelia Reynolds Long",
        "Anthony Melville Rud",
        "Arthur Train",
        "Clark Ashton Smith",
        *[f"Extra Author {index}" for index in range(35)],
    ]
    make_epub(
        source / "99 Classic Science-Fiction Short Stories.epub",
        title="99 Classic Science-Fiction Short Stories",
        authors=authors,
    )
    expected = (
        library
        / "books"
        / "Bradbury, Long, Rud, Train, Smith, et al."
        / "99 Classic Science-Fiction Short Stories"
    )

    code, dry_record = _run(source, library, "--mode", "hardlink", "--dry-run")

    assert code == 0
    dry_item = dry_record["items"][0]
    assert dry_item["disposition"] == "ingested"
    assert dry_item["destination"] == str(expected)
    assert dry_item["details"]["authors"] == authors
    assert not expected.exists()

    code, record = _run(source, library, "--mode", "copy")

    assert code == 0
    item = record["items"][0]
    assert item["disposition"] == "ingested"
    assert (expected / "99 Classic Science-Fiction Short Stories.epub").exists()


def test_unstatable_destination_is_a_per_item_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, library = tmp_path / "source", tmp_path / "library"
    source.mkdir()
    library.mkdir()
    (library / "books").mkdir()
    make_epub(source / "Book.epub", title="Book", author="Author", year=2020)

    def long_destination(
        self: BooksProfile,
        _classification: Classification,
        library_root: Path,
    ) -> Path:
        return library_root / "books" / ("x" * 300)

    monkeypatch.setattr(BooksProfile, "destination", long_destination)

    code, record = _run(source, library, "--dry-run")

    assert code == 0
    item = record["items"][0]
    assert item["disposition"] == "error"
    assert "cannot compare with" in item["reason"]

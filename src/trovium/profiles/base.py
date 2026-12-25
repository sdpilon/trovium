"""The media-profile boundary.

A profile answers the domain questions the ingest engine must not know:
which files belong to a candidate, how to interpret a candidate's name, and
where the resulting library item belongs. The engine owns sources, placement,
conflict handling, idempotency, and the record envelope.

Profiles are code modules with a small contract. Adding one is a module plus a
registration line, not a new application and not a DSL.
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import ClassVar

_ILLEGAL = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
MAX_COMPONENT_BYTES = 255


def truncate_utf8(value: str, max_bytes: int) -> str:
    """Truncate ``value`` to at most ``max_bytes`` UTF-8 bytes, on a boundary."""
    if max_bytes <= 0:
        return ""
    encoded = value.encode("utf-8")
    if len(encoded) <= max_bytes:
        return value
    return encoded[:max_bytes].decode("utf-8", errors="ignore")


def clean_component(
    value: str,
    *,
    max_bytes: int | None = MAX_COMPONENT_BYTES,
    strip_trailing_dot: bool = True,
) -> str:
    """Sanitize a path component, optionally truncating to ``max_bytes``.

    Unlike :func:`safe_component`, an empty result stays empty so callers that
    need a specific fallback (or a suffix-preserving truncation) can handle it.
    """
    cleaned = _ILLEGAL.sub("", value).strip()
    if strip_trailing_dot:
        cleaned = cleaned.rstrip(".")
    if max_bytes is not None:
        cleaned = truncate_utf8(cleaned, max_bytes).strip()
        if strip_trailing_dot:
            cleaned = cleaned.rstrip(".")
    return cleaned


def safe_component(value: str, *, max_bytes: int = MAX_COMPONENT_BYTES) -> str:
    """A path component with illegal characters removed; never empty."""
    return clean_component(value, max_bytes=max_bytes) or "Unknown"


@dataclass(frozen=True)
class CandidateGroup:
    """One candidate's display name and the files that travel with it."""

    name: str
    files: tuple[Path, ...]
    root: Path | None = None


@dataclass(frozen=True)
class Classification:
    """The resolved meaning of one candidate, in profile-defined terms."""

    profile: str
    kind: str
    title: str | None = None
    details: Mapping[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class Unresolved:
    """A specific reason a profile cannot classify a candidate."""

    reason: str


@dataclass(frozen=True)
class NamePlan:
    """One file's rename target, or a reason it cannot be named safely."""

    source: Path
    name: str | None
    reason: str | None = None


class Profile(ABC):
    """A media type's membership, grouping, classification, and layout."""

    name: ClassVar[str]
    categories: ClassVar[tuple[str, ...]]
    extensions: ClassVar[frozenset[str]]

    def is_member(self, path: Path) -> bool:
        """True when ``path`` is a media file this profile can ingest."""
        return path.suffix.lower() in self.extensions

    def is_incidental(self, path: Path) -> bool:
        """True for release clutter that must never be a candidate on its own."""
        return False

    def collect_files(self, root: Path) -> tuple[Path, ...]:
        """All member files at or beneath ``root``, incidental files excluded."""
        if not root.exists():
            return ()
        if root.is_file():
            return (
                (root,) if self.is_member(root) and not self.is_incidental(root) else ()
            )
        return tuple(
            sorted(
                path
                for path in root.rglob("*")
                if path.is_file()
                and self.is_member(path)
                and not self.is_incidental(path)
            )
        )

    @abstractmethod
    def groups(self, entry: Path) -> tuple[CandidateGroup, ...]:
        """Split one source entry into zero or more candidates."""

    @abstractmethod
    def classify(self, group: CandidateGroup) -> Classification | Unresolved | None:
        """Classify a candidate, or return ``None`` when it cannot be resolved.

        A profile may return :class:`Unresolved` with a specific reason; the
        engine emits that reason instead of its generic grammar message.
        """

    @abstractmethod
    def destination(self, classification: Classification, library_root: Path) -> Path:
        """Derive the library destination for a resolved classification."""

    def plan_names(
        self, classification: Classification, files: tuple[Path, ...]
    ) -> tuple[NamePlan, ...]:
        """Plan one target name per file; identity by default."""
        return tuple(NamePlan(path, path.name) for path in files)

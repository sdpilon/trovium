"""``trovium-place``: strict metadata-blind placement for one tree.

The step mirrors one source directory into one destination directory while
preserving every relative path and filename. It reads no metadata, applies no
extension filter, derives no layout, and never renames. Placement is additive:
matching existing files are skipped, conflicting files are per-item errors,
and destination-only files are left untouched.

Hardlink failure is an error, never a silent copy fallback. Contract:
``specs/010-file-placement/spec.md``.
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import sys
from argparse import ArgumentParser, Namespace
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from trovium.library import file_digest
from trovium.placement import same_filesystem
from trovium.record import (
    Action,
    ActionKind,
    Disposition,
    JsonStyle,
    Mode,
    OnFail,
    fail,
)

EXIT_OK = 0
EXIT_MISUSE = 2
PLACE_MODES = (Mode.HARDLINK.value, Mode.COPY.value, Mode.MOVE.value)


class MisuseError(Exception):
    """A refused invocation; carries the message naming the cause."""


@dataclass(frozen=True)
class PlaceDeclared:
    """The placement options echoed into the record."""

    source: str
    destination: str
    mode: Mode
    on_fail: OnFail

    def to_json(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "destination": self.destination,
            "mode": self.mode.value,
            "on_fail": self.on_fail.value,
        }


@dataclass
class PlaceItem:
    """One top-level source entry's placement outcome."""

    name: str
    disposition: Disposition
    destination: str | None = None
    reason: str | None = None
    actions: list[Action] = field(default_factory=list)

    def to_json(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "disposition": self.disposition.value,
            "reason": self.reason,
            "destination": self.destination,
            "actions": [action.to_json() for action in self.actions],
        }


@dataclass
class PlaceSummary:
    """The record of one placement run."""

    dry_run: bool
    declared: PlaceDeclared
    items: list[PlaceItem] = field(default_factory=list)

    def counts(self) -> dict[str, int]:
        counts = {disposition.value: 0 for disposition in Disposition}
        for item in self.items:
            counts[item.disposition.value] += 1
        counts["total"] = len(self.items)
        return counts

    def to_json(self) -> dict[str, Any]:
        return {
            "source": "place",
            "dry_run": self.dry_run,
            "declared": self.declared.to_json(),
            "items": [item.to_json() for item in self.items],
            "counts": self.counts(),
        }


def build_parser() -> ArgumentParser:
    parser = ArgumentParser(
        prog="trovium-place",
        description=(
            "Mirror one source tree into a destination tree, preserving names."
        ),
    )
    parser.add_argument("--source", required=True, help="source directory")
    parser.add_argument(
        "--destination",
        required=True,
        help="destination directory (must already exist)",
    )
    parser.add_argument(
        "--mode",
        choices=PLACE_MODES,
        default=Mode.HARDLINK.value,
        help="explicit placement mode (default: hardlink)",
    )
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--on-fail",
        choices=[item.value for item in OnFail],
        default=OnFail.CONTINUE.value,
    )
    parser.add_argument(
        "--json",
        choices=[item.value for item in JsonStyle],
        default=JsonStyle.PRETTY.value,
    )
    return parser


def validate_directory(
    value: str | Path,
    *,
    name: str,
    writable: bool,
) -> Path:
    path = Path(value).expanduser().resolve()
    if not path.exists():
        raise MisuseError(f"{name} does not exist: {path}")
    if not path.is_dir():
        raise MisuseError(f"{name} is not a directory: {path}")
    if not os.access(path, os.R_OK | os.X_OK):
        raise MisuseError(f"{name} is not readable: {path}")
    if writable and not os.access(path, os.W_OK | os.X_OK):
        raise MisuseError(f"{name} is not writable: {path}")
    return path


def validate_disjoint(source: Path, destination: Path) -> None:
    """Refuse overlapping source and destination trees."""
    if (
        source == destination
        or source.is_relative_to(destination)
        or destination.is_relative_to(source)
    ):
        raise MisuseError(
            f"source and destination must not overlap: {source} and {destination}"
        )


def resolve_paths(source: str | Path, destination: str | Path) -> tuple[Path, Path]:
    """Resolve and validate one placement invocation's paths."""
    source_path = validate_directory(source, name="--source", writable=False)
    destination_path = validate_directory(
        destination, name="--destination", writable=True
    )
    validate_disjoint(source_path, destination_path)
    return source_path, destination_path


@dataclass(frozen=True)
class _Entry:
    """A top-level source entry and its regular files."""

    name: str
    destination: Path
    files: tuple[tuple[Path, Path], ...]
    error: str | None = None


def _scan_entry(entry: Path, destination: Path) -> _Entry:
    """Collect regular files under one top-level entry without following links."""
    try:
        info = entry.lstat()
    except OSError as error:
        return _Entry(
            entry.name,
            destination / entry.name,
            (),
            f"cannot inspect {entry.name}: {error.strerror or error}",
        )
    if stat.S_ISREG(info.st_mode):
        return _Entry(
            entry.name,
            destination / entry.name,
            ((entry, Path(entry.name)),),
        )
    if not stat.S_ISDIR(info.st_mode):
        kind = "symlink" if stat.S_ISLNK(info.st_mode) else "special file"
        return _Entry(
            entry.name,
            destination / entry.name,
            (),
            f"unsupported non-regular entry: {entry.name} ({kind})",
        )

    files: list[tuple[Path, Path]] = []

    def walk(directory: Path, relative: Path) -> str | None:
        try:
            children = sorted(directory.iterdir(), key=lambda child: child.name)
        except OSError as error:
            return f"cannot read {directory}: {error.strerror or error}"
        for child in children:
            try:
                child_info = child.lstat()
            except OSError as error:
                return f"cannot inspect {child}: {error.strerror or error}"
            child_relative = relative / child.name
            destination_relative = Path(entry.name) / child_relative
            if stat.S_ISDIR(child_info.st_mode):
                problem = walk(child, child_relative)
                if problem is not None:
                    return problem
            elif stat.S_ISREG(child_info.st_mode):
                files.append((child, destination_relative))
            else:
                kind = "symlink" if stat.S_ISLNK(child_info.st_mode) else "special file"
                return f"unsupported non-regular entry: {destination_relative} ({kind})"
        return None

    problem = walk(entry, Path())
    return _Entry(entry.name, destination / entry.name, tuple(files), problem)


def _blocking_ancestor(target: Path, destination: Path) -> Path | None:
    """First existing component between destination and target that is not a dir."""
    try:
        relative_parent = target.parent.relative_to(destination)
    except ValueError:
        return destination
    current = destination
    for part in relative_parent.parts:
        current = current / part
        if not os.path.lexists(current):
            continue
        try:
            info = current.lstat()
        except OSError:
            return current
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
            return current
    return None


def _same_content(source: Path, target: Path) -> bool:
    try:
        if source.stat().st_size != target.stat().st_size:
            return False
        return file_digest(source) == file_digest(target)
    except OSError:
        return False


def _samefile(source: Path, target: Path) -> bool:
    try:
        return os.path.samefile(source, target)
    except OSError:
        return False


def _planned_action(
    mode: Mode, source: Path, target: Path
) -> tuple[Action, str | None]:
    try:
        size = source.stat().st_size
    except OSError as error:
        return (
            Action(
                op=ActionKind(mode.value),
                source=str(source),
                destination=str(target),
                bytes=0,
            ),
            f"cannot read {source}: {error.strerror or error}",
        )
    note: str | None = None
    if mode is Mode.MOVE and not same_filesystem(source, target):
        note = "cross-volume move: copied then removed source"
    return (
        Action(
            op=ActionKind(mode.value),
            source=str(source),
            destination=str(target),
            bytes=size,
            note=note,
        ),
        None,
    )


def _rollback(placed: list[tuple[Action, Path, Path]]) -> None:
    for action, source, target in reversed(placed):
        try:
            if action.op is ActionKind.MOVE:
                shutil.move(str(target), str(source))
            else:
                target.unlink(missing_ok=True)
        except OSError:
            continue


def _apply_actions(
    actions: list[Action],
) -> tuple[bool, str | None, list[Action]]:
    placed: list[tuple[Action, Path, Path]] = []
    ordered_actions: list[Action] = []
    for action in actions:
        if action.op is ActionKind.DELETE:
            continue
        source = Path(action.source)
        target = Path(action.destination)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            if action.op is ActionKind.HARDLINK:
                os.link(source, target)
            elif action.op is ActionKind.COPY:
                shutil.copy2(source, target)
            else:
                shutil.move(str(source), str(target))
        except OSError as error:
            _rollback(placed)
            return False, f"cannot place {source}: {error.strerror or error}", []
        placed.append((action, source, target))
        ordered_actions.append(
            Action(
                op=action.op,
                source=action.source,
                destination=action.destination,
                bytes=target.stat().st_size,
                note=action.note,
            )
        )
    for action in actions:
        if action.op is not ActionKind.DELETE:
            continue
        try:
            Path(action.source).unlink()
        except OSError as error:
            return (
                False,
                f"cannot remove redundant source {action.source}: "
                f"{error.strerror or error}",
                ordered_actions,
            )
        ordered_actions.append(action)
    return True, None, ordered_actions


def _process_entry(
    entry: _Entry,
    destination_root: Path,
    mode: Mode,
    dry_run: bool,
) -> PlaceItem:
    if entry.error is not None:
        return PlaceItem(
            entry.name,
            Disposition.ERROR,
            destination=str(entry.destination),
            reason=entry.error,
        )
    if not entry.files:
        return PlaceItem(
            entry.name,
            Disposition.REJECTED_OUT_OF_SCOPE,
            destination=str(entry.destination),
            reason="no regular files",
        )

    actions: list[Action] = []
    preflight_error: str | None = None
    for source, relative in entry.files:
        target = destination_root / relative
        blocking = _blocking_ancestor(target, destination_root)
        if blocking is not None:
            preflight_error = f"destination path is not a directory: {blocking}"
            break
        if os.path.lexists(target):
            try:
                info = target.lstat()
            except OSError as error:
                preflight_error = f"cannot inspect {target}: {error.strerror or error}"
                break
            if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
                preflight_error = f"destination path is not a regular file: {target}"
                break
            if _samefile(source, target):
                continue
            if not _same_content(source, target):
                preflight_error = f"same name, different content: {target}"
                break
            if mode is Mode.MOVE:
                try:
                    size = source.stat().st_size
                except OSError as error:
                    preflight_error = f"cannot read {source}: {error.strerror or error}"
                    break
                actions.append(
                    Action(
                        op=ActionKind.DELETE,
                        source=str(source),
                        destination=str(target),
                        bytes=size,
                    )
                )
            continue
        if mode is Mode.HARDLINK and not same_filesystem(source, target):
            preflight_error = (
                f"hardlink unavailable across filesystems: {source} -> {target}"
            )
            break
        action, problem = _planned_action(mode, source, target)
        if problem is not None:
            preflight_error = problem
            break
        actions.append(action)

    if preflight_error is not None:
        return PlaceItem(
            entry.name,
            Disposition.ERROR,
            destination=str(entry.destination),
            reason=preflight_error,
        )

    has_placement = any(action.op is not ActionKind.DELETE for action in actions)
    if not actions:
        return PlaceItem(
            entry.name,
            Disposition.ALREADY_HANDLED,
            destination=str(entry.destination),
            reason="identical content already in destination",
        )
    if dry_run:
        disposition = (
            Disposition.INGESTED if has_placement else Disposition.ALREADY_HANDLED
        )
        reason = (
            None
            if has_placement
            else "identical content already in destination; redundant source removed"
        )
        return PlaceItem(
            entry.name,
            disposition,
            destination=str(entry.destination),
            reason=reason,
            actions=actions,
        )

    ok, problem, applied = _apply_actions(actions)
    if not ok:
        return PlaceItem(
            entry.name,
            Disposition.ERROR,
            destination=str(entry.destination),
            reason=problem,
            actions=applied,
        )
    if not has_placement:
        return PlaceItem(
            entry.name,
            Disposition.ALREADY_HANDLED,
            destination=str(entry.destination),
            reason="identical content already in destination; redundant source removed",
            actions=applied,
        )
    return PlaceItem(
        entry.name,
        Disposition.INGESTED,
        destination=str(entry.destination),
        actions=applied,
    )


def run_place(
    source: Path,
    destination: Path,
    *,
    mode: Mode = Mode.HARDLINK,
    dry_run: bool = False,
    on_fail: OnFail = OnFail.CONTINUE,
) -> PlaceSummary:
    """Mirror ``source`` into ``destination``; paths must be validated."""
    summary = PlaceSummary(
        dry_run=dry_run,
        declared=PlaceDeclared(
            source=str(source),
            destination=str(destination),
            mode=mode,
            on_fail=on_fail,
        ),
    )
    try:
        entries = sorted(source.iterdir(), key=lambda child: child.name)
    except OSError as error:
        raise MisuseError(
            f"cannot read source {source}: {error.strerror or error}"
        ) from error
    for child in entries:
        entry = _scan_entry(child, destination)
        item = _process_entry(entry, destination, mode, dry_run)
        summary.items.append(item)
        if item.disposition is Disposition.ERROR and on_fail is OnFail.STOP:
            break
    return summary


def _emit(summary: PlaceSummary, style: JsonStyle) -> None:
    indent = 2 if style is JsonStyle.PRETTY else None
    sys.stdout.write(json.dumps(summary.to_json(), indent=indent, ensure_ascii=False))
    sys.stdout.write("\n")


def main(argv: Sequence[str] | None = None) -> int:
    args: Namespace = build_parser().parse_args(argv)
    try:
        source, destination = resolve_paths(args.source, args.destination)
        summary = run_place(
            source,
            destination,
            mode=Mode(args.mode),
            dry_run=bool(args.dry_run),
            on_fail=OnFail(args.on_fail),
        )
    except MisuseError as error:
        fail(str(error))
        return EXIT_MISUSE
    _emit(summary, JsonStyle(args.json))
    return EXIT_OK


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())

"""``trovium-link``: configured category routing over ``trovium-place``.

Reads disk source and library roots from flags, environment, or config, maps
explicit ``[place] routes`` (or ``--route`` flags) to source and destination
directories, validates every route before writing, and runs the strict
metadata-blind placement step for each route. No profiles, metadata parsing,
renaming, or extension filtering happen here.

Contract: ``specs/010-file-placement/spec.md``.
"""

from __future__ import annotations

import json
import os
import sys
from argparse import ArgumentParser, Namespace
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from trovium import place
from trovium.config import (
    ConfigError,
    load_config,
    parse_route_arguments,
)
from trovium.record import (
    Disposition,
    JsonStyle,
    Mode,
    OnFail,
    fail,
)

EXIT_OK = 0
EXIT_MISUSE = 2
PLACE_MODES = place.PLACE_MODES
SOURCE_ENV = "TROVIUM_SOURCE"
LIBRARY_ROOT_ENV = "TROVIUM_LIBRARY_ROOT"


class MisuseError(Exception):
    """A refused invocation; carries the message naming the cause."""


@dataclass(frozen=True)
class ResolvedRoute:
    source: str
    destination: str
    source_path: Path
    destination_path: Path


@dataclass(frozen=True)
class LinkOptions:
    source_root: Path
    library_root: Path
    routes: tuple[ResolvedRoute, ...]
    mode: Mode
    on_fail: OnFail
    json_style: JsonStyle


@dataclass(frozen=True)
class LinkDeclared:
    source_root: str
    library_root: str
    mode: Mode
    on_fail: OnFail
    routes: tuple[tuple[str, str], ...]

    def to_json(self) -> dict[str, Any]:
        return {
            "source": self.source_root,
            "library_root": self.library_root,
            "mode": self.mode.value,
            "on_fail": self.on_fail.value,
            "routes": [
                {"source": source, "destination": destination}
                for source, destination in self.routes
            ],
        }


@dataclass
class LinkRouteRecord:
    route: ResolvedRoute
    summary: place.PlaceSummary

    def to_json(self) -> dict[str, Any]:
        return {
            "source": self.route.source,
            "destination": self.route.destination,
            "source_path": str(self.route.source_path),
            "destination_path": str(self.route.destination_path),
            "items": [item.to_json() for item in self.summary.items],
            "counts": self.summary.counts(),
        }


@dataclass
class LinkSummary:
    dry_run: bool
    declared: LinkDeclared
    routes: list[LinkRouteRecord] = field(default_factory=list)

    def counts(self) -> dict[str, int]:
        counts = {disposition.value: 0 for disposition in Disposition}
        counts["total"] = 0
        for route in self.routes:
            for key, value in route.summary.counts().items():
                counts[key] += value
        return counts

    def to_json(self) -> dict[str, Any]:
        return {
            "source": "link",
            "dry_run": self.dry_run,
            "declared": self.declared.to_json(),
            "routes": [route.to_json() for route in self.routes],
            "counts": self.counts(),
        }


def build_parser() -> ArgumentParser:
    parser = ArgumentParser(
        prog="trovium-link",
        description=("Mirror configured source categories into library categories."),
    )
    parser.add_argument(
        "--config",
        default=None,
        help="configuration file (default: XDG trovium/config.ini)",
    )
    parser.add_argument(
        "--source",
        default=None,
        help="source root directory (overrides config/env)",
    )
    parser.add_argument(
        "--library-root",
        default=None,
        help="library root directory (overrides config/env)",
    )
    parser.add_argument(
        "--route",
        action="append",
        default=None,
        metavar="SOURCE=DEST",
        help="repeatable relative route; replaces configured routes",
    )
    parser.add_argument("--mode", choices=PLACE_MODES, default=None)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--on-fail",
        choices=[item.value for item in OnFail],
        default=None,
    )
    parser.add_argument(
        "--json",
        choices=[item.value for item in JsonStyle],
        default=None,
    )
    return parser


def _first[T](*values: T | None) -> T | None:
    for value in values:
        if value is not None:
            return value
    return None


def _overlaps(left: Path, right: Path) -> bool:
    return left == right or left.is_relative_to(right) or right.is_relative_to(left)


def _resolve_route(
    source_root: Path,
    library_root: Path,
    source: str,
    destination: str,
) -> ResolvedRoute:
    source_path = (source_root / source).resolve()
    if not source_path.is_relative_to(source_root):
        raise MisuseError(f"route source escapes source root: {source}")
    source_path = place.validate_directory(
        source_path, name=f"route source {source!r}", writable=False
    )
    destination_path = (library_root / destination).resolve()
    if not destination_path.is_relative_to(library_root):
        raise MisuseError(f"route destination escapes library root: {destination}")
    destination_path = place.validate_directory(
        destination_path,
        name=f"route destination {destination!r}",
        writable=True,
    )
    try:
        place.validate_disjoint(source_path, destination_path)
    except place.MisuseError as error:
        raise MisuseError(str(error)) from error
    return ResolvedRoute(
        source=source,
        destination=destination,
        source_path=source_path,
        destination_path=destination_path,
    )


def resolve_options(args: Namespace) -> LinkOptions:
    try:
        loaded = load_config(args.config, required=args.config is not None)
    except ConfigError as error:
        raise MisuseError(str(error)) from error

    config = loaded.config if loaded is not None else None
    if loaded is not None:
        for warning in loaded.warnings:
            sys.stderr.write(f"warning: {warning}\n")

    source_value = _first(
        args.source,
        os.environ.get(SOURCE_ENV),
        str(config.source.path) if config and config.source.path else None,
    )
    if source_value is None:
        raise MisuseError(
            "no source root declared: pass --source, set "
            f"{SOURCE_ENV}, or configure a disk [source] path"
        )
    library_value = _first(
        args.library_root,
        os.environ.get(LIBRARY_ROOT_ENV),
        str(config.library_root) if config and config.library_root else None,
    )
    if library_value is None:
        raise MisuseError(
            "no library root declared: pass --library-root, set "
            f"{LIBRARY_ROOT_ENV}, or configure [library] root"
        )

    try:
        source_root = place.validate_directory(
            source_value, name="--source", writable=False
        )
        library_root = place.validate_directory(
            library_value, name="--library-root", writable=True
        )
        place.validate_disjoint(source_root, library_root)
    except place.MisuseError as error:
        raise MisuseError(str(error)) from error

    try:
        if args.route is not None:
            route_pairs = parse_route_arguments(args.route)
        elif config is not None:
            route_pairs = config.place.routes
        else:
            route_pairs = ()
    except ConfigError as error:
        raise MisuseError(str(error)) from error
    if not route_pairs:
        raise MisuseError(
            "no place routes configured: add [place] routes to the config "
            "or pass --route SOURCE=DEST"
        )

    try:
        routes = tuple(
            _resolve_route(source_root, library_root, source, destination)
            for source, destination in route_pairs
        )
    except place.MisuseError as error:
        raise MisuseError(str(error)) from error
    route_paths: list[tuple[str, Path]] = []
    for route in routes:
        route_paths.append((f"source {route.source!r}", route.source_path))
        route_paths.append(
            (f"destination {route.destination!r}", route.destination_path)
        )
    for index, (left_name, left) in enumerate(route_paths):
        for right_name, right in route_paths[index + 1 :]:
            if _overlaps(left, right):
                raise MisuseError(f"routes overlap: {left_name} and {right_name}")

    mode_value = _first(
        args.mode,
        config.place.mode.value if config is not None else None,
        Mode.HARDLINK.value,
    )
    try:
        mode = Mode(str(mode_value))
    except ValueError as error:
        raise MisuseError(str(error)) from error
    if mode is Mode.AUTO:
        raise MisuseError("place mode must be one of: hardlink, copy, move")

    on_fail_value = _first(
        args.on_fail,
        OnFail.CONTINUE.value,
    )
    json_value = _first(
        args.json,
        config.ingest.json.value if config is not None else None,
        JsonStyle.PRETTY.value,
    )
    return LinkOptions(
        source_root=source_root,
        library_root=library_root,
        routes=routes,
        mode=mode,
        on_fail=OnFail(str(on_fail_value)),
        json_style=JsonStyle(str(json_value)),
    )


def run_link(options: LinkOptions, *, dry_run: bool) -> LinkSummary:
    summary = LinkSummary(
        dry_run=dry_run,
        declared=LinkDeclared(
            source_root=str(options.source_root),
            library_root=str(options.library_root),
            mode=options.mode,
            on_fail=options.on_fail,
            routes=tuple((route.source, route.destination) for route in options.routes),
        ),
    )
    for route in options.routes:
        route_summary = place.run_place(
            route.source_path,
            route.destination_path,
            mode=options.mode,
            dry_run=dry_run,
            on_fail=options.on_fail,
        )
        summary.routes.append(LinkRouteRecord(route=route, summary=route_summary))
        if options.on_fail is OnFail.STOP and any(
            item.disposition is Disposition.ERROR for item in route_summary.items
        ):
            break
    return summary


def _emit(summary: LinkSummary, style: JsonStyle) -> None:
    indent = 2 if style is JsonStyle.PRETTY else None
    sys.stdout.write(json.dumps(summary.to_json(), indent=indent, ensure_ascii=False))
    sys.stdout.write("\n")


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        options = resolve_options(args)
    except MisuseError as error:
        fail(str(error))
        return EXIT_MISUSE
    summary = run_link(options, dry_run=bool(args.dry_run))
    _emit(summary, options.json_style)
    return EXIT_OK


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())

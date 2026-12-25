# Feature Specification: Metadata-Blind File Placement

**Feature Branch**: `018-file-placement`

**Created**: 2026-12-25

**Status**: Complete

**Input**: User description: "I want to link all of the torrents into their
respective media directories with a command, without touching filenames."

## User Scenarios & Testing _(mandatory)_

### User Story 1 - Mirror one source tree without interpretation (Priority: P1)

A user wants files under a source directory visible under a library directory
with their relative paths and filenames unchanged. They run the placement step
against one source tree and one destination tree. Every regular file is
placed; no metadata is read, no file is renamed, and no layout is derived.

**Why this priority**: Placement is the base operation the rest of the library
workflow depends on.

**Acceptance Scenarios**:

1. **Given** a source tree with nested directories and sidecars, **When**
   placement runs in hardlink mode, **Then** every regular file appears at the
   same relative path under the destination, linked to its source.
2. **Given** the same source and destination again, **When** placement runs,
   **Then** each item is `already_handled` and nothing changes.
3. **Given** a destination path already holding different content, **When**
   placement runs, **Then** the item is `error`, the existing destination is
   untouched, and no file from that item is placed.
4. **Given** a dry run, **When** placement runs, **Then** the emitted plan
   matches the real run and nothing is written.

### User Story 2 - Link configured source categories into library categories (Priority: P1)

A user maps source category directories to library directories and runs one
configured command. Each route is processed by the placement step with the
same preserve-everything semantics, and one combined record reports the
outcome.

**Why this priority**: This is the daily command for making completed downloads
visible in the library.

**Acceptance Scenarios**:

1. **Given** configured routes, **When** the configured command runs, **Then**
   each route mirrors its source tree into its mapped destination tree.
2. **Given** routes from config plus route flags, **When** both are supplied,
   **Then** the command-line routes replace the configured routes.
3. **Given** any invalid route source or destination, **When** the command
   runs, **Then** it refuses before writing anything.
4. **Given** a dry run, **When** the command runs, **Then** no route writes.

### Edge Cases

- Hidden files and unusual extensions are regular files and are mirrored.
- Symlinks and special files are reported as item errors rather than followed
  or silently omitted.
- A directory with no regular files is reported as rejected, not placed.
- A hardlink failure (including a cross-filesystem destination) is an item
  error; placement never silently copies instead.
- Destination-only files are never deleted; placement is additive.
- Source and destination paths must not overlap.

## Requirements _(mandatory)_

### Functional Requirements

- **FR-001**: `trovium-place` MUST mirror one source directory into one
  destination directory while preserving every relative path and filename.
- **FR-002**: Placement MUST include every regular file without extension or
  metadata filtering and MUST NOT rename anything.
- **FR-003**: `--mode` MUST accept only explicit `hardlink`, `copy`, or `move`
  values; the default is `hardlink`. Hardlink failures MUST be reported, never
  silently downgraded to copy.
- **FR-004**: Placement MUST be idempotent and additive: matching existing
  files are skipped, conflicting files are per-item errors with no overwrite,
  and destination files absent from the source are left alone.
- **FR-005**: `--dry-run` MUST plan without writing and match the real run's
  actions. Per-item failures follow `--on-fail {stop,continue}` (default
  `continue`). Exit codes are `0` for a completed run and `2` for misuse.
- **FR-006**: `trovium-link` MUST compose placement for configured routes from
  the optional `[place]` config section (`mode`, `routes = source=destination,
...`) with explicit route flags replacing configured routes. Source and
  library roots resolve from flags, environment, or config using existing
  conventions.
- **FR-007**: `trovium-link` MUST validate every route and path before writing,
  reject unsafe or overlapping paths, and emit one combined JSON record with
  each route's placement record and aggregate counts.
- **FR-008**: The new commands MUST be registered as console scripts and
  included in deployment command health checks without changing existing
  pipeline contracts.

## Success Criteria _(mandatory)_

- **SC-001**: A source tree mirrors exactly with hardlinks and reruns as a
  no-op.
- **SC-002**: Collisions, hardlink failures, and unsupported entries are
  reported without partial placement or overwrites.
- **SC-003**: One configured command links multiple categories into their
  mapped library directories.
- **SC-004**: Existing tests and full `scripts/check.sh` pass.

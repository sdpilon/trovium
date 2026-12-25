# Feature Specification: Books Multi-Author Naming and Path Safety

**Feature Branch**: `016-books-multi-author`

**Created**: 2026-12-24

**Status**: Complete

**Input**: User description: "If there are multiple authors use last names only.
If more than 5 authors, only use the first 5, comma-separated, plus 'et al.'
with its period. Preserve author order. If it is still too long, truncate the
Author part. Keep a best-effort style rule for multi-author works and prevent
destination path errors from aborting the run."

## User Scenarios & Testing _(mandatory)_

### User Story 1 - Multi-author books stay navigable (Priority: P1)

An ebook with several `<dc:creator>` entries resolves to a concise author
folder and canonical filename that follow the books house style: one creator
keeps the full name; multiple creators use surnames only in metadata order,
comma-separated; more than five creators list the first five surnames followed
by `, et al.`.

**Why this priority**: A 40-creator anthology currently produces a 717-byte
author folder name, which exceeds the filesystem component limit and aborts the
whole run.

**Independent Test**: Ingest an EPUB with 40 creators in dry-run and real modes
and inspect the destination and rename target.

**Acceptance Scenarios**:

1. **Given** an author folder for one creator, **When** ingest places the
   book, **Then** the folder keeps the full author name.
2. **Given** creators in metadata order, **When** the author label is built,
   **Then** multiple creators use surnames only, comma-separated, in metadata
   order; more than five creators add `, et al.`.
3. **Given** duplicate exact creator entries, **When** the label is built,
   **Then** they count once.
4. **Given** a multi-author book, **When** redirect/rename runs, **Then** the
   same author label is used in the folder and canonical filename, keeping the
   period in `et al.`.

### User Story 2 - Path components always fit the filesystem (Priority: P1)

Every user-derived destination component and canonical filename fits within
255 UTF-8 bytes without splitting a character. When a filename would be too
long, the author segment is truncated first while preserving `, et al.` when it
was present.

**Why this priority**: Long titles, long surnames, and multibyte text must not
produce `ENAMETOOLONG` crashes or unplaceable files.

**Independent Test**: Build destinations and rename targets from very long
ASCII and multibyte authors/titles and verify each component is ≤255 bytes.

**Acceptance Scenarios**:

1. **Given** a long author label and a normal title, **When** a rename target
   is planned, **Then** the author segment is truncated so the full filename is
   ≤255 bytes.
2. **Given** a very long title, **When** a destination folder is built, **Then**
   the folder component is truncated at a UTF-8 character boundary.
3. **Given** an author label ending in `, et al.`, **When** it is truncated,
   **Then** the suffix and its period remain.

### User Story 3 - Per-item path errors do not crash a run (Priority: P2)

If a destination path still cannot be inspected on the host, the item is
reported as a named `error` record and the run continues (or stops according to
`--on-fail`) instead of raising a traceback.

**Independent Test**: Compare against an unstatable destination path and verify
a `COLLISION`/named error result instead of `OSError`.

**Acceptance Scenarios**:

1. **Given** a destination whose parent component is too long to stat,
   **When** ingest compares existing files in dry-run or real mode, **Then**
   the item reports an `error` record rather than aborting the process.

## Requirements _(mandatory)_

### Functional Requirements

- **FR-001**: EPUB/OPF metadata MUST retain the raw creator list in the record
  details (`authors`) while keeping the existing joined `author` field.
- **FR-002**: For one creator, the author label MUST remain the full cleaned
  name. For multiple creators it MUST use surnames only, comma-separated, in
  metadata order.
- **FR-003**: Surname extraction is best-effort: supports `Last, First`, drops
  generational suffixes, preserves surname particles, handles initials, and
  leaves mononyms unchanged.
- **FR-004**: Exact duplicate creator entries MUST be removed before counting;
  more than five creators MUST use the first five surnames followed by `, et
al.` with the terminal period.
- **FR-005**: The same formatted author label MUST be used in the destination
  `<Author>/` folder and the canonical rename filename, with the `et al.`
  period preserved in both.
- **FR-006**: Every destination component and canonical filename MUST be at most
  255 UTF-8 bytes, truncated without splitting characters. Filenames MUST
  truncate the author segment first to fit after the title/series/year/suffix,
  preserving `, et al.` when present; a title fallback cap prevents any
  remaining overlong component.
- **FR-007**: A filesystem `OSError` while inspecting a destination for
  comparison or filesystem anchoring MUST produce a named per-item error outcome
  rather than a traceback; dry-run and real runs must agree.
- **FR-008**: Existing single-author books, series naming, video naming, rename
  idempotency, and the one-runtime-dependency budget MUST remain unchanged.

### Key Entities

- **Author label**: The display string derived from raw creator names and shared
  by the destination folder and rename filename.
- **Creation rule**: The bounded house style for turning multiple creators into
  surnames plus `et al.`.

## Success Criteria _(mandatory)_

- **SC-001**: The 40-creator anthology lands under
  `Books/Bradbury, Long, Rud, Train, Smith, et al./` in dry-run and real ingest
  without a traceback.
- **SC-002**: Multi-author labels preserve metadata order, use surnames only,
  comma-separated, and add `, et al.` after five distinct creators.
- **SC-003**: Long ASCII and multibyte author/title inputs produce components
  and filenames of at most 255 UTF-8 bytes, preserving `et al.`.
- **SC-004**: Unstatable destination paths yield a named per-item error record.
- **SC-005**: Existing unit, contract, integration, and gate checks stay green.

## Assumptions

- Metadata creator order is authoritative (byline order), not alphabetical.
- One exact duplicate creator is collapsed case-insensitively after whitespace
  normalization; raw details keep the original list.
- The filesystem component limit is 255 UTF-8 bytes, matching Linux ext4/tmpfs.

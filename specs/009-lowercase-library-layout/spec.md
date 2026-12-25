# Feature Specification: Lowercase Library Layout Roots

**Feature Branch**: `017-lowercase-library-targets`

**Created**: 2026-12-25

**Status**: Complete

**Input**: User description: "I want the library targets to be lowercase."

## User Scenarios & Testing _(mandatory)_

### User Story 1 - Match existing lowercase media directories (Priority: P1)

A user points trovium at a media library whose top-level media folders are
lowercase (`books`, `movies`, `tv`). Built-in profiles place new items under
those lowercase roots instead of creating or using capitalized siblings.

**Why this priority**: Mixed-case roots split the library across `Books` and
`books` (or `Movies`/`movies`, `TV`/`tv`) and make existing media tooling miss
items placed by trovium.

**Independent Test**: Run unit and integration tests for books and video
destinations and inspect the resulting top-level library directories.

**Acceptance Scenarios**:

1. **Given** a book classification, **When** the destination is resolved,
   **Then** it is under `books/<Author>/<Title> (Year)/`.
2. **Given** movie and TV classifications, **When** destinations are resolved,
   **Then** they are under `movies/<Title> (Year)/` and
   `tv/<Series>/Season NN/`.
3. **Given** the fallback unresolved layout, **Then** the root is
   `unresolved/`.
4. **Given** an ingest and rename pipeline, **Then** every record destination
   and placed path uses the lowercase top-level roots.

### Edge Cases

- Existing uppercase directories on disk are not renamed or moved; only newly
  resolved destinations use lowercase roots.
- Author, title, series, season, and filename casing are unchanged.
- Historical feature specs describe their original layout; their executable
  acceptance assertions are updated to the current lowercase layout.

## Requirements _(mandatory)_

### Functional Requirements

- **FR-001**: The books profile MUST use `books/` as its top-level library
  directory.
- **FR-002**: The video profile MUST use `movies/` and `tv/` as its top-level
  library directories, and `unresolved/` for its fallback layout.
- **FR-003**: Nested layout segments and canonical filename rules MUST remain
  unchanged.
- **FR-004**: Existing uppercase library directories MUST NOT be migrated or
  modified by this change.
- **FR-005**: Executable acceptance assertions and current user documentation
  MUST reflect the lowercase roots.

## Success Criteria _(mandatory)_

- **SC-001**: Books ingest and rename tests place books under `books/`.
- **SC-002**: Video ingest and rename tests place movies under `movies/` and TV
  under `tv/`.
- **SC-003**: Full `scripts/check.sh` and spec-conformance gates pass.

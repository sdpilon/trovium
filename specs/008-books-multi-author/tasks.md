# Tasks: Books Multi-Author Naming and Path Safety

**Feature**: `016-books-multi-author` | **Spec**: [spec.md](spec.md)

## Phase 1: Metadata and style rules

- [x] T001 Preserve raw EPUB/OPF creator lists in `EpubMetadata` and books
      record details (`authors`) while keeping `author` compatibility.
- [x] T002 Add shared books author-label formatting (single full name,
      metadata-ordered surnames, comma separator, first five + `, et al.`,
      dedupe, best-effort surname extraction) and use it in both destination
      and rename naming.
- [x] T003 Add UTF-8-safe 255-byte component truncation in the profile base
      helper; truncate author segments first in book filenames and preserve
      `et al.`.
- [x] T004 Add unit coverage for author formatting, surname extraction,
      duplicate handling, destinations, and rename names.

## Phase 2: Path-error containment

- [x] T005 Convert destination comparison `OSError` into a named existing-item
      error (`COLLISION` detail) instead of a traceback.
- [x] T006 Make placement filesystem-anchor probes and rename destination
      inspection tolerate `OSError` per item.
- [x] T007 Add tests proving unstatable destination paths produce per-item
      error records without aborting a run.

## Phase 3: Integration and verification

- [x] T008 Extend EPUB/OPF test fixtures for multiple creators and add an
      integration test for a 40-creator anthology dry-run and place.
- [x] T009 Add boundary tests for long ASCII/multibyte components and filenames.
- [x] T010 Run targeted tests and the full `scripts/check.sh` gate, then mark
      this spec Complete and commit on the feature branch.

# Tasks: Metadata-Blind File Placement

**Feature**: `018-file-placement` | **Spec**: [spec.md](spec.md)

## Phase 1: Placement primitive

- [x] T001 Add the strict `trovium-place` mirror engine and CLI with explicit
      modes, dry-run parity, collision handling, rollback, and JSON record.
- [x] T002 Add unit and integration tests for mirroring, idempotency,
      collisions, cross-filesystem hardlink refusal, dry-run parity, and
      unsupported entries.
- [x] T003 Register `trovium-place` as a console script.

## Phase 2: Configured routing

- [x] T004 Extend the optional config schema with `[place]` mode/routes and
      validate route syntax.
- [x] T005 Add `trovium-link` composing placement across validated routes with
      combined reporting and tests.
- [x] T006 Register `trovium-link` and update deployment command expectations.

## Phase 3: Documentation and verification

- [x] T007 Update README, config schema docs, and deployment expectations.
- [x] T008 Run targeted tests and the full `scripts/check.sh` gate.

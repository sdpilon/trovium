---
description: Identify underspecified areas in the current feature spec by asking up to 5 highly targeted clarification questions with OpenCode's native question picker and encoding answers back into the spec.
scripts:
  sh: .specify/scripts/bash/check-prerequisites.sh --json --paths-only
  ps: .specify/scripts/powershell/check-prerequisites.ps1 -Json -PathsOnly
  py: .specify/scripts/python/check_prerequisites.py --json --paths-only
---


<!-- Source: opencode-ask-questions -->
## User Input

```text
$ARGUMENTS
```

You **MUST** consider the user input before proceeding (if not empty).

## Pre-Execution Checks

**Check for extension hooks (before clarification)**:
- Check if `.specify/extensions.yml` exists in the project root.
- If it exists, read it and look for entries under the `hooks.before_clarify` key
- If the YAML cannot be parsed or is invalid, do not skip silently: tell the user that `.specify/extensions.yml` could not be read (include the parser error) and that no hooks were checked, including any mandatory (`optional: false`) hooks registered there, then continue normally
- Filter out hooks where `enabled` is explicitly `false`. Treat hooks without an `enabled` field as enabled by default.
- For each remaining hook, do **not** attempt to interpret or evaluate hook `condition` expressions:
  - If the hook has no `condition` field, or it is null/empty, treat the hook as executable
  - If the hook defines a non-empty `condition`, skip the hook and leave condition evaluation to the HookExecutor implementation
- For each executable hook, output the following based on its `optional` flag:
  - **Optional hook** (`optional: true`):
    ```
    ## Extension Hooks

    **Optional Pre-Hook**: {extension}
    Command: `/{command}`
    Description: {description}

    Prompt: {prompt}
    To execute: `/{command}`
    ```
  - **Mandatory hook** (`optional: false`):
    ```
    ## Extension Hooks

    **Automatic Pre-Hook**: {extension}
    Executing: `/{command}`
    EXECUTE_COMMAND: {command}

    Wait for the result of the hook command before proceeding to the Outline.
    ```
    After emitting the block above you MUST actually invoke the hook and wait for it to finish before continuing. Run it the same way you would run the command yourself in this agent/session (the invocation may differ from the literal `{command}` id shown above, e.g. a skills-mode agent runs it as `/skill:speckit-...` or `$speckit-...`). Emitting the block alone does not run the hook.
- If no hooks are registered or `.specify/extensions.yml` does not exist, skip silently

## Outline

Goal: Detect and reduce ambiguity or missing decision points in the active feature specification and record the clarifications directly in the spec file.

Note: This clarification workflow is expected to run (and be completed) BEFORE invoking `/speckit.plan`. If the user explicitly states they are skipping clarification (e.g., exploratory spike), you may proceed, but must warn that downstream rework risk increases.

Execution steps:

1. Run `.specify/scripts/bash/check-prerequisites.sh --json --paths-only` from repo root **once** (combined `--json --paths-only` mode / `-Json -PathsOnly`). Parse minimal JSON payload fields:
   - `FEATURE_DIR`
   - `FEATURE_SPEC`
   - (Optionally capture `IMPL_PLAN`, `TASKS` for future chained flows.)
   - If JSON parsing fails, abort and instruct user to re-run `/speckit.specify` or verify feature branch environment.
   - For single quotes in args like "I'm Groot", use escape syntax: e.g 'I'\''m Groot' (or double-quote if possible: "I'm Groot").

2. **IF EXISTS**: Load `.specify/memory/constitution.md` for project principles and governance constraints.

3. Load the current spec file. Perform a structured ambiguity & coverage scan using this taxonomy. For each category, mark status: Clear / Partial / Missing. Produce an internal coverage map used for prioritization (do not output raw map unless no questions will be asked).

   Functional Scope & Behavior:
   - Core user goals & success criteria
   - Explicit out-of-scope declarations
   - User roles / personas differentiation

   Domain & Data Model:
   - Entities, attributes, relationships
   - Identity & uniqueness rules
   - Lifecycle/state transitions
   - Data volume / scale assumptions

   Interaction & UX Flow:
   - Critical user journeys / sequences
   - Error/empty/loading states
   - Accessibility or localization notes

   Non-Functional Quality Attributes:
   - Performance (latency, throughput targets)
   - Scalability (horizontal/vertical, limits)
   - Reliability & availability (uptime, recovery expectations)
   - Observability (logging, metrics, tracing signals)
   - Security & privacy (authN/Z, data protection, threat assumptions)
   - Compliance / regulatory constraints (if any)

   Integration & External Dependencies:
   - External services/APIs and failure modes
   - Data import/export formats
   - Protocol/versioning assumptions

   Edge Cases & Failure Handling:
   - Negative scenarios
   - Rate limiting / throttling
   - Conflict resolution (e.g., concurrent edits)

   Constraints & Tradeoffs:
   - Technical constraints (language, storage, hosting)
   - Explicit tradeoffs or rejected alternatives

   Terminology & Consistency:
   - Canonical glossary terms
   - Avoided synonyms / deprecated terms

   Completion Signals:
   - Acceptance criteria testability
   - Measurable Definition of Done style indicators

   Misc / Placeholders:
   - TODO markers / unresolved decisions
   - Ambiguous adjectives ("robust", "intuitive") lacking quantification

   For each category with Partial or Missing status, add a candidate question opportunity unless:
   - Clarification would not materially change implementation or validation strategy
   - The item is specifically about implementation method, tech-stack comparison, or task breakdown (note internally)

4. Generate (internally) a prioritized queue of candidate clarification questions (maximum 5). Do NOT output them all at once. Apply these constraints:
    - Maximum of 5 total questions across the whole session.
    - Each question must be answerable with EITHER:
       - A short multiple‑choice selection (2–5 distinct, mutually exclusive options), OR
       - A one-word / short‑phrase answer (explicitly constrain: "Answer in <=5 words").
    - Only include questions whose answers materially impact architecture, data modeling, task decomposition, test design, UX behavior, operational readiness, or compliance validation.
    - Ensure category coverage balance: attempt to cover the highest impact unresolved categories first; avoid asking two low-impact questions when a single high-impact area (e.g., security posture) is unresolved.
    - Exclude questions already answered, trivial stylistic preferences, or plan-level execution details (unless blocking correctness).
    - Favor clarifications that reduce downstream rework risk or prevent misaligned acceptance tests.
    - If more than 5 categories remain unresolved, select the top 5 by (Impact * Uncertainty) heuristic.

5. Sequential questioning loop (interactive):
    - Present EXACTLY ONE question at a time.
    - Never batch clarification questions: each `question` tool call must contain exactly one question object.

    **Question writing quality**

    - Lead with a full interrogative that ends with `?`. The question text before the `?` must make sense on its own.
    - NEVER use a topic label, section heading, or requirement id as the question itself.
    - After the `?`, the only permitted suffix is an optional parenthesized requirement/finding/question id. Exact format: `<interrogative>?` or `<interrogative>? (FR-023)`. Never put the id before the `?`.
    - On the next line, add `Why it matters: <one plain-language sentence>` describing the stake for acceptance, shipping, or implementation.
    - Use everyday wording; introduce jargon only if defined in the same sentence. Self-check: a reader who does not know Spec Kit should be able to answer from the Question line alone. Terse is fine; cryptic labels are not.

    **Picker format (OpenCode `question` tool)**

    - Present the question with OpenCode's native `question` tool. Never send a bare prose question when the picker can be used.
    - Each question object has this shape:

    ```json
    {
      "questions": [{
        "question": "How should duplicate records be handled?\n\nWhy it matters: The choice determines whether ingestion can safely retry and whether conflicts surface to users.",
        "header": "Duplicate handling",
        "options": [
          {"label": "Reject duplicates (Recommended)", "description": "Rejecting duplicates keeps the data model deterministic and surfaces ingestion bugs early. Choose this when the feed can retry batches safely and duplicates should fail loudly."},
          {"label": "Merge duplicates silently", "description": "Keeps ingestion running but hides conflicts."},
          {"label": "Prompt on conflict", "description": "Lets an operator decide case by case."}
        ],
        "multiple": false
      }]
    }
    ```

    - Determine the most suitable option based on best practices for the project type, common patterns in similar implementations, risk reduction (security, performance, maintainability), and alignment with explicit project goals or constraints. Put the most suitable option first, with its label ending in ` (Recommended)`. Put the recommendation reasoning in that option's `description` (a sentence or two longer than the other descriptions), not in the question text.
    - Keep `header` to a short topic label (2–4 words, maximum 30 characters). Never put the full question in `header`; the full question goes in `question`.
    - Use 2–5 options, mutually exclusive, each with a `description` that states its tradeoff or why it matters.
    - Never prefix picker option labels with letters or numbers (`A.`, `B.`, `1.`, etc.); OpenCode numbers options itself.
    - Do NOT add a `Short`, `Custom`, or `Other` option: OpenCode automatically provides a free-form answer.
    - Set `"multiple": false` for single-choice questions.
    - Short-answer questions (`Format: Short answer (≤5 words).` in the question text) may use a single recommended option; free-form input is automatic.
    - Batch independent questions into one `question` call only when the calling workflow explicitly asks for batching; otherwise make each call contain exactly one question object.

    **Fallback when the picker is unavailable**

    - If the `question` tool is unavailable, permission-denied, or the client cannot render interactive forms, state the recommendation first with `Recommended: <recommended option> — <reasoning>.` Then emit a compact Markdown table and continue:

    | Option | Candidate | Why It Matters |
    |--------|-----------|----------------|
    | A | <Option A candidate> | <Why it matters> |
    | B | <Option B candidate> | <Why it matters> |
    | C | <Option C candidate> | <Why it matters> (add D/E as needed up to 5) |

    - Include a final `Short` row only when a free-form alternative is appropriate; letters are for the fallback table only and never appear in the picker.
    - After the table, add: `You can reply with the option letter (e.g., "A"), accept the recommendation by saying "yes" or "recommended", or provide your own short answer.`

    **Handling answers**

    - If the returned answer is the recommended label (it ends with `(Recommended)`), or the user typed `yes`, `recommended`, or `suggested`, use the previously stated recommendation/suggestion as the answer.
    - If the user typed a free-form answer, use it as the answer. Otherwise validate that the answer maps to one option or satisfies any stated format constraint.
    - If the answer is ambiguous, ask one quick disambiguation for the same question (do not advance).
    - If the user dismisses or cancels the picker, treat that question as skipped; do not immediately re-ask it as a Markdown table.

    - For short‑answer style (no meaningful discrete options):
       - Determine your suggested answer based on best practices and context.
       - Call the `question` tool with a single question object:

       ```json
       {
         "questions": [{
           "question": "How long should failed ingestion payloads be retained?\n\nWhy it matters: Retention affects storage cost and incident investigation.\n\nFormat: Short answer (≤5 words).",
           "header": "Retention period",
           "options": [
             {"label": "30 days (Recommended)", "description": "30 days balances storage cost against the ability to debug recent ingestion problems. Accept this unless you need a longer audit window."}
           ],
           "multiple": false
         }]
       }
       ```

       - Free-form input is automatic; do not add a "Custom" option.
       - If the `question` tool is unavailable or permission-denied, fall back to plain text: `Suggested: <your proposed answer> — <brief reasoning>` followed by `Format: Short answer (<=5 words). You can accept the suggestion by saying "yes" or "suggested", or provide your own answer.`
    - After a satisfactory answer, record it in working memory (do not yet write to disk) and move to the next queued question.
    - Stop asking further questions when:
       - All critical ambiguities resolved early (remaining queued items become unnecessary), OR
       - User signals completion ("done", "good", "no more"), OR
       - You reach 5 asked questions.
    - Never reveal future queued questions in advance.
    - If no valid questions exist at start, immediately report no critical ambiguities.
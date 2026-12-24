---
description: Walk through the current /speckit.analyze findings interactively, one finding per question with recommended options.
---


<!-- Extension: analysis-review -->
<!-- Config: .specify/extensions/analysis-review/ -->
# Walk Through `/speckit.analyze` Findings

## User Input

```text
$ARGUMENTS
```

If the input names specific finding IDs or filters, walk only those matching findings/items while preserving the report order and severity ordering below. Otherwise walk all walkable items from the report.

## Operating Constraints

- **Strictly read-only during the walk**: do not edit `spec.md`, `plan.md`, `tasks.md`, `data-model.md`, contracts, checklists, or any other file, and do not run mutating commands.
- Do not rerun `/speckit.analyze` or alter its report format. Use the most recent `/speckit.analyze` response in this conversation; if none is present, stop and tell the user to run `/speckit.analyze` first.
- The input is the **entire** `/speckit.analyze` response **except** the `## Next Actions` section and any closing remediation offer/footer. That includes:
  - the `## Specification Analysis Report` findings table (primary source),
  - `Coverage Summary Table`, `Constrained-Field Coverage`, `Constitution Alignment Issues`, `Unmapped Tasks`, and `Metrics` as context and as possible non-table issues.
- Do not treat `Next Actions` or remediation suggestions as findings to ask about; they are derived proposals, not separate issues.

## Build the walk list

1. Extract every walkable finding from the full report:
   - Take each row from the `Specification Analysis Report` findings table, preserving its finding ID, category, severity, artifact locations, summary, and recommendation.
   - From the other report sections, include only concrete unresolved issues not already represented in the findings table (for example a reported constitution conflict, an unmapped task, or an uncovered constrained field). Give such an item a stable label derived from its section (for example `Constitution-1`, `Unmapped-1`, `Field:<Entity.field>`) and preserve its section/location. Do not invent findings from context, counts, or sections that explicitly report no issues.
2. Deduplicate by finding ID when present, otherwise by identical location and issue; keep the fullest wording.
3. Order items **Critical → High → Medium → Low**. Within the same severity, preserve the report's order (stable by ID). Items without an assigned severity follow the Low items in report order with a note that severity was unspecified.
4. If no walkable issues exist, report that cleanly and stop without asking questions.

## Question protocol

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

## Walk: one finding per turn

For each finding in order:

1. Give a focused summary: finding ID, severity, exact file/line or artifact locations, the conflict/ambiguity/coverage gap, and why it matters.
2. If the finding has no meaningful alternatives (only one defensible remediation exists), state the assumption/recommendation and skip a contrived question instead of inventing options.
3. Otherwise make **exactly one** OpenCode `question` tool call containing **exactly one question object** for that finding. Never batch findings, and never include multiple question objects in one call. Follow the question protocol above; include the finding ID as the optional parenthesized suffix, use 2–5 mutually exclusive remediation/tradeoff options with the recommended option first and labelled ` (Recommended)`, and put its reasoning in its `description`.
4. Wait for the user's answer before moving to the next finding. Record the decision in memory (finding ID → chosen option/answer, assumption, or skipped/deferred).
5. If the user dismisses or cancels the picker, record the finding as skipped/deferred; do not immediately re-ask it as a Markdown table. Continue to the next finding.

## After the walk

- Confirm no files were modified during the read-only walk.
- Output a compact decision recap (for example a Markdown table with finding ID, severity, and recorded decision/skip). If there were no findings, say so briefly.
- Offer to apply the recorded remediation decisions to the relevant artifacts in a follow-up; do not edit any files unless the user explicitly approves and asks you to apply them.
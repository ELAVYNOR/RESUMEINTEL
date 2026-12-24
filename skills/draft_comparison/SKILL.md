---
name: draft_comparison
description: Compare verified draft versions under one rubric.
version: "1.0.0"
input_schema: decision_input.v1
output_schema: decision_output.v1
---
# Draft Comparison

## Purpose
Compare verified draft versions under one rubric.

## When to use
More than one verified version exists.

## Inputs
Verified draft versions, their review results and unresolved findings.

## Procedure
1. Compare factual validity, relevance and readability.
2. List improvements and regressions.

## Decision rules
A newer or longer draft is not better by itself.

## Factual constraints
Python calculates the scores and enforces factual gates.

## Examples
Good: Preferring the earlier draft because the edit lost a key tool.
Bad: Choosing the draft with more keywords.

## Output contract
preferred_draft_id, improvements, regressions.

## Self-check
The preferred ID is one of the supplied drafts.

## Failure behavior
Prefer the higher score.

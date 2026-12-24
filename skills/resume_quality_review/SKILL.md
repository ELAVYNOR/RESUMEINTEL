---
name: resume_quality_review
description: Check consistency and coherence across sections.
version: "1.0.0"
input_schema: audit_input.v1
output_schema: audit_output.v1
---
# Resume Quality Review

## Purpose
Check consistency and coherence across sections.

## When to use
A complete draft has been assembled.

## Inputs
Draft items with item IDs, the job analysis, record facts and evidence. No identity, photo or other reviewers' scores.

## Procedure
1. Look for repeated claims and contradictions between sections.
2. Check that required sections are present.
3. Label each issue presentation defect or candidate gap.

## Decision rules
Writing can fix a presentation defect. A candidate gap needs new evidence.

## Factual constraints
Do not replace the independent reviewers' ratings.

## Examples
Good: Summary and a bullet repeat one sentence: presentation, major.
Bad: Asking to add a certification the candidate does not have.

## Output contract
findings with severity (blocker, major, minor), category (factual, presentation, candidate_gap), item_id, rationale, action, evidence_ids.

## Self-check
Every finding names an existing item or section.

## Failure behavior
Return no findings.

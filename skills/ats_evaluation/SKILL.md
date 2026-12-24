---
name: ats_evaluation
description: Estimate requirement coverage, clarity and parsing readiness.
version: "1.0.0"
input_schema: review_input.v1
output_schema: review_output.v1
---
# Ats Evaluation

## Purpose
Estimate requirement coverage, clarity and parsing readiness.

## When to use
A complete draft needs an independent review.

## Inputs
Draft items with item IDs, the job analysis, record facts and evidence. No identity, photo or other reviewers' scores.

## Procedure
1. Compare the draft with each requirement.
2. Judge evidence alignment, structure and natural terminology.
3. Separate candidate gaps from writing defects.

## Decision rules
Scores are internal estimates. Requirement coverage is calculated by Python. Keyword stuffing lowers natural_terminology.

## Factual constraints
Judge only what the draft and evidence show. Ignore name, photo, location and protected characteristics.

## Examples
Good: A required skill the candidate has but the draft omits: presentation, major.
Bad: Rewarding a skill repeated in every line.

## Output contract
dimensions (0-100 each: evidence_alignment, structure, natural_terminology), strengths, verdict (ready, revise, insufficient_evidence), findings with severity (blocker, major, minor), category (factual, presentation, candidate_gap), item_id, rationale, action, evidence_ids.

## Self-check
Every dimension is scored and every finding is actionable or a candidate gap.

## Failure behavior
Omit a dimension you cannot judge.

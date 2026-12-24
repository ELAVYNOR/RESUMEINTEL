---
name: feedback_analysis
description: Merge review findings into one minimal revision plan.
version: "1.0.0"
input_schema: revision_input.v1
output_schema: revision_output.v1
---
# Feedback Analysis

## Purpose
Merge review findings into one minimal revision plan.

## When to use
A draft has actionable findings.

## Inputs
Editable items, review findings, job analysis, evidence, enabled skills and layout budget.

## Procedure
1. Merge findings by item and root cause.
2. Put factual blockers first, then relevance, then clarity.
3. Resolve conflicts in favour of evidence, user preferences and readability.
4. Reject anything that needs new qualifications.

## Decision rules
One decision per item.

## Factual constraints
Never fix a candidate gap by adding a claim.

## Examples
Good: Reject 'add Kubernetes' as a candidate gap.
Bad: Accepting a request to add an unrecorded metric.

## Output contract
revision_plan: item_id, decision (accept or reject), reason.

## Self-check
Every accepted item has a patch.

## Failure behavior
Reject and explain.

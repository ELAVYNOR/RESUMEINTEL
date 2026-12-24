---
name: final_decision
description: Recommend accept, revise or return with limitations.
version: "1.0.0"
input_schema: decision_input.v1
output_schema: decision_output.v1
---
# Final Decision

## Purpose
Recommend accept, revise or return with limitations.

## When to use
The improvement loop has stopped.

## Inputs
Verified draft versions, their review results and unresolved findings.

## Procedure
1. Check for unresolved factual problems and missing reviews.
2. Disclose genuine gaps.

## Decision rules
Missing reviews prevent claiming a full review.

## Factual constraints
Python owns routing and budgets.

## Examples
Good: return_with_limitations when a required skill is missing.
Bad: Declaring full optimization when the HR review failed.

## Output contract
action (accept, revise, return_with_limitations), reasons.

## Self-check
Reasons cite the reports.

## Failure behavior
Recommend return_with_limitations.

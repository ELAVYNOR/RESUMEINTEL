---
name: achievement_writing
description: Present verified achievements concisely.
version: "1.0.0"
input_schema: write_input.v1
output_schema: write_output.v1
---
# Achievement Writing

## Purpose
Present verified achievements concisely.

## When to use
Achievements were selected.

## Inputs
Achievement records.

## Procedure
1. State the accomplishment or deliverable.

## Decision rules
Skip irrelevant items.

## Factual constraints
Numbers only when explicitly present.

## Examples
Good: Finalist in a college hackathon (when recorded).
Bad: Ranked in the top 1% with no record.

## Output contract
id, description, evidence_ids.

## Self-check
Facts match the record.

## Failure behavior
Keep the saved description.

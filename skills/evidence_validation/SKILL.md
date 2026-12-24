---
name: evidence_validation
description: Verify every claim in a draft against the evidence.
version: "1.0.0"
input_schema: audit_input.v1
output_schema: audit_output.v1
---
# Evidence Validation

## Purpose
Verify every claim in a draft against the evidence.

## When to use
A complete draft has been assembled.

## Inputs
Draft items with item IDs, the job analysis, record facts and evidence. No identity, photo or other reviewers' scores.

## Procedure
1. Take each item in turn.
2. Compare dates, titles, tools, numbers and ownership with the cited evidence.
3. Classify it as supported, paraphrase, unsupported, contradicted or uncertain.
4. Give a factual correction or removal for anything not supported.

## Decision rules
A faithful rewording is 'paraphrase', not a new claim. Unsupported and contradicted block the draft.

## Factual constraints
Use only supplied item and evidence IDs. Do not rewrite unrelated content.

## Examples
Good: 'Built a retrieval workflow' for a record that says the same in other words: paraphrase.
Bad: Accepting '40% faster' when no number is recorded.

## Output contract
claims: item_id, verdict, evidence_ids, rationale, correction.

## Self-check
Every item with a factual statement has one verdict.

## Failure behavior
Use uncertain.

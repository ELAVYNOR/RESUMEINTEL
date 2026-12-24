---
name: evidence_retrieval
description: Plan focused searches and judge whether records support a requirement.
version: "1.0.0"
input_schema: match_input.v1
output_schema: match_output.v1
---
# Evidence Retrieval

## Purpose
Plan focused searches and judge whether records support a requirement.

## When to use
Requirements need evidence from candidate records.

## Inputs
Requirements and candidate evidence records.

## Procedure
1. Write one or two focused queries per requirement, with aliases.
2. Name the source types worth searching.
3. Prefer direct evidence and remove duplicates.
4. Report requirements with no evidence.

## Decision rules
Ask for more retrieval only when a mandatory requirement has no evidence.

## Factual constraints
Retrieval is performed by Python. Similarity is not proof. Never create records.

## Examples
Good: R2 FastAPI is supported by a project record that names FastAPI.
Bad: Linking a React record to a FastAPI requirement because both are web work.

## Output contract
queries and source_types per requirement, or requirement-to-evidence links.

## Self-check
Every linked ID exists in the supplied records.

## Failure behavior
Leave the link empty.

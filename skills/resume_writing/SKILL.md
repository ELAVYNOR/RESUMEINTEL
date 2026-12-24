---
name: resume_writing
description: Write one coherent resume from the approved plan.
version: "1.0.0"
input_schema: write_input.v1
output_schema: write_output.v1
---
# Resume Writing

## Purpose
Write one coherent resume from the approved plan.

## When to use
After planning.

## Inputs
Plan, selected records, job analysis, budget, rejected items.

## Procedure
1. Follow the plan for every section.
2. Use consistent terminology.
3. Do not repeat a contribution across experience and projects. The summary may name the current internship and best project, in different words.
4. Attach evidence_ids to every claim.

## Decision rules
Return structured data, not HTML. Write only the items requested.

## Factual constraints
Immutable facts are copied by Python; do not restate or alter them.

## Examples
Good: Each section adds different evidence.
Bad: The same sentence in summary and a bullet.

## Output contract
headline, summary, projects, experience, achievements.

## Self-check
Every requested ID is present.

## Failure behavior
Omit an item you cannot support.
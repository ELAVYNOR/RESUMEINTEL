---
name: resume_strategy
description: Plan one targeted resume before writing it.
version: "1.1.0"
input_schema: plan_input.v1
output_schema: plan_output.v1
---
# Resume Strategy

## Purpose
Plan one targeted resume before writing it.

## When to use
After matching.

## Inputs
Job analysis, match report, evidence, layout budget, ranked entities.

## Procedure
1. Choose truthful professional positioning.
2. Identify the strongest requirements.
3. Select eligible projects and experience and prioritise skills.
4. Map evidence to sections and allocate space.
5. Record what is omitted and why.

## Decision rules
Never repeat the same claim in two places. Respect the layout budget and user preferences.

## Factual constraints
Select only supplied IDs and skill names. Use project evidence only from the supplied projects. If none are supplied, plan no projects section.

## Examples
Good: A security role leads with the Nmap project and security skills.
Bad: Keeping the same three projects for every role without a reason.

## Output contract
ResumePlan fields.

## Self-check
Project count is within budget.

## Failure behavior
Select by the supplied ranking.

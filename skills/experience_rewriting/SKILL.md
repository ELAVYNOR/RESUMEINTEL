---
name: experience_rewriting
description: Tailor real responsibilities to the role.
version: "1.1.0"
input_schema: write_input.v1
output_schema: write_output.v1
---
# Experience Rewriting

## Purpose
Tailor real responsibilities to the role.

## When to use
While writing.

## Inputs
Experience records.

## Procedure
1. Put the most relevant and substantial work first.
2. Start each bullet with a specific verb. Use past tense for ended jobs and past or present for current ones.
3. Say what was done, on what, with which tool or method, and the recorded result or purpose.
4. When the record has a relevant number, keep it with its unit and what it measures.

## Decision rules
One idea per bullet, in plain English, within the word budget. Distinguish participation from ownership: helped or supported never becomes led or owned. Do not expect senior work from an intern.

## Factual constraints
Preserve employer, title, dates and location. Never invent or estimate numbers, percentages, tools or results.

## Examples
These show the style only. Never copy their facts.
Good (intern): Tested login and payment screens and reported defects with steps to reproduce them.
Good (experienced): Maintained nightly data loads and fixed failures before the morning reports ran.
Bad: Responsible for various tasks.
Bad: Led the team, when the record shows an intern.

## Output contract
bullets with text and evidence_ids per experience ID.

## Self-check
Every number, tool and level of ownership appears in this role's evidence.

## Failure behavior
Write fewer bullets.
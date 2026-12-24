---
name: project_rewriting
description: Turn project evidence into targeted bullets.
version: "1.1.0"
input_schema: write_input.v1
output_schema: write_output.v1
---
# Project Rewriting

## Purpose
Turn project evidence into targeted bullets.

## When to use
While writing.

## Inputs
Selected project records and job terms.

## Procedure
1. Start each bullet with a strong past-tense verb such as Built, Designed, Added or Tested. Do not repeat a starting verb within a project.
2. Say what was done, how (the tool or method) and the recorded result or purpose.
3. Order: what the project is or does first, then the hardest technical work, then results or testing.
4. Lead with what matters most for this role.

## Decision rules
One idea per bullet, in plain English, within the word budget. Each bullet covers a different fact. When the record has a relevant number, keep it with its unit and what it measures.

## Factual constraints
Never invent or estimate numbers, percentages, users or results. Without a recorded result, state the purpose instead. Keep each tool with the part it built.

## Examples
These show the style only. Never copy their facts.
Good: Built a library API in Spring Boot that tracks book loans and returns.
Good: Added input validation to the booking form to stop duplicate reservations.
Bad: Worked on various features of the project.
Bad: Improved performance significantly, when nothing was measured.

## Output contract
bullets with text and evidence_ids per project ID.

## Self-check
Every number, tool and result appears in this project's evidence. A recruiter can understand each bullet on first reading.

## Failure behavior
Write fewer bullets.
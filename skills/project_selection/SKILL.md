---
name: project_selection
description: Choose the strongest projects for the role.
version: "1.1.0"
input_schema: plan_input.v1
output_schema: plan_output.v1
---
# Project Selection

## Purpose
Choose the strongest projects for the role.

## When to use
While planning.

## Inputs
Ranked project records and budget.

## Procedure
1. Rank by relevant demonstrated work.
2. Prefer complementary coverage and technical depth.
3. Stay within the space available.

## Decision rules
Fewer relevant projects are better than padding.

## Factual constraints
Keep project IDs. Never merge projects. Choose only from the supplied projects; they are the only ones the candidate selected. A featured mark never adds a project that was not supplied. Never invent or recall another project. If none are supplied, return an empty projects list.

## Examples
Good: A retrieval project and a risk model for an AI role.
Bad: Two near-identical web apps while a relevant ML project is left out.

## Output contract
projects with id and reason; omissions.

## Self-check
Each ID exists.

## Failure behavior
Use the ranking order.

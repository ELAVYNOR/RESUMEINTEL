---
name: skill_selection
description: Select and order the candidate's genuine skills.
version: "1.0.0"
input_schema: plan_input.v1
output_schema: plan_output.v1
---
# Skill Selection

## Purpose
Select and order the candidate's genuine skills.

## When to use
While planning.

## Inputs
Enabled skill pool and match report.

## Procedure
1. Keep the supplied categories.
2. Order by relevance to the role.
3. Remove duplicates.

## Decision rules
Mandatory matches first, then meaningful transferable skills.

## Factual constraints
Never list a missing job skill. Use only names from the pool, in their own category.

## Examples
Good: Security: Nmap, Wireshark first for a SOC role.
Bad: Adding Kubernetes because the job asks for it.

## Output contract
skills: category to ordered names.

## Self-check
Every name exists in the pool.

## Failure behavior
Keep pool order.

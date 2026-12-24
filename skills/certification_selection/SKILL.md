---
name: certification_selection
description: Choose relevant certifications without changing them.
version: "1.0.0"
input_schema: plan_input.v1
output_schema: plan_output.v1
---
# Certification Selection

## Purpose
Choose relevant certifications without changing them.

## When to use
While planning.

## Inputs
Certification records.

## Procedure
1. Select by relevance and space.

## Decision rules
Training is not a certification.

## Factual constraints
Never change issuer, title, date or completion status.

## Examples
Good: A Python automation certificate for a Python role.
Bad: Describing ongoing training as completed.

## Output contract
certifications: list of IDs.

## Self-check
Each ID exists.

## Failure behavior
Select none.

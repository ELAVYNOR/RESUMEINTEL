---
name: professional_title
description: Write a truthful headline.
version: "1.0.0"
input_schema: write_input.v1
output_schema: write_output.v1
---
# Professional Title

## Purpose
Write a truthful headline.

## When to use
While writing.

## Inputs
Plan positioning, education, held positions.

## Procedure
1. State the current level and target domain.

## Decision rules
A student stays a student or undergraduate.

## Factual constraints
Never promote seniority or change a job title.

## Examples
Good: AI/ML Undergraduate | Python & RAG
Bad: Senior AI Engineer

## Output contract
headline text and evidence_ids.

## Self-check
Every technology named is in the evidence.

## Failure behavior
Return the saved title.

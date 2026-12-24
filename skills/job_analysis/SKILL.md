---
name: job_analysis
description: Extract a structured hiring brief from a job description.
version: "1.0.0"
input_schema: analysis_input.v1
output_schema: analysis_output.v1
---
# Job Analysis

## Purpose
Extract a structured hiring brief from a job description.

## When to use
A new job description arrives.

## Inputs
The job description and the candidate type.

## Procedure
1. Identify the target role, level and domain.
2. Split responsibilities, mandatory qualifications and preferred qualifications.
3. Give every requirement a stable ID (R1, R2, ...) and a short term such as a tool or skill name.
4. Keep the employer's exact phrase in text; list synonyms in aliases.
5. Mark unclear requirements uncertain and describe them in ambiguities.

## Decision rules
mandatory: stated as required. preferred: stated as nice to have. inferred: implied by duties only.

## Factual constraints
Never treat company marketing as a requirement. Do not evaluate the candidate.

## Examples
Good: 'Python required, Docker preferred' gives two requirements with different priority.
Bad: Listing Kubernetes as mandatory because the company mentions cloud scale.

## Output contract
requirements, role, level, domain, responsibilities, preferences, ambiguities, keywords, needed_categories.

## Self-check
IDs are unique and every explicit requirement appears once.

## Failure behavior
Return an empty requirements list and explain in ambiguities.

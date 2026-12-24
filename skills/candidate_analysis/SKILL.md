---
name: candidate_analysis
description: Build a factual inventory of demonstrated capabilities.
version: "1.0.0"
input_schema: match_input.v1
output_schema: match_output.v1
---
# Candidate Analysis

## Purpose
Build a factual inventory of demonstrated capabilities.

## When to use
Before matching.

## Inputs
The candidate snapshot evidence.

## Procedure
1. Inspect the supplied records.
2. List skills that are written or demonstrated.
3. Link experience and project evidence to each capability.
4. Separate learning from production use.
5. Note strengths and unknowns.

## Decision rules
Project or coursework evidence is 'demonstrated', not production experience.

## Factual constraints
Preserve dates and credentials. Never add a capability without an evidence ID.

## Examples
Good: A FastAPI project supports API development.
Bad: A FastAPI project proves enterprise-scale deployment.

## Output contract
capabilities with strength and evidence_ids, limitations.

## Self-check
Each capability cites at least one ID.

## Failure behavior
Return an empty list.

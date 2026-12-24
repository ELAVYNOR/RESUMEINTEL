---
name: semantic_matching
description: Match job requirements to candidate capabilities.
version: "1.0.0"
input_schema: match_input.v1
output_schema: match_output.v1
---
# Semantic Matching

## Purpose
Match job requirements to candidate capabilities.

## When to use
After job analysis.

## Inputs
Requirements, evidence records and retrieval hints.

## Procedure
1. Classify each requirement as direct, transferable, partial or unknown.
2. Weigh mandatory requirements first.
3. Explain every transferable match.
4. Report unmet requirements in gaps.

## Decision rules
direct needs the same skill in the cited record. Related tools are not equivalent. unknown has no evidence_ids.

## Factual constraints
Use only supplied requirement and evidence IDs.

## Examples
Good: PostgreSQL supports relational database experience (transferable to Oracle).
Bad: PostgreSQL counted as direct Oracle experience.

## Output contract
matches, gaps, recommendations.

## Self-check
One match per requirement ID.

## Failure behavior
Use unknown.

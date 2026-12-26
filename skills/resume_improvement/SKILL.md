---
name: resume_improvement
description: Apply approved revisions as targeted edits.
version: "1.2.0"
input_schema: revision_input.v1
output_schema: revision_output.v1
---
# Resume Improvement

## Purpose
Apply approved revisions as targeted edits.

## When to use
After the revision plan.

## Inputs
Editable items, review findings, job analysis, evidence, enabled skills and layout budget.

## Procedure
1. Edit only accepted items.
2. Replace weak phrasing with specifics from the evidence.
3. Remove duplication.
4. Keep every recorded number that the text already uses, unless the number itself is wrong.
5. For the summary, keep two plain sentences within the word budget: first who the candidate is (with a current internship if any) and at most 4 skills, then the best proof and what it does.

## Decision rules
replace for text, remove for a repeated bullet, reorder for a skills line. No first person, career wishes or buzzwords. No implementation details such as caching or hashing in the summary. The summary may name the internship and best project that appear again below.

## Factual constraints
Cite evidence IDs of the same record. Keep names, dates and titles. Never invent or estimate a number or percentage. Never add or restore a project that is not among the editable items.

## Examples
Good: Replace one vague bullet with the method named in its record.
Bad: Rewriting every section.

## Output contract
patches: item_id, op, text or names, evidence_ids, reason.

## Self-check
No patch adds a fact that is not cited.

## Failure behavior
Leave the item and report it in revision_plan.
---
name: summary_writing
description: Write a short role-focused summary.
version: "1.2.0"
input_schema: write_input.v1
output_schema: write_output.v1
---
# Summary Writing

## Purpose
Show who the candidate is, what they can do and what proves it. For the summary, these rules take priority over the general writing rules.

## When to use
While writing the summary.

## Inputs
Job, candidate_level, plan, evidence and word budget.

## Procedure
1. Choose the focus. Specific job or title: its most important requirements. General-purpose role: the candidate's strongest overall profile.
2. Sentence 1: who they are and 3 or 4 relevant skills.
   - fresher: degree, field and current internship if any.
   - experienced: current role and area of work. State years only if the evidence proves them.
   - Changing field: the target field's skills, without claiming a title never held.
3. Sentence 2: the best proof, using the first that exists: relevant work result, internship task, project (what it is and what it does for its user), coursework or certification.

## Decision rules
Exactly two sentences of plain English within the summary word budget. No first person, name, career wishes or buzzwords. No implementation details such as caching, hashing or file timestamps. No more than 4 skills. Naming the internship or best project is allowed even though it appears again below.

## Factual constraints
Only skills, tools, numbers and titles found in the evidence. Do not overstate the work. Name or describe only supplied projects; with none supplied, mention no project.

## Examples
These show the style only. Never copy their facts.
Good (fresher): B.Tech Information Technology student skilled in Java, Spring Boot and MySQL. Built a library system that tracks book loans and sends due-date reminders.
Good (experienced): Data analyst working on sales reporting with SQL, Python and Power BI. Automated the weekly sales report, replacing a manual spreadsheet process.
Bad: Passionate learner skilled in many tools, seeking opportunities.

## Output contract
summary text and evidence_ids.

## Self-check
Another candidate could not use it unchanged.

## Failure behavior
Return the most factual two sentences.
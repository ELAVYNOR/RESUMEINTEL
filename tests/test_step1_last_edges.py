from backend.qito.resume_context import optimize_prompt
from backend.qito.semantic_context import shortlist


def test_repair_preserves_instruction_text():
    prompt = ('## TRUSTED INSTRUCTIONS\nTask: draft_revision (version 1)\n'
              'Put concise evidence-linked rationales in the fields that exist for them.\n'
              '\n## REJECTED ANSWER\nunchanged')
    assert optimize_prompt(prompt).prompt == prompt


def test_empty_neighbours_require_full_context():
    data = {'requirements': [{'id': 'r', 'term': 'Python'}],
            'evidence': [{'id': 'a', 'type': 'project', 'text': 'Python'},
                         {'id': 'b', 'type': 'project', 'text': 'Other'}],
            'retrieval_hints': {'r': ['a']}}
    assert shortlist(data, {}, lambda texts: set()) is None


def test_wrong_section_and_malformed_items():
    from backend.ai.resume_writer import merge_answers

    wanted = {'headline': False, 'summary': False, 'bullets': {'p': 1}, 'achievements': []}
    line = {'text': 'Built it', 'evidence_ids': ['e']}
    answer = {'experience': [{'id': 'p', 'bullets': [line]}],
              'projects': [None, {'id': 'p', 'bullets': [None, line]}]}
    assert merge_answers([(wanted, answer)], {'projects': ['p'], 'experience': []}) == {
        'projects': [{'id': 'p', 'bullets': [line]}]}

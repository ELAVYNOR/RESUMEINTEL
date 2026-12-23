from backend.ai import resume_optimizer as ro


def _state(**changes):
    state = {
        "selected": [{"title": "Demo"}],
        "accepted": {},
        "revision_count": 1,
    }
    return {**state, **changes}


def test_incomplete_draft_is_retried():
    assert ro._route_after_critic(_state()) == "generate_content"


def test_cycle_stops_at_the_limit():
    assert ro._route_after_critic(_state(revision_count=ro.MAX_DRAFTS)) == "finalize"


def test_complete_draft_moves_on():
    done = {"Demo": ["a", "b", "c"]}
    assert ro._route_after_critic(_state(accepted=done)) == "finalize"


def test_no_projects_moves_on():
    assert ro._route_after_critic(_state(selected=[])) == "finalize"

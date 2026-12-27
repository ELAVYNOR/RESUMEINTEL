# ======================================================================
# from test_helpers.py
# ======================================================================
import pytest

from backend.resume.engine import (
    normalize_skill,
    unique_skills,
)
from backend.resume.validator import validate_resume
from backend.utils.json_utils import load_json, save_json


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("  Postgres ", "postgresql"),
        ("REST APIs", "rest api"),
        ("sklearn", "scikit-learn"),
        ("OOPS", "object-oriented programming"),
        ("Python", "python"),
        (None, ""),
        (42, ""),
    ],
)
def test_normalize_skill(raw, expected):
    assert normalize_skill(raw) == expected


def test_unique_skills_removes_aliases_but_keeps_spelling():
    assert unique_skills(["Postgres", "PostgreSQL", "Python", "", None]) == [
        "Postgres",
        "Python",
    ]


def test_validator_accepts_first_last_without_full_name():
    header = {
        "first_name": "A",
        "last_name": "B",
        "professional_title": "Dev",
        "email": "a@b.com",
        "phone": "123",
    }
    result = validate_resume(FakeResume(header))
    assert result["valid"] is True
    assert result["missing"] == []


class FakeResume:
    def __init__(self, header, experience=None):
        self.header = header
        self.experience = experience or []


FULL_HEADER = {
    "full_name": "A",
    "professional_title": "Dev",
    "email": "a@b.com",
    "phone": "123",
}


def test_validator_accepts_complete_header():
    result = validate_resume(FakeResume(FULL_HEADER))
    assert result["valid"] is True
    assert result["missing"] == []


def test_validator_reports_missing_header_fields():
    header = {**FULL_HEADER, "phone": ""}
    result = validate_resume(FakeResume(header))
    assert result["valid"] is False
    assert result["missing"] == ["phone"]


def test_validator_detects_changed_experience():
    resume = FakeResume(FULL_HEADER, experience=[{"role": "X"}])
    result = validate_resume(resume, source_experience=[{"role": "Y"}])
    assert result["experience_unchanged"] is False
    assert result["valid"] is False


def test_json_roundtrip_keeps_unicode(tmp_path):
    path = tmp_path / "nested" / "data.json"
    save_json({"name": "मोहित"}, path)
    assert load_json(path) == {"name": "मोहित"}


def test_load_json_missing_file_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_json(tmp_path / "nope.json")


# ======================================================================
# from test_fixes.py
# ======================================================================
import json
from pathlib import Path

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from backend.ai import budget, diagnostics, resume_optimizer, resume_writer
from backend.api import achievements, contact
from backend.api import validate
from backend.main import pdf_keyword_score, provider_failure
from backend.qito.errors import ProviderError
from backend.security import accounts
from backend.storage import docstore


@pytest.fixture
def api_client(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("APP_MODE", "local")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    app = FastAPI()
    app.include_router(achievements.router)
    app.include_router(contact.router)
    return TestClient(app)


def test_legacy_record_ids_survive_reordering_and_delete_correct_record(api_client):
    docstore.write(Path("data/personal/achievements.json"), [
        {"title": "First", "description": "one"},
        {"title": "Second", "description": "two"},
    ])
    before = {item["title"]: item["id"] for item in api_client.get("/achievements/").json()}

    docstore.write(Path("data/personal/achievements.json"), [
        {"title": "Second", "description": "two"},
        {"title": "First", "description": "one"},
    ])
    after = {item["title"]: item["id"] for item in api_client.get("/achievements/").json()}
    assert after == before

    response = api_client.delete(f"/achievements/{before['First']}")
    assert response.status_code == 200
    assert [item["title"] for item in api_client.get("/achievements/").json()] == ["Second"]


@pytest.mark.parametrize("data", [
    {"email": "not-an-email", "phone": "1234567890"},
    {"email": "person@example.com", "phone": "1234"},
])
def test_contact_rejects_invalid_email_or_phone(api_client, data):
    response = api_client.put("/contact/", json=data)
    assert response.status_code == 422
    assert not Path("data/personal/contact.json").exists()


@pytest.mark.parametrize("url", [
    "https://github.com.evil.example/user",
    "http://github.com/user",
    "javascript:alert(1)",
])
def test_contact_rejects_noncanonical_github_links(api_client, url):
    response = api_client.put("/contact/", json={
        "email": "person@example.com",
        "phone": "+1 (415) 555-2671",
        "github": url,
    })
    assert response.status_code == 422
    assert not Path("data/personal/contact.json").exists()


def test_saved_records_reject_unsafe_links():
    with pytest.raises(HTTPException) as error:
        validate.record({"live_demo": "javascript:alert(1)"})
    assert error.value.status_code == 422


def test_budget_refuses_additional_dispatches(monkeypatch):
    monkeypatch.setenv("RESUME_CALL_LIMIT", "1")
    with diagnostics.run():
        budget.reserve("test")
        with pytest.raises(budget.BudgetExhausted, match="call_budget_exhausted"):
            budget.reserve("test")


def test_budget_exhaustion_is_not_silently_treated_as_writer_failure(monkeypatch):
    def exhausted(*args, **kwargs):
        raise budget.BudgetExhausted("call_budget_exhausted")

    monkeypatch.setattr(resume_writer, "write", exhausted)
    state = {"job": None, "snapshot": None, "plan": {}, "writing": {},
             "revision_count": 0}
    with pytest.raises(budget.BudgetExhausted):
        resume_optimizer._node_generate_content(state)


def test_verified_pdf_score_weights_mandatory_coverage():
    verification = {"variants": [{"coverage": {
        "mandatory": {"score": 80},
        "preferred": {"score": 40},
    }}]}
    assert pdf_keyword_score(verification) == 70
    assert pdf_keyword_score({"variants": []}) is None


def test_provider_failure_uses_safe_actionable_statuses():
    assert provider_failure(ProviderError("secret", "authentication")).status_code == 400
    assert provider_failure(ProviderError("secret", "rate_limit")).status_code == 429
    assert provider_failure(ProviderError("secret", "transient")).status_code == 504


def test_google_cleanup_only_removes_unverified_passwords(tmp_path, monkeypatch):
    monkeypatch.setattr(accounts, "_FILE", tmp_path / "accounts.json")
    monkeypatch.setattr(accounts, "is_production", lambda: False)
    accounts.create("unverified@example.com", "User", "temporary-password")
    accounts.clear_password("unverified@example.com")
    assert json.loads((tmp_path / "accounts.json").read_text()) == {}

    accounts.set_password("verified@example.com", "linked-password", "User")
    accounts.clear_password("verified@example.com")
    record = json.loads((tmp_path / "accounts.json").read_text())["verified@example.com"]
    assert record["verified"] is True
    assert accounts.check("verified@example.com", "linked-password")["email"] == "verified@example.com"

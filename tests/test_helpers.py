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

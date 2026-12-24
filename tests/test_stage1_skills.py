# tests/test_stage1_skills.py
"""Stage 1: registry, prompt composer and packaging."""
from pathlib import Path

import pytest

from backend.ai.prompt_composer import compose
from backend.ai.skill_registry import SKILL_SECTIONS, RegistryError, SkillRegistry, registry

ROOT = Path(__file__).resolve().parents[1]

STANDARD = "---\nname: a\ndescription: b\nversion: '1'\n---\nRule one.\n"
INDEX = """version: "1"
documents:
  - {id: a, path: a.md, kind: standard}
tasks:
  - {id: t, version: "1", output: text, requires: [a]}
"""


def make(tmp_path, index=INDEX, **files):
    (tmp_path / "registry.yaml").write_text(index, encoding="utf-8")
    for name, text in {"a": STANDARD, **files}.items():
        (tmp_path / f"{name}.md").write_text(text, encoding="utf-8")
    return SkillRegistry(tmp_path)


def test_shipped_registry_is_valid():
    registry.validate()


def test_missing_and_unknown_ids(tmp_path):
    with pytest.raises(RegistryError, match="Unknown task"):
        make(tmp_path).task("nope")
    with pytest.raises(RegistryError, match="Unknown skill"):
        make(tmp_path, INDEX.replace("[a]", "[zz]")).validate()
    with pytest.raises(RegistryError, match="not found"):
        make(tmp_path, INDEX.replace("a.md", "gone.md")).validate()


def test_duplicate_id(tmp_path):
    index = INDEX.replace("tasks:", "  - {id: a, path: a.md, kind: standard}\ntasks:")
    with pytest.raises(RegistryError, match="Duplicate"):
        make(tmp_path, index).validate()


def test_invalid_metadata(tmp_path):
    with pytest.raises(RegistryError, match="missing metadata"):
        make(tmp_path, a="---\nname: a\n---\nRule.\n").validate()
    with pytest.raises(RegistryError, match="front matter"):
        make(tmp_path, a="Rule only.\n").validate()


def test_skill_files_need_every_section(tmp_path):
    schema = tmp_path / "s.json"
    schema.write_text('{"type": "object"}', encoding="utf-8")
    index = INDEX.replace("kind: standard", "kind: skill") + "schemas:\n  - {id: s, path: s.json}\n"
    head = "---\nname: a\ndescription: b\nversion: '1'\ninput_schema: s\noutput_schema: s\n---\n"
    with pytest.raises(RegistryError, match="missing sections"):
        make(tmp_path, index, a=head + "## Purpose\nx\n").validate()
    full = head + "".join(f"## {name}\nx\n" for name in SKILL_SECTIONS)
    make(tmp_path, index, a=full).validate()


@pytest.mark.parametrize("bad", ["../outside.md", "/etc/hostname"])
def test_path_traversal(tmp_path, bad):
    root = tmp_path / "skills"
    root.mkdir()
    (tmp_path / "outside.md").write_text(STANDARD, encoding="utf-8")
    with pytest.raises(RegistryError):
        make(root, INDEX.replace("a.md", bad)).validate()


def test_dependency_cycle(tmp_path):
    index = INDEX.replace("kind: standard}", "kind: standard, requires: [b]}").replace(
        "tasks:", "  - {id: b, path: b.md, kind: standard, requires: [a]}\ntasks:")
    with pytest.raises(RegistryError, match="cycle"):
        make(tmp_path, index, b=STANDARD).validate()


def test_composition_is_deterministic_and_ordered():
    first = compose("skill_match", "DATA")
    assert first == compose("skill_match", "DATA")
    headings = ["## TRUSTED INSTRUCTIONS", "## SHARED STANDARDS", "## OUTPUT SCHEMA", "## TASK"]
    positions = [first.index(h) for h in headings]
    assert positions == sorted(positions)


def test_edited_skill_changes_prompt_and_fingerprint(tmp_path):
    source = make(tmp_path)
    before = source.fingerprint(), compose("t", "x", source)
    (tmp_path / "a.md").write_text(STANDARD.replace("one", "two"), encoding="utf-8")
    after = source.fingerprint(), compose("t", "x", source)
    assert before[0] != after[0] and before[1] != after[1]


def test_docker_and_package_include_skill_files():
    assert "COPY skills ./skills" in (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "recursive-include skills" in (ROOT / "MANIFEST.in").read_text(encoding="utf-8")
    requirements = (ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
    assert "pyyaml" in requirements and "jsonschema" in requirements

# backend/ai/skill_registry.py
"""Load, validate and cache the Markdown skills and JSON schemas in skills/.

Files are re-read on each use so an edited file takes effect at once. Parsing
and validation are cached by the file's content hash.
"""
import hashlib
import json
import re
import threading
from dataclasses import dataclass
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

SKILLS_ROOT = Path(__file__).resolve().parents[2] / "skills"

ID_PATTERN = re.compile(r"^[a-z0-9_]+(\.[a-z0-9_]+)*$")
STANDARD_FIELDS = ("name", "description", "version")
SKILL_FIELDS = STANDARD_FIELDS + ("input_schema", "output_schema")
SKILL_SECTIONS = (
    "Purpose", "When to use", "Inputs", "Procedure", "Decision rules",
    "Factual constraints", "Examples", "Output contract", "Self-check",
    "Failure behavior",
)
_CACHE_SIZE = 64


class RegistryError(ValueError):
    """The skill registry or one of its files is invalid."""


@dataclass(frozen=True)
class Task:
    id: str
    version: str
    output: str
    schema_id: str | None
    requires: tuple[str, ...]
    input_schema: str | None = None


@dataclass(frozen=True)
class Document:
    id: str
    kind: str
    version: str
    body: str
    digest: str


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class SkillRegistry:
    def __init__(self, root: Path | str = SKILLS_ROOT):
        self.root = Path(root).resolve()
        self._cache: dict[tuple, object] = {}
        self._lock = threading.Lock()

    # ---------------------------------------------------------------- files
    def resolve(self, relative: str) -> Path:
        """Return a file inside the skills folder. Anything outside is refused."""
        if not isinstance(relative, str) or not relative or Path(relative).is_absolute():
            raise RegistryError(f"Invalid skill path: {relative!r}")
        path = (self.root / relative).resolve()
        if not path.is_relative_to(self.root):
            raise RegistryError(f"Skill path leaves the skills folder: {relative}")
        if not path.is_file():
            raise RegistryError(f"Skill file not found: {relative}")
        return path

    def _read(self, relative: str) -> tuple[str, str]:
        text = self.resolve(relative).read_text(encoding="utf-8")
        return text, _sha(text)

    def _cached(self, key: tuple, build):
        with self._lock:
            if key in self._cache:
                return self._cache[key]
        value = build()
        with self._lock:
            if len(self._cache) >= _CACHE_SIZE:
                self._cache.pop(next(iter(self._cache)))
            self._cache[key] = value
        return value

    # ---------------------------------------------------------------- index
    def _index(self) -> dict:
        text, digest = self._read("registry.yaml")
        return self._cached(("index", digest), lambda: self._parse_index(text, digest))

    def _parse_index(self, text: str, digest: str) -> dict:
        try:
            raw = yaml.safe_load(text)
        except yaml.YAMLError as error:
            raise RegistryError(f"registry.yaml is not valid YAML: {error}") from error
        if not isinstance(raw, dict) or not str(raw.get("version") or "").strip():
            raise RegistryError("registry.yaml needs a version.")

        index = {"version": str(raw["version"]), "digest": digest}
        seen: set[str] = set()
        for section in ("documents", "schemas", "tasks"):
            entries = raw.get(section) or []
            if not isinstance(entries, list):
                raise RegistryError(f"'{section}' must be a list.")
            table = {}
            for entry in entries:
                entry_id = entry.get("id") if isinstance(entry, dict) else None
                if not isinstance(entry_id, str) or not ID_PATTERN.match(entry_id):
                    raise RegistryError(f"Invalid ID in '{section}': {entry_id!r}")
                unique = f"task:{entry_id}" if section == "tasks" else entry_id
                if unique in seen:
                    raise RegistryError(f"Duplicate ID: {entry_id}")
                seen.add(unique)
                table[entry_id] = entry
            index[section] = table
        return index

    # ------------------------------------------------------------ documents
    def document(self, doc_id: str) -> Document:
        entry = self._index()["documents"].get(doc_id)
        if entry is None:
            raise RegistryError(f"Unknown skill ID: {doc_id}")
        text, digest = self._read(entry.get("path"))
        kind = entry.get("kind", "skill")
        return self._cached(
            ("document", doc_id, kind, digest),
            lambda: self._parse_document(doc_id, kind, text, digest),
        )

    def _parse_document(self, doc_id, kind, text, digest) -> Document:
        if kind not in ("standard", "skill"):
            raise RegistryError(f"{doc_id}: kind must be 'standard' or 'skill'.")
        match = re.match(r"\A---\r?\n(.*?)\r?\n---\r?\n(.*)\Z", text, re.DOTALL)
        if not match:
            raise RegistryError(f"{doc_id}: missing YAML front matter.")
        try:
            meta = yaml.safe_load(match.group(1))
        except yaml.YAMLError as error:
            raise RegistryError(f"{doc_id}: invalid front matter: {error}") from error
        if not isinstance(meta, dict):
            raise RegistryError(f"{doc_id}: front matter must be a mapping.")

        required = SKILL_FIELDS if kind == "skill" else STANDARD_FIELDS
        missing = [name for name in required if not str(meta.get(name) or "").strip()]
        if missing:
            raise RegistryError(f"{doc_id}: missing metadata: {', '.join(missing)}")

        body = match.group(2).strip()
        if not body:
            raise RegistryError(f"{doc_id}: the file has no instructions.")
        if kind == "skill":
            headings = [h.strip().casefold() for h in re.findall(r"^#{1,3}\s+(.+)$", body, re.M)]
            absent = [s for s in SKILL_SECTIONS
                      if not any(s.casefold() in heading for heading in headings)]
            if absent:
                raise RegistryError(f"{doc_id}: missing sections: {', '.join(absent)}")
            for field in ("input_schema", "output_schema"):
                if meta[field] not in self._index()["schemas"]:
                    raise RegistryError(f"{doc_id}: unknown {field}: {meta[field]}")
        return Document(doc_id, kind, str(meta["version"]), body, digest)

    # -------------------------------------------------------------- schemas
    def schema(self, schema_id: str) -> dict:
        entry = self._index()["schemas"].get(schema_id)
        if entry is None:
            raise RegistryError(f"Unknown schema ID: {schema_id}")
        text, digest = self._read(entry.get("path"))

        def build():
            try:
                schema = json.loads(text)
                Draft202012Validator.check_schema(schema)
            except (json.JSONDecodeError, SchemaError) as error:
                raise RegistryError(f"{schema_id}: invalid schema: {error}") from error
            return schema

        return self._cached(("schema", schema_id, digest), build)

    # ---------------------------------------------------------------- tasks
    def task(self, task_id: str) -> Task:
        entry = self._index()["tasks"].get(task_id)
        if entry is None:
            raise RegistryError(f"Unknown task ID: {task_id}")
        output = entry.get("output")
        if output not in ("json", "text"):
            raise RegistryError(f"{task_id}: output must be 'json' or 'text'.")
        schema_id = entry.get("schema")
        if output == "json" and not schema_id:
            raise RegistryError(f"{task_id}: a JSON task needs a schema.")
        if not str(entry.get("version") or "").strip():
            raise RegistryError(f"{task_id}: missing version.")
        return Task(task_id, str(entry["version"]), output, schema_id,
                    tuple(entry.get("requires") or ()), entry.get("input_schema"))

    def documents_for(self, task_id: str) -> list[Document]:
        """The task's documents and their dependencies, dependencies first."""
        table = self._index()["documents"]
        ordered: list[str] = []
        visiting: list[str] = []

        def visit(doc_id):
            if doc_id in ordered:
                return
            if doc_id in visiting:
                raise RegistryError("Dependency cycle: " + " -> ".join(visiting + [doc_id]))
            if doc_id not in table:
                raise RegistryError(f"Unknown skill ID: {doc_id}")
            visiting.append(doc_id)
            for dependency in table[doc_id].get("requires") or ():
                visit(dependency)
            visiting.pop()
            ordered.append(doc_id)

        for doc_id in self.task(task_id).requires:
            visit(doc_id)
        return [self.document(doc_id) for doc_id in ordered]

    def request_for(self, task_id: str, skip: frozenset = frozenset()) -> str:
        """The runtime prompts of every skill the task loads."""
        table = self._index()["documents"]
        return "\n".join(
            str(table[doc.id]["prompt"]) for doc in self.documents_for(task_id)
            if table[doc.id].get("prompt") and doc.id not in skip
        )

    # ------------------------------------------------------------- all files
    def validate(self) -> None:
        """Check every entry. Called once when the server starts."""
        index = self._index()
        for doc_id in index["documents"]:
            self.document(doc_id)
        for schema_id in index["schemas"]:
            self.schema(schema_id)
        for task_id in index["tasks"]:
            task = self.task(task_id)
            for schema_id in (task.schema_id, task.input_schema):
                if schema_id:
                    self.schema(schema_id)
            self.documents_for(task_id)

    def fingerprint(self) -> str:
        """Changes when the registry, any skill or any schema changes."""
        index = self._index()
        parts = [index["digest"]]
        for section in ("documents", "schemas"):
            for entry_id in sorted(index[section]):
                _, digest = self._read(index[section][entry_id].get("path"))
                parts.append(f"{entry_id}:{digest}")
        return _sha("|".join(parts))


registry = SkillRegistry()

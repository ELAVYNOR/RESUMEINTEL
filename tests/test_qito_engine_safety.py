import asyncio
from types import SimpleNamespace

import pytest

from backend.qito.engine import QitoEngine
from backend.qito.policies import QitoConfig


def test_evidence_directory_rejects_parent_escape(tmp_path):
    scan_dir = tmp_path / "scan"
    scan_dir.mkdir()
    outside = scan_dir / ".." / "outside" / "evidence"
    workspace = SimpleNamespace(
        scan_id="scan-1",
        scan_dir=scan_dir,
        resolve_path=lambda _: outside,
    )
    engine = QitoEngine(QitoConfig(evidence_dir="", telemetry=False))

    with pytest.raises(ValueError, match="escapes"):
        engine.evidence_directory_for(workspace)
    assert not (tmp_path / "outside").exists()


def test_compact_session_uses_registered_or_injected_compactor():
    engine = QitoEngine(QitoConfig(telemetry=True))

    async def compact(session, **kwargs):
        return session == "test-session" and kwargs["force"]

    result = asyncio.run(engine.compact_session("test-session", model="model",
                                               force=True, compactor=compact))

    assert result is True
    assert engine.telemetry.compactions_applied == 1

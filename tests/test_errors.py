from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from backend.core.errors import GENERIC_MESSAGE, register_error_handlers


def make_client():
    app = FastAPI()
    register_error_handlers(app)

    @app.get("/boom")
    def boom():
        raise RuntimeError("secret database password is hunter2")

    @app.get("/missing")
    def missing():
        raise HTTPException(status_code=404, detail="Not found")

    return TestClient(app, raise_server_exceptions=False)


def test_unexpected_error_is_generic_and_does_not_leak():
    response = make_client().get("/boom")
    assert response.status_code == 500
    assert response.json() == {"detail": GENERIC_MESSAGE}
    assert "hunter2" not in response.text


def test_http_exceptions_pass_through_unchanged():
    response = make_client().get("/missing")
    assert response.status_code == 404
    assert response.json() == {"detail": "Not found"}


def test_ai_route_failure_does_not_leak_details(monkeypatch):
    from backend.ai import routes
    from backend.main import app

    def explode(_text):
        raise RuntimeError("API key sk-123 rejected")

    monkeypatch.setattr(routes, "analyze_job_description", explode)
    client = TestClient(app, raise_server_exceptions=False)
    response = client.post(
        "/ai/job-description/analyze",
        json={"job_description": "Python developer needed"},
    )
    assert response.status_code == 500
    assert "sk-123" not in response.text

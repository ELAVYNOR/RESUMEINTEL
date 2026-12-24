# backend/api/runs.py
"""Start, poll and cancel a generation. Runs the same handlers as /generate."""
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, ValidationError

from backend.ai import runs
from backend.api.schemas import (ConfirmedResumeRequest, DefaultResumeRequest,
                                 TitleResumeRequest)
from backend.storage.docstore import user_tag

REQUESTS = {"jd": ConfirmedResumeRequest, "title": TitleResumeRequest,
            "default": DefaultResumeRequest}


class RunRequest(BaseModel):
    mode: Literal["jd", "title", "default"]
    payload: dict = Field(default_factory=dict)
    client_request_id: str = Field(default="", max_length=64)


def build_runs_router(handlers: dict) -> APIRouter:
    """handlers: {mode: existing endpoint function}."""
    router = APIRouter(prefix="/generate/runs", tags=["Runs"])

    @router.post("", status_code=202)
    def create(body: RunRequest):
        try:
            request = REQUESTS[body.mode](**body.payload)
        except ValidationError as error:
            raise HTTPException(422, error.errors()[0]["msg"]) from error
        run = runs.start(user_tag(), body.client_request_id,
                         lambda: handlers[body.mode](request))
        return run.view()

    @router.get("/{run_id}")
    def read(run_id: str, after: int = 0):
        return runs.get(user_tag(), run_id).view(after)

    @router.delete("/{run_id}")
    def stop(run_id: str):
        return runs.cancel(user_tag(), run_id).view()

    return router

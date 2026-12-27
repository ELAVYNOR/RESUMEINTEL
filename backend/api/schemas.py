from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ProfileType = Literal["fresher", "experienced"]


class JobDescriptionRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    job_description: str = Field(..., min_length=30, max_length=15000)


class ConfirmedResumeRequest(JobDescriptionRequest):
    confirmed_skills: list[str] = Field(default_factory=list)
    # Bold the job keywords in the resume. Mirrors the frontend checkbox.
    highlight: bool = True
    include_photo: bool = True
    profile_type: ProfileType = "fresher"
    # AI provider for this one request. None = use LLM_PROVIDER from .env.
    provider: Literal["gemini", "meta", "openrouter"] | None = None


class DefaultResumeRequest(BaseModel):
    highlight: bool = True
    include_photo: bool = True
    profile_type: ProfileType = "fresher"
    # AI provider for this one request. None = use LLM_PROVIDER from .env.
    provider: Literal["gemini", "meta", "openrouter"] | None = None


class TitleResumeRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=80)
    level: Literal["Fresher", "Junior"] = "Fresher"
    # Bold the job keywords in the resume. Mirrors the frontend checkbox.
    highlight: bool = True
    include_photo: bool = True
    profile_type: ProfileType = "fresher"
    # AI provider for this one request. None = use LLM_PROVIDER from .env.
    provider: Literal["gemini", "meta", "openrouter"] | None = None

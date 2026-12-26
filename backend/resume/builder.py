# backend/resume/builder.py
import copy

from backend.models.resume_object import ResumeObject
from backend.utils.urls import clean_links


def build_resume(
    personal,
    summary,
    skills,
    projects,
    draft=None,
):
    """Assemble the resume. With a draft, its reviewed sections are used as they are."""
    source = draft or {}

    def section(name):
        return copy.deepcopy(source[name] if draft else personal.get(name, []))

    return ResumeObject(

        header=clean_links({
            **personal.get("profile", {}),
            **personal.get("contact", {}),
        }),

        summary={
            "content": summary
        },

        skills=skills,

        projects=[clean_links(project) for project in (projects or [])[:3]],

        education=section("education"),

        experience=section("experience"),

        certifications=section("certifications"),

        achievements=section("achievements"),
    )

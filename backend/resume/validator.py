REQUIRED_HEADER = [
    "professional_title",
    "email",
    "phone",
]


def _has_name(header) -> bool:
    if header.get("full_name"):
        return True
    return bool(header.get("first_name") or header.get("last_name"))


def validate_resume(resume, source_experience=None):
    """Check the header and that Experience is exactly what was saved."""
    missing = [
        field for field in REQUIRED_HEADER
        if not resume.header.get(field)
    ]
    if not _has_name(resume.header):
        missing = ["full_name", *missing]
    experience_unchanged = (
        True
        if source_experience is None
        else resume.experience == source_experience
    )
    return {
        "valid": len(missing) == 0 and experience_unchanged,
        "missing": missing,
        "experience_unchanged": experience_unchanged,
    }

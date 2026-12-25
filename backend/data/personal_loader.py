from backend.storage import docstore


def load_personal_data():
    """Profile, contact, skills, summary, education, experience, ... for the
    current user (JSON files locally, the database on the live site)."""
    return docstore.read_all_personal()

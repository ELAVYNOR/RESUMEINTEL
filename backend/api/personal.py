from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, Response, UploadFile

from backend.api import validate
from backend.storage import docstore, photo

router = APIRouter(prefix="/personal", tags=["Personal"])

PROFILE = Path("data/personal/profile.json")


@router.get("/")
def get_profile():
    return docstore.read(PROFILE)


@router.put("/")
def update_profile(data: dict):
    if isinstance(data, dict):
        first = str(data.get("first_name") or "").strip()
        last = str(data.get("last_name") or "").strip()
        if (first or last) and not str(data.get("full_name") or "").strip():
            data = {**data, "full_name": " ".join(p for p in (first, last) if p)}
    docstore.write(PROFILE, validate.record(data))

    return {"message": "Profile Updated"}


# ------------------------------------------------------------------ photo
@router.get("/photo")
def get_photo():
    stored = photo.load()
    if not stored:
        raise HTTPException(status_code=404, detail="No photo uploaded.")

    data, content_type = stored
    return Response(
        content=data,
        media_type=content_type,
        headers={"Cache-Control": "private, no-store"},
    )


@router.post("/photo")
def upload_photo(file: UploadFile, request: Request):
    # Refuse oversized uploads before reading them (5 MB + form overhead).
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > photo.MAX_BYTES + 512 * 1024:
        raise HTTPException(status_code=413, detail="The photo must be 5 MB or smaller.")

    raw = file.file.read(photo.MAX_BYTES + 1)  # never read more than the limit

    try:
        photo.save(photo.process(raw))
    except photo.PhotoRejected as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    return {"message": "Photo Updated"}


@router.delete("/photo")
def delete_photo():
    photo.delete()

    return {"message": "Photo Removed"}

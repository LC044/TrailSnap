from typing import List
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from app.api.deps import get_current_user
from app.db.models.user import User
from app.dependencies import get_db, BaseResponse
from app.crud import ocr as crud
from app.schemas import ocr as schemas
from app.db.models.photo import Photo

router = APIRouter()


def _require_owned_photo(db: Session, photo_id: UUID, current_user: User, *, exclude_deleted: bool = False):
    query = db.query(Photo).filter(Photo.id == photo_id, Photo.owner_id == current_user.id)
    if exclude_deleted:
        query = query.filter(Photo.is_deleted == False)
    photo = query.first()
    if not photo:
        raise HTTPException(status_code=404, detail="Photo not found")
    return photo


@router.get("", response_model=BaseResponse[schemas.OCRResponse], summary="Get OCR records")
def get_ocr_records(
    photo_id: UUID = Query(..., description="The ID of the photo to retrieve OCR records for"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Get all OCR recognition records for a specific photo.
    Returns the text, confidence score, and polygon coordinates for each detected text region.
    """
    _require_owned_photo(db, photo_id, current_user, exclude_deleted=True)
    records = crud.get_ocr_by_photo_id(db, photo_id)
    return BaseResponse(
        code = 200,
        msg = '',
        data = {
            "count": len(records),
            "records": records
        }
    )

@router.delete("/{photo_id}", summary="Delete OCR records")
def delete_ocr_records(
    photo_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Delete all OCR recognition records for a specific photo.
    """
    photo = _require_owned_photo(db, photo_id, current_user, exclude_deleted=False)
    if photo and photo.processed_tasks:
        tasks = dict(photo.processed_tasks)
        if 'ocr' in tasks:
            tasks['ocr'] = False
            photo.processed_tasks = tasks
            db.add(photo)

    count = crud.delete_ocr_by_photo_id(db, photo_id)

    return BaseResponse(
        code = 200,
        msg = "success",
        data = {"status": "success", "deleted_count": count}
    )

from uuid import UUID
from typing import List, Optional
import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func, extract

import app.crud.photo
from app.db.models import User
from app.dependencies import get_db
from app.db.models.photo import Photo
from app.db.models.album import Album
from app.schemas.album import TimelineItem, TimelineStats
from app.schemas.dashboard import DashboardResponse, HeatmapResponse, EmotionCalendarResponse
from app.schemas.filter import FilterOptions
from app.crud import dashboard as crud_dashboard
from app.crud import album as crud_album
from app.api.deps import get_current_user

router = APIRouter()

@router.get('/timeline', response_model=TimelineStats)
def get_timeline_stats(
    album_id: UUID|None = None,
    years: Optional[List[int]] = Query(None),
    cities: Optional[List[str]] = Query(None),
    makes: Optional[List[str]] = Query(None),
    models: Optional[List[str]] = Query(None),
    is_panorama: Optional[bool] = None,
    image_types: Optional[List[str]] = Query(None),
    file_types: Optional[List[str]] = Query(None),
    uploaded_after: Optional[datetime.datetime] = None,
    uploaded_before: Optional[datetime.datetime] = None,
    province: Optional[str] = None,
    folder: Optional[str] = None,
    folder_direct: bool = False,
    time_field: str = Query("photo_time", pattern="^(photo_time|upload_time)$"),
    include_covers: bool = False,
    search_type: Optional[str] = Query(None, pattern="^(person|location|ocr|album|folder|filename|tag|scene|date)$"),
    search_text: Optional[str] = None,
    people: Optional[List[str]] = Query(None),
    categories: Optional[List[str]] = Query(None),
    start_time: Optional[datetime.datetime] = None,
    end_time: Optional[datetime.datetime] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    folder_roots = None
    if folder_direct and not (folder and folder.strip()):
        from app.utils.path import get_user_roots
        folder_roots = get_user_roots(current_user.id, db)
    from app.core.read_cache import cached_read
    cache_key = (
        "stats_timeline",
        str(current_user.id),
        str(album_id) if album_id else None,
        tuple(years) if years else None,
        tuple(cities) if cities else None,
        tuple(makes) if makes else None,
        tuple(models) if models else None,
        is_panorama,
        tuple(image_types) if image_types else None,
        tuple(file_types) if file_types else None,
        uploaded_after.isoformat() if uploaded_after else None,
        uploaded_before.isoformat() if uploaded_before else None,
        province,
        folder,
        folder_direct,
        time_field,
        include_covers,
        search_type if isinstance(search_type, str) else None,
        search_text,
        tuple(people) if isinstance(people, list) else None,
        tuple(categories) if isinstance(categories, list) else None,
        start_time.isoformat() if start_time else None,
        end_time.isoformat() if end_time else None,
    )
    return cached_read(
        db,
        cache_key,
        lambda: app.crud.photo.get_timeline_stats(
            db,
            album_id=album_id,
            search_type=search_type if isinstance(search_type, str) else None, search_text=search_text,
            people=people if isinstance(people, list) else None,
            categories=categories if isinstance(categories, list) else None,
            start_time=start_time, end_time=end_time,
            years=years,
            cities=cities,
            makes=makes,
            models=models,
            is_panorama=is_panorama,
            image_types=image_types,
            file_types=file_types,
            uploaded_after=uploaded_after,
            uploaded_before=uploaded_before,
            province=province,
            folder=folder,
            folder_direct=folder_direct,
            folder_roots=folder_roots,
            time_field=time_field, include_covers=include_covers,
            user_id=current_user.id
        ),
        ttl_seconds=30.0,
        owner_id=current_user.id,
        namespace="photos",
    )

@router.get("/dashboard", response_model=DashboardResponse)
def get_dashboard_overview(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """
    Get dashboard overview data.
    """
    from app.core.read_cache import cached_read
    return cached_read(
        db,
        ("stats_dashboard", str(current_user.id)),
        lambda: crud_dashboard.get_dashboard_stats(db, owner_id=current_user.id),
        ttl_seconds=30.0,
    )

@router.get("/heatmap", response_model=HeatmapResponse)
def get_heatmap_stats(year: Optional[int] = Query(None), db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """
    Get heatmap stats data.
    """
    return crud_dashboard.get_heatmap_stats(db, owner_id=current_user.id, year=year)

@router.get("/emotion-calendar", response_model=EmotionCalendarResponse)
def get_emotion_calendar(year: Optional[int] = Query(None), db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """
    Get emotion calendar data - per-day dominant colors and emotion hints.
    """
    from app.core.read_cache import cached_read
    return cached_read(
        db,
        ("stats_emotion_calendar", str(current_user.id), year),
        lambda: crud_dashboard.get_emotion_calendar_stats(db, owner_id=current_user.id, year=year),
        ttl_seconds=60.0,
    )

@router.get("/filters", response_model=FilterOptions)
def get_filter_options(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """
    Get all available filter options.
    """
    from app.core.read_cache import cached_read
    return cached_read(
        db,
        ("stats_filters", str(current_user.id)),
        lambda: app.crud.photo.get_filter_options(db, user_id=current_user.id),
        ttl_seconds=30.0,
    )

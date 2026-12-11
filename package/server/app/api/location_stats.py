from typing import List, Optional
from uuid import UUID
from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.dependencies import BaseResponse, get_db
from app.api import deps
from app.db.models import User
from app.crud import location_stats as crud
from app.schemas.location_stats import (
    OverviewStats, AnnualTrendItem, MonthlyRadarItem,
    PlacesResponse, HeatmapRangeResponse, PersonPlacesResponse, TopPersonPlaces,
)

router = APIRouter()


@router.get("/overview", response_model=OverviewStats, summary="足迹概览")
def get_overview(
    start_date: Optional[str] = Query(None, description="开始日期 YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="结束日期 YYYY-MM-DD"),
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
):
    from app.core.read_cache import cached_read
    return cached_read(
        db,
        ("location_stats_overview", str(current_user.id), start_date, end_date),
        lambda: crud.get_overview(db, current_user.id, start_date, end_date),
        ttl_seconds=60.0,
        namespace="location",
    )


@router.get("/annual-trend", response_model=List[AnnualTrendItem], summary="年度旅行趋势")
def get_annual_trend(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
):
    from app.core.read_cache import cached_read
    return cached_read(
        db,
        ("location_stats_annual_trend", str(current_user.id), start_date, end_date),
        lambda: crud.get_annual_trend(db, current_user.id, start_date, end_date),
        ttl_seconds=60.0,
        namespace="location",
    )


@router.get("/monthly-radar", response_model=List[MonthlyRadarItem], summary="月度出行雷达")
def get_monthly_radar(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
):
    from app.core.read_cache import cached_read
    return cached_read(
        db,
        ("location_stats_monthly_radar", str(current_user.id), start_date, end_date),
        lambda: crud.get_monthly_radar(db, current_user.id, start_date, end_date),
        ttl_seconds=60.0,
        namespace="location",
    )


@router.get("/places", response_model=PlacesResponse, summary="最常去的地方与重访清单")
def get_places(
    level: str = Query('city', regex='^(city|province|district|scene)$'),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    parent_region: Optional[str] = Query(None, description="按省份过滤"),
    limit: int = Query(10, ge=1, le=50),
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
):
    from app.core.read_cache import cached_read
    return cached_read(
        db,
        ("location_stats_places", str(current_user.id), level, start_date, end_date, parent_region, limit),
        lambda: crud.get_places(db, current_user.id, level, start_date, end_date, parent_region, limit),
        ttl_seconds=60.0,
        namespace="location",
    )


@router.get("/heatmap", response_model=HeatmapRangeResponse, summary="旅行日历热力图")
def get_heatmap(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
):
    from app.core.read_cache import cached_read
    return cached_read(
        db,
        ("location_stats_heatmap", str(current_user.id), start_date, end_date),
        lambda: crud.get_heatmap_range(db, current_user.id, start_date, end_date),
        ttl_seconds=60.0,
        namespace="location",
    )


@router.get('/person-places', response_model=BaseResponse[PersonPlacesResponse], summary='人物地点统计')
def get_person_places(
    person_id: UUID,
    level: str = Query('city', pattern='^(city|province|district|scene)$'),
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    parent_region: Optional[str] = Query(None, max_length=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
):
    if start_date and end_date and start_date > end_date:
        return BaseResponse.fail(code=400, msg='开始日期不能晚于结束日期')
    from app.core.read_cache import cached_read
    s_iso = start_date.isoformat() if start_date else None
    e_iso = end_date.isoformat() if end_date else None
    return BaseResponse.success(data=cached_read(
        db,
        ("location_stats_person_places", str(current_user.id), str(person_id), level, s_iso, e_iso, parent_region),
        lambda: crud.get_person_places(
            db, current_user.id, person_id, level, s_iso, e_iso, parent_region,
        ),
        ttl_seconds=60.0,
        namespace="location",
    ))


@router.get('/top-person-places', response_model=BaseResponse[List[TopPersonPlaces]], summary='照片最多人物的足迹')
def get_top_person_places(
    level: str = Query('city', pattern='^(city|province|district|scene)$'),
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    parent_region: Optional[str] = Query(None, max_length=100),
    limit: int = Query(5, ge=1, le=5),
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
):
    if start_date and end_date and start_date > end_date:
        return BaseResponse.fail(code=400, msg='开始日期不能晚于结束日期')
    from app.core.read_cache import cached_read
    s_iso = start_date.isoformat() if start_date else None
    e_iso = end_date.isoformat() if end_date else None
    return BaseResponse.success(data=cached_read(
        db,
        ("location_stats_top_person_places", str(current_user.id), level, s_iso, e_iso, parent_region, limit),
        lambda: crud.get_top_person_places(
            db, current_user.id, level, s_iso, e_iso, parent_region, limit,
        ),
        ttl_seconds=60.0,
        namespace="location",
    ))

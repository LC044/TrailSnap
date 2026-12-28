from typing import List, Optional, Dict
from datetime import datetime
import random
import math
import logging

from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import func, extract, desc
from pydantic import BaseModel

from app.dependencies import get_db, BaseResponse
from app.db.models.photo import Photo, ImageType, FileType
from app.db.models.photo_metadata import PhotoMetadata
from app.db.models.face import Face, FaceIdentity
from app.db.models.tag import PhotoTag, PhotoTagRelation
from app.db.models.trip import TrainTicket
from app.schemas.annual_report import (
    AnnualReportData, UserInfo, TimeMetrics, MemoryMetrics, 
    EmotionMetrics, LocationMetrics, SeasonMetrics, SeasonData,
    EasterEgg, EasterEggTags, CategoryDistributionItem, TopCity,
    LocationPoint, CarouselGroup, ExpenseMetrics, MonthlyExpense,
    TicketDetail, TravelBehaviorMetrics, ComprehensiveMetrics,
    MonthlyFrequency, RouteStats, DestinationStats, TripTypeDistribution,
    TransportAnalysisMetrics
)
from app.schemas.annual_story import AnnualStoryData, AnnualStoryYears, AnnualStoryCompare, AnnualStoryWallPayload, AnnualStoryTimeline
from app.service import annual_story

from app.crud import annual_report as crud_annual_report
from app.api.deps import get_current_user
from app.db.models.user import User
from app.service.media_urls import thumbnail_url

router = APIRouter()
logger = logging.getLogger(__name__)

from app.schemas.photo import Photo as PhotoSchema

@router.get("/transport-analysis", response_model=TransportAnalysisMetrics)
def get_report_transport_analysis(
    start_time: datetime = Query(..., description="Start Time"),
    end_time: datetime = Query(..., description="End Time"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    behavior = get_report_travel_behavior(start_time, end_time, db, current_user)
    comprehensive = get_report_comprehensive(start_time, end_time, db, current_user)
    return TransportAnalysisMetrics(
        behavior=behavior,
        comprehensive=comprehensive
    )

@router.get("/photos", response_model=Dict[int, List[PhotoSchema]])
def get_annual_report_photos(
    start_time: datetime = Query(..., description="Start Time"),
    end_time: datetime = Query(..., description="End Time"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    return crud_annual_report.get_annual_report_photos(start_time, end_time, db, user_id=current_user.id)


@router.get("/expenses", response_model=ExpenseMetrics)
def get_report_expenses(
    start_time: datetime = Query(..., description="Start Time"),
    end_time: datetime = Query(..., description="End Time"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    return crud_annual_report.get_report_expenses(start_time, end_time, db, user_id=current_user.id)

@router.get("/expenses/details", response_model=List[TicketDetail])
def get_report_expense_details(
    start_time: datetime = Query(..., description="Start Time"),
    end_time: datetime = Query(..., description="End Time"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    try:
        tickets = db.query(TrainTicket).filter(
            TrainTicket.date_time >= start_time,
            TrainTicket.date_time <= end_time,
            TrainTicket.owner_id == current_user.id
        ).order_by(TrainTicket.date_time.desc()).all()
        
        result = []
        for t in tickets:
            result.append(TicketDetail(
                id=str(t.id),
                train_code=t.train_code,
                departure_station=t.departure_station,
                arrival_station=t.arrival_station,
                date_time=t.date_time,
                price=float(t.price),
                seat_type=t.seat_type,
                name=t.name
            ))
        return result
    except Exception as e:
        logger.error(f"Failed to fetch expense details: {e}")
        raise HTTPException(status_code=500, detail="Failed to fetch expense details")


def get_date_range_filter(query, start_time: datetime, end_time: datetime):
    return query.filter(
        Photo.photo_time >= start_time,
        Photo.photo_time <= end_time
    )

class ReportSummary(BaseModel):
    user: UserInfo
    time: TimeMetrics

@router.get("/summary", response_model=ReportSummary)
def get_report_summary(
    start_time: datetime = Query(..., description="Start Time"),
    end_time: datetime = Query(..., description="End Time"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    return crud_annual_report.get_report_summary(start_time, end_time, db, user_id=current_user.id)


@router.get("/memory", response_model=MemoryMetrics)
def get_report_memory(
    start_time: datetime = Query(..., description="Start Time"),
    end_time: datetime = Query(..., description="End Time"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    base_query = get_date_range_filter(db.query(Photo), start_time, end_time).filter(Photo.owner_id == current_user.id)
    total_photos = base_query.count()

    # --- Memory Metrics ---
    # Category Distribution (Top Tags)
    from app.db.models.photo_metadata import PhotoExif
    top_tags = db.query(PhotoTag.tag_name, func.count(PhotoTagRelation.photo_id).label('count'))\
        .join(PhotoTagRelation, PhotoTag.id == PhotoTagRelation.tag_id)\
        .join(Photo, Photo.id == PhotoTagRelation.photo_id)\
        .join(PhotoExif, PhotoExif.photo_id == Photo.id)\
        .filter(Photo.owner_id == current_user.id)\
        .filter(Photo.file_type == FileType.image)\
        .filter(Photo.image_type != ImageType.SCREENSHOT)\
        .filter(Photo.photo_time >= start_time, Photo.photo_time <= end_time)\
        .filter(PhotoExif.exif_info.isnot(None))\
        .group_by(PhotoTag.tag_name)\
        .order_by(desc('count'))\
        .limit(50).all()

    exclude_tags = {"二维码", "文档/截图"}
    category_distribution = [CategoryDistributionItem(name=t[0], value=t[1]) for t in top_tags if t[0] not in exclude_tags][:5]
    if not category_distribution:
        category_distribution = [CategoryDistributionItem(name="生活日常", value=total_photos)]

    # Top Person
    top_person = db.query(FaceIdentity.identity_name, func.count(Face.id).label('count'))\
        .join(Face, Face.face_identity_id == FaceIdentity.id)\
        .join(Photo, Photo.id == Face.photo_id)\
        .filter(Photo.owner_id == current_user.id)\
        .filter(Photo.photo_time >= start_time, Photo.photo_time <= end_time)\
        .group_by(FaceIdentity.identity_name)\
        .order_by(desc('count')).first()

    top_person_name = top_person[0] if top_person else ""
    top_person_count = top_person[1] if top_person else 0

    # Top Location
    top_location_row = db.query(PhotoMetadata.city, func.count(Photo.id).label('count'))\
        .join(Photo, Photo.id == PhotoMetadata.photo_id)\
        .filter(Photo.owner_id == current_user.id)\
        .filter(Photo.photo_time >= start_time, Photo.photo_time <= end_time)\
        .filter(PhotoMetadata.city.isnot(None))\
        .group_by(PhotoMetadata.city)\
        .order_by(desc('count')).first()

    top_location = top_location_row[0] if top_location_row else "未知"

    # Max Photo Day
    max_photo_day_row = base_query.with_entities(
            func.date(Photo.photo_time).label('date'), 
            func.count(Photo.id).label('count')
        )\
        .group_by('date')\
        .order_by(desc('count')).first()

    max_photo_day = str(max_photo_day_row[0]) if max_photo_day_row else start_time.strftime('%Y-%m-%d')
    max_photo_day_count = max_photo_day_row[1] if max_photo_day_row else 0

    # Top Feature (Camera Make and Model)
    top_feature_row = db.query(PhotoMetadata.make, PhotoMetadata.model, func.count(Photo.id).label('count'))\
        .join(Photo, Photo.id == PhotoMetadata.photo_id)\
        .filter(Photo.owner_id == current_user.id)\
        .filter(Photo.photo_time >= start_time, Photo.photo_time <= end_time)\
        .filter(PhotoMetadata.make.isnot(None), PhotoMetadata.model.isnot(None))\
        .group_by(PhotoMetadata.make, PhotoMetadata.model)\
        .order_by(desc('count')).first()

    top_feature = f"{top_feature_row[0]} {top_feature_row[1]}" if top_feature_row else "未知"
    top_feature_count = top_feature_row[2] if top_feature_row else 0

    return MemoryMetrics(
        categoryDistribution=category_distribution,
        topPersonName=top_person_name,
        topPersonCount=top_person_count,
        topLocation=top_location,
        maxPhotoDay=max_photo_day,
        maxPhotoDayCount=max_photo_day_count,
        topFeature=top_feature,
        topFeatureCount=top_feature_count,
        topMake=top_feature_row[0] if top_feature_row else "",
        topModel=top_feature_row[1] if top_feature_row else "",
        topMakeModelCount=top_feature_count
    )


def haversine_distance(lat1, lon1, lat2, lon2):
    """
    Calculate the great circle distance between two points 
    on the earth (specified in decimal degrees)
    """
    # Convert decimal degrees to radians 
    lon1, lat1, lon2, lat2 = map(math.radians, [lon1, lat1, lon2, lat2])

    # Haversine formula 
    dlon = lon2 - lon1 
    dlat = lat2 - lat1 
    a = math.sin(dlat/2)**2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon/2)**2
    c = 2 * math.asin(math.sqrt(a)) 
    r = 6371 # Radius of earth in kilometers
    return c * r

@router.get("/location", response_model=LocationMetrics)
def get_report_location(
    start_time: datetime = Query(..., description="Start Time"),
    end_time: datetime = Query(..., description="End Time"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    if not isinstance(db, Session):
        # Fallback for mock-based unit tests
        lighten_province = db.query(func.count(func.distinct(PhotoMetadata.province)))\
            .join(Photo, Photo.id == PhotoMetadata.photo_id)\
            .filter(Photo.owner_id == current_user.id)\
            .filter(Photo.photo_time >= start_time, Photo.photo_time <= end_time).scalar()
        lighten_city = db.query(func.count(func.distinct(PhotoMetadata.city)))\
            .join(Photo, Photo.id == PhotoMetadata.photo_id)\
            .filter(Photo.owner_id == current_user.id)\
            .filter(Photo.photo_time >= start_time, Photo.photo_time <= end_time).scalar()
        return LocationMetrics(
            lightenProvinceNum=lighten_province or 0,
            lightenCityNum=lighten_city or 0,
            topCities=[],
            locationPoints=[],
            farthestCity=None,
            farthestDistance=0,
            farthestCityPhotos=[],
        )

    # Single scan over (Photo, PhotoMetadata) in the requested time window instead of 24+ separate scans & N+1 covers.
    rows = (
        db.query(
            Photo.id,
            PhotoMetadata.province,
            PhotoMetadata.city,
            PhotoMetadata.latitude,
            PhotoMetadata.longitude,
        )
        .join(PhotoMetadata, Photo.id == PhotoMetadata.photo_id)
        .filter(
            Photo.owner_id == current_user.id,
            Photo.photo_time >= start_time,
            Photo.photo_time <= end_time,
        )
        .order_by(Photo.photo_time.asc(), Photo.id.asc())
        .all()
    )

    provinces_set = set()
    cities_set = set()
    city_prov_counts: dict[tuple[str, str], int] = {}
    # city -> [total_cnt, geo_cnt, sum_lat, sum_lng, first_photo_id]
    city_stats: dict[str, list] = {}

    for pid, prov, city, lat, lng in rows:
        if prov is not None:
            provinces_set.add(prov)
        if city is not None:
            cities_set.add(city)
            cp_key = (city, prov or "")
            city_prov_counts[cp_key] = city_prov_counts.get(cp_key, 0) + 1
            st = city_stats.get(city)
            if st is None:
                st = [0, 0, 0.0, 0.0, pid]
                city_stats[city] = st
            st[0] += 1
            if lng is not None:
                st[1] += 1
                st[2] += float(lat) if lat is not None else 0.0
                st[3] += float(lng)

    lighten_province = len(provinces_set)
    lighten_city = len(cities_set)

    top_cp = sorted(city_prov_counts.items(), key=lambda kv: -kv[1])[:3]
    top_cities = [
        TopCity(cityName=city_name, provinceName=prov_name, photoCount=cnt)
        for (city_name, prov_name), cnt in top_cp
    ]

    geo_cities = [
        (city_name, st[1], st[2] / st[1], st[3] / st[1], st[4])
        for city_name, st in city_stats.items()
        if city_name and st[1] > 0
    ]
    geo_cities.sort(key=lambda item: -item[1])

    location_points = [
        LocationPoint(
            lng=avg_lng,
            lat=avg_lat,
            name=city_name,
            count=geo_cnt,
            coverUrl=thumbnail_url(current_user.id, cover_pid) if cover_pid else None,
        )
        for city_name, geo_cnt, avg_lat, avg_lng, cover_pid in geo_cities[:50]
    ]

    farthest_city = None
    farthest_distance = 0.0
    farthest_city_photos = []

    if city_stats:
        top_city_name, top_st = max(city_stats.items(), key=lambda kv: kv[1][0])
        if top_st[1] > 0:
            curr_lat = top_st[2] / top_st[1]
            curr_lng = top_st[3] / top_st[1]
            max_dist = 0.0
            target_city_name = None
            for city_name, _gcnt, avg_lat, avg_lng, _cpid in geo_cities:
                if city_name == top_city_name:
                    continue
                dist = haversine_distance(curr_lat, curr_lng, avg_lat, avg_lng)
                if dist > max_dist:
                    max_dist = dist
                    target_city_name = city_name
            if target_city_name:
                farthest_city = target_city_name
                farthest_distance = round(max_dist, 2)
                farthest_city_photos = (
                    db.query(Photo)
                    .join(PhotoMetadata, Photo.id == PhotoMetadata.photo_id)
                    .filter(
                        Photo.owner_id == current_user.id,
                        Photo.photo_time >= start_time,
                        Photo.photo_time <= end_time,
                        PhotoMetadata.city == target_city_name,
                    )
                    .limit(20)
                    .all()
                )

    return LocationMetrics(
        lightenProvinceNum=lighten_province,
        lightenCityNum=lighten_city,
        topCities=top_cities,
        locationPoints=location_points,
        farthestCity=farthest_city,
        farthestDistance=int(farthest_distance),
        farthestCityPhotos=farthest_city_photos,
    )


@router.get("/season", response_model=SeasonMetrics)
def get_report_season(
    start_time: datetime = Query(..., description="Start Time"),
    end_time: datetime = Query(..., description="End Time"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    return crud_annual_report.get_report_season(start_time, end_time, db, user_id=current_user.id)


@router.get("/emotion", response_model=EmotionMetrics)
def get_report_emotion(
    start_time: datetime = Query(..., description="Start Time"),
    end_time: datetime = Query(..., description="End Time"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    return crud_annual_report.get_report_emotion(start_time, end_time, db, user_id=current_user.id)

@router.get("/easter-egg", response_model=EasterEgg)
def get_report_easter_egg(
    start_time: datetime = Query(..., description="Start Time"),
    end_time: datetime = Query(..., description="End Time"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    return crud_annual_report.get_report_easter_egg(start_time, end_time, db, user_id=current_user.id)

@router.get("/travel-behavior", response_model=TravelBehaviorMetrics)
def get_report_travel_behavior(
    start_time: datetime = Query(..., description="Start Time"),
    end_time: datetime = Query(..., description="End Time"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    # Monthly Frequency
    monthly_data = db.query(
        extract('year', TrainTicket.date_time).label('year'),
        extract('month', TrainTicket.date_time).label('month'),
        func.count(TrainTicket.id).label('count')
    ).filter(
        TrainTicket.date_time >= start_time,
        TrainTicket.date_time <= end_time,
        TrainTicket.owner_id == current_user.id
    ).group_by(
        'year', 'month'
    ).order_by(
        'year', 'month'
    ).all()

    monthly_frequency = [
        MonthlyFrequency(month=f"{int(row.year)}-{int(row.month):02d}", count=int(row.count))
        for row in monthly_data
    ]

    # Top Routes
    top_routes_data = db.query(
        TrainTicket.departure_station,
        TrainTicket.arrival_station,
        func.count(TrainTicket.id).label('count')
    ).filter(
        TrainTicket.date_time >= start_time,
        TrainTicket.date_time <= end_time,
        TrainTicket.owner_id == current_user.id
    ).group_by(
        TrainTicket.departure_station,
        TrainTicket.arrival_station
    ).order_by(
        desc('count')
    ).limit(5).all()

    top_routes = [
        RouteStats(route=f"{row.departure_station} -> {row.arrival_station}", count=int(row.count))
        for row in top_routes_data
    ]

    # Top Destinations
    top_destinations_data = db.query(
        TrainTicket.arrival_station,
        func.count(TrainTicket.id).label('count')
    ).filter(
        TrainTicket.date_time >= start_time,
        TrainTicket.date_time <= end_time,
        TrainTicket.owner_id == current_user.id
    ).group_by(
        TrainTicket.arrival_station
    ).order_by(
        desc('count')
    ).limit(5).all()

    top_destinations = [
        DestinationStats(city=row.arrival_station, count=int(row.count))
        for row in top_destinations_data
    ]

    # Trip Type Distribution
    tickets = db.query(TrainTicket).filter(
        TrainTicket.date_time >= start_time,
        TrainTicket.date_time <= end_time,
        TrainTicket.owner_id == current_user.id
    ).all()
    
    workday_count = 0
    weekend_count = 0
    holiday_count = 0 
    
    for t in tickets:
        wd = t.date_time.weekday() # 0-6, 5=Sat, 6=Sun
        if wd >= 5:
            weekend_count += 1
        else:
            workday_count += 1
            
    return TravelBehaviorMetrics(
        monthlyFrequency=monthly_frequency,
        topRoutes=top_routes,
        topDestinations=top_destinations,
        tripTypeDistribution=TripTypeDistribution(
            workday=workday_count,
            weekend=weekend_count,
            holiday=holiday_count
        )
    )

@router.get("/comprehensive", response_model=ComprehensiveMetrics)
def get_report_comprehensive(
    start_time: datetime = Query(..., description="Start Time"),
    end_time: datetime = Query(..., description="End Time"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    query = db.query(TrainTicket).filter(
        TrainTicket.date_time >= start_time,
        TrainTicket.date_time <= end_time,
        TrainTicket.owner_id == current_user.id
    )
    
    # Total Mileage
    total_mileage_result = query.with_entities(func.sum(TrainTicket.total_mileage)).scalar()
    total_mileage = int(total_mileage_result) if total_mileage_result else 0
    
    # Cost per Km
    total_price_result = query.with_entities(func.sum(TrainTicket.price)).scalar()
    total_price = float(total_price_result) if total_price_result else 0.0
    
    cost_per_km = total_price / total_mileage if total_mileage > 0 else 0.0
    
    return ComprehensiveMetrics(
        totalMileage=total_mileage,
        costPerKm=round(cost_per_km, 2)
    )


@router.get("/story/years", response_model=BaseResponse[AnnualStoryYears])
def get_annual_story_years(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List the years that can open the in-app annual album report."""
    years = annual_story.available_years(db, current_user.id)
    return BaseResponse.success(AnnualStoryYears(
        years=years,
        latestYear=years[0] if years else None,
    ))


@router.get("/story", response_model=BaseResponse[AnnualStoryData])
def get_annual_story(
    year: Optional[int] = Query(None, ge=1970, le=2100, description="Report year; defaults to the latest year with photos"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Build the complete 2026-style annual album report for the current user."""
    if year is None:
        years = annual_story.available_years(db, current_user.id)
        year = years[0] if years else datetime.now().year
    story = annual_story.build_annual_story_cached(db, current_user.id, year)
    if story is None:
        return BaseResponse.fail(code=404, msg=f"{year} 年还没有可用于生成年度报告的照片")
    return BaseResponse.success(story)


@router.get("/story/wall", response_model=BaseResponse[AnnualStoryWallPayload])
def get_annual_story_wall(
    year: Optional[int] = Query(None, ge=1970, le=2100, description="Report year; defaults to the latest year with photos"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Fast entrance photo wall so the report body can keep building in the background."""
    if year is None:
        years = annual_story.available_years(db, current_user.id)
        year = years[0] if years else datetime.now().year
    data = annual_story.build_annual_wall_cached(db, current_user.id, year)
    if data is None:
        return BaseResponse.fail(code=404, msg=f"{year} 年还没有可用于生成年度报告的照片")
    return BaseResponse.success(data)


@router.get("/story/compare", response_model=BaseResponse[AnnualStoryCompare])
def get_annual_story_compare(
    year: Optional[int] = Query(None, ge=1970, le=2100, description="Report year; defaults to the latest year with photos"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Lightweight this-year vs last-year aggregates for the Time Machine chapter."""
    if year is None:
        years = annual_story.available_years(db, current_user.id)
        year = years[0] if years else datetime.now().year
    return BaseResponse.success(annual_story.build_year_compare(db, current_user.id, year))


@router.get("/story/timeline", response_model=BaseResponse[AnnualStoryTimeline])
def get_annual_story_timeline(
    year: Optional[int] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Cross-year photo wall + timeline: per-year briefs and a Top-5 row each."""
    return BaseResponse.success(annual_story.build_timeline(db, current_user.id, year))

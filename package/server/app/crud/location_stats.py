import math
from uuid import UUID
from datetime import datetime
from typing import List, Optional

from sqlalchemy.orm import Session
from sqlalchemy import func, desc, extract, case

from app.crud.photo_visibility import visible_photo
from app.db.models.photo import Photo
from app.db.models.photo_metadata import PhotoMetadata
from app.db.models.scene import Scene
from app.db.sql import as_date_string, date_only
from app.schemas.location_stats import (
    OverviewStats, AnnualTrendItem, MonthlyRadarItem,
    PlaceStats, PlacesResponse, HeatmapItem, HeatmapRangeResponse,
)


def _haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    lon1, lat1, lon2, lat2 = map(math.radians, [lon1, lat1, lon2, lat2])
    dlon = lon2 - lon1
    dlat = lat2 - lat1
    a = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    c = 2 * math.asin(math.sqrt(a))
    return 6371 * c


def _apply_date_filter(query, start_date: Optional[str], end_date: Optional[str]):
    if start_date:
        query = query.filter(Photo.photo_time >= start_date)
    if end_date:
        query = query.filter(Photo.photo_time <= f"{end_date} 23:59:59")
    return query


def _sqlite_location_metadata_cte(db: Session):
    from sqlalchemy import select
    from app.db.sql import is_sqlite_session

    if not isinstance(db, Session) or not is_sqlite_session(db):
        return None
    pm = PhotoMetadata.__table__.c
    return (
        select(
            pm.photo_id,
            pm.province,
            pm.city,
            pm.district,
            pm.country,
            pm.scene_id,
            pm.latitude,
            pm.longitude,
        )
        .cte("location_metadata_summary")
        .prefix_with("MATERIALIZED", dialect="sqlite")
    )


def _day_city_centroids(db: Session, owner_id: UUID, start_date: Optional[str], end_date: Optional[str], with_year: bool = False):
    """Return chronological (year?, date, city, avg_lat, avg_lng) rows for photos with GPS."""
    pm_cte = _sqlite_location_metadata_cte(db)
    pm_src = pm_cte.c if pm_cte is not None else PhotoMetadata

    date_expr = date_only(db, Photo.photo_time)
    city_expr = func.coalesce(
        func.nullif(pm_src.city, ''),
        func.nullif(pm_src.province, ''),
        '未知',
    )
    cols = [date_expr.label('d'), city_expr.label('c'),
            func.avg(pm_src.latitude).label('lat'),
            func.avg(pm_src.longitude).label('lng')]
    if with_year:
        cols.insert(0, extract('year', Photo.photo_time).label('y'))

    query = db.query(*cols) \
        .join(pm_cte if pm_cte is not None else PhotoMetadata, Photo.id == pm_src.photo_id) \
        .filter(Photo.owner_id == owner_id, Photo.is_deleted == False, visible_photo()) \
        .filter(pm_src.latitude.isnot(None)) \
        .filter(pm_src.longitude.isnot(None)) \
        .filter(Photo.photo_time.isnot(None))
    query = _apply_date_filter(query, start_date, end_date)

    group_cols = [date_expr, city_expr]
    if with_year:
        group_cols.insert(0, extract('year', Photo.photo_time))
    query = query.group_by(*group_cols).order_by(date_expr)
    return query.all()


def _travel_distance(rows) -> float:
    """Sum haversine between consecutive day-city centroids, skipping <1km jitter."""
    total = 0.0
    prev = None
    for r in rows:
        cur = (float(r.lat), float(r.lng))
        if prev is not None:
            seg = _haversine(prev[0], prev[1], cur[0], cur[1])
            if seg >= 1.0:
                total += seg
        prev = cur
    return round(total, 1)


def get_overview(db: Session, owner_id: UUID, start_date: Optional[str] = None, end_date: Optional[str] = None) -> OverviewStats:
    from app.db.sql import is_sqlite_session
    if isinstance(db, Session):
        from types import SimpleNamespace
        from sqlalchemy import false, select
        from app.crud.photo_visibility import covering_visible_photo

        sqlite = is_sqlite_session(db)
        p_table = Photo.__table__
        pm_table = PhotoMetadata.__table__
        p_tbl = p_table.c
        pm_tbl = pm_table.c

        base_where = [
            p_tbl.owner_id == owner_id,
            p_tbl.is_deleted == false(),
            covering_visible_photo(p_tbl) if sqlite else visible_photo(p_tbl),
        ]
        if start_date:
            base_where.append(p_tbl.photo_time >= start_date)
        if end_date:
            base_where.append(p_tbl.photo_time <= f"{end_date} 23:59:59")

        day_expr = (
            func.substr(p_tbl.photo_time, 1, 10)
            if sqlite
            else func.to_char(p_tbl.photo_time, "YYYY-MM-DD")
        )

        # 1. Narrow index pass over photos + photo_metadata.
        agg_stmt = (
            select(
                func.sum(
                    case(
                        ((pm_tbl.latitude.isnot(None)) & (p_tbl.photo_time.isnot(None)), 1),
                        else_=0,
                    )
                ).label("has_loc"),
                func.count(func.distinct(case((pm_tbl.province != '', pm_tbl.province), else_=None))).label("prov_cnt"),
                func.count(func.distinct(case((pm_tbl.city != '', pm_tbl.city), else_=None))).label("city_cnt"),
                func.count(func.distinct(pm_tbl.scene_id)).label("scene_cnt"),
            )
            .select_from(p_table.join(pm_table, p_tbl.id == pm_tbl.photo_id))
            .where(*base_where)
        )
        meta_agg = db.execute(agg_stmt).one()
        has_location = int(meta_agg.has_loc or 0)
        province_count = int(meta_agg.prov_cnt or 0)
        city_count = int(meta_agg.city_cnt or 0)
        scene_count = int(meta_agg.scene_cnt or 0)

        td_stmt = select(func.count(func.distinct(day_expr))).where(
            *base_where,
            p_tbl.photo_time.isnot(None),
        )
        travel_days = int(db.execute(td_stmt).scalar() or 0)

        total_distance = 0.0
        farthest_place = None
        farthest_distance = 0.0
        if has_location > 0:
            # 2. Single grouped pass by (day, fallback_city, raw_city) derives BOTH
            #    day-city travel distance AND city-level weighted centroids without a 3rd table scan!
            raw_city_expr = case(((pm_tbl.city.isnot(None)) & (pm_tbl.city != ''), pm_tbl.city), else_=None)
            fb_city_expr = func.coalesce(
                func.nullif(pm_tbl.city, ''),
                func.nullif(pm_tbl.province, ''),
                '未知',
            )
            gps_rows = db.execute(
                select(
                    day_expr.label("d"),
                    fb_city_expr.label("fb_c"),
                    raw_city_expr.label("raw_c"),
                    func.count().label("cnt"),
                    func.sum(pm_tbl.latitude).label("sum_lat"),
                    func.sum(pm_tbl.longitude).label("sum_lng"),
                )
                .select_from(p_table.join(pm_table, p_tbl.id == pm_tbl.photo_id))
                .where(
                    *base_where,
                    p_tbl.photo_time.isnot(None),
                    pm_tbl.latitude.isnot(None),
                    pm_tbl.longitude.isnot(None),
                )
                .group_by(day_expr, fb_city_expr, raw_city_expr)
                .order_by(day_expr)
            ).all()

            day_city_acc: dict[tuple[str, str], list[float]] = {}
            city_acc: dict[str, list[float]] = {}
            for d_val, fb_c, raw_c, cnt, s_lat, s_lng in gps_rows:
                c_num = int(cnt or 0)
                if c_num <= 0 or s_lat is None or s_lng is None:
                    continue
                f_lat, f_lng = float(s_lat), float(s_lng)
                dc_key = (d_val, fb_c)
                acc = day_city_acc.get(dc_key)
                if acc is None:
                    day_city_acc[dc_key] = [c_num, f_lat, f_lng]
                else:
                    acc[0] += c_num
                    acc[1] += f_lat
                    acc[2] += f_lng
                if raw_c:
                    c_acc = city_acc.get(raw_c)
                    if c_acc is None:
                        city_acc[raw_c] = [c_num, f_lat, f_lng]
                    else:
                        c_acc[0] += c_num
                        c_acc[1] += f_lat
                        c_acc[2] += f_lng

            day_rows = [
                SimpleNamespace(lat=vals[1] / vals[0], lng=vals[2] / vals[0])
                for _, vals in sorted(day_city_acc.items(), key=lambda kv: kv[0][0])
            ]
            total_distance = _travel_distance(day_rows)

            if city_acc:
                sorted_cities = sorted(city_acc.items(), key=lambda kv: kv[1][0], reverse=True)
                top_vals = sorted_cities[0][1]
                c_lat, c_lng = top_vals[1] / top_vals[0], top_vals[2] / top_vals[0]
                for c_name, vals in sorted_cities:
                    dist = _haversine(c_lat, c_lng, vals[1] / vals[0], vals[2] / vals[0])
                    if dist > farthest_distance:
                        farthest_distance = dist
                        farthest_place = c_name

        return OverviewStats(
            total_distance_km=total_distance,
            province_count=province_count,
            city_count=city_count,
            scene_count=scene_count,
            travel_days=travel_days,
            farthest_place=farthest_place,
            farthest_distance_km=round(farthest_distance, 1),
            has_location=has_location > 0,
        )

    has_location = db.query(func.count(Photo.id)) \
        .join(PhotoMetadata, Photo.id == PhotoMetadata.photo_id) \
        .filter(Photo.owner_id == owner_id, Photo.is_deleted == False, visible_photo()) \
        .filter(PhotoMetadata.latitude.isnot(None)) \
        .filter(Photo.photo_time.isnot(None))
    has_location = _apply_date_filter(has_location, start_date, end_date).scalar() or 0

    province_count = db.query(func.count(func.distinct(case((PhotoMetadata.province != '', PhotoMetadata.province), else_=None)))) \
        .join(Photo, Photo.id == PhotoMetadata.photo_id) \
        .filter(Photo.owner_id == owner_id, Photo.is_deleted == False, visible_photo())
    province_count = _apply_date_filter(province_count, start_date, end_date).scalar() or 0

    city_count = db.query(func.count(func.distinct(case((PhotoMetadata.city != '', PhotoMetadata.city), else_=None)))) \
        .join(Photo, Photo.id == PhotoMetadata.photo_id) \
        .filter(Photo.owner_id == owner_id, Photo.is_deleted == False, visible_photo())
    city_count = _apply_date_filter(city_count, start_date, end_date).scalar() or 0

    scene_count = db.query(func.count(func.distinct(PhotoMetadata.scene_id))) \
        .join(Photo, Photo.id == PhotoMetadata.photo_id) \
        .filter(Photo.owner_id == owner_id, Photo.is_deleted == False, visible_photo()) \
        .filter(PhotoMetadata.scene_id.isnot(None))
    scene_count = _apply_date_filter(scene_count, start_date, end_date).scalar() or 0

    travel_days = db.query(func.count(func.distinct(date_only(db, Photo.photo_time)))) \
        .filter(Photo.owner_id == owner_id, Photo.is_deleted == False, visible_photo()) \
        .filter(Photo.photo_time.isnot(None))
    travel_days = _apply_date_filter(travel_days, start_date, end_date).scalar() or 0

    total_distance = 0.0
    farthest_place = None
    farthest_distance = 0.0
    if has_location > 0:
        total_distance = _travel_distance(_day_city_centroids(db, owner_id, start_date, end_date))

        pm_cte2 = _sqlite_location_metadata_cte(db)
        pm_src2 = pm_cte2.c if pm_cte2 is not None else PhotoMetadata
        city_centroids = db.query(
            pm_src2.city.label('c'),
            func.avg(pm_src2.latitude).label('lat'),
            func.avg(pm_src2.longitude).label('lng'),
            func.count(Photo.id).label('cnt'),
        )
        if pm_cte2 is not None:
            city_centroids = city_centroids.select_from(pm_cte2)
        city_centroids = city_centroids.join(Photo, Photo.id == pm_src2.photo_id) \
         .filter(Photo.owner_id == owner_id, Photo.is_deleted == False, visible_photo()) \
         .filter(pm_src2.city.isnot(None), pm_src2.city != '') \
         .filter(pm_src2.latitude.isnot(None)) \
         .filter(Photo.photo_time.isnot(None))
        city_centroids = _apply_date_filter(city_centroids, start_date, end_date) \
            .group_by(pm_src2.city).order_by(desc(func.count(Photo.id))).all()

        if city_centroids:
            center = city_centroids[0]
            c_lat, c_lng = float(center.lat), float(center.lng)
            for row in city_centroids:
                dist = _haversine(c_lat, c_lng, float(row.lat), float(row.lng))
                if dist > farthest_distance:
                    farthest_distance = dist
                    farthest_place = row.c

    return OverviewStats(
        total_distance_km=total_distance,
        province_count=province_count,
        city_count=city_count,
        scene_count=scene_count,
        travel_days=travel_days,
        farthest_place=farthest_place,
        farthest_distance_km=round(farthest_distance, 1),
        has_location=has_location > 0,
    )


def get_annual_trend(db: Session, owner_id: UUID, start_date: Optional[str] = None, end_date: Optional[str] = None) -> List[AnnualTrendItem]:
    year_counts = db.query(
        extract('year', Photo.photo_time).label('y'),
        func.count(Photo.id).label('cnt'),
    ).filter(Photo.owner_id == owner_id, Photo.is_deleted == False, visible_photo()) \
     .filter(Photo.photo_time.isnot(None))
    year_counts = _apply_date_filter(year_counts, start_date, end_date) \
        .group_by(extract('year', Photo.photo_time)).order_by(extract('year', Photo.photo_time)).all()

    centroids = _day_city_centroids(db, owner_id, start_date, end_date, with_year=True)
    per_year_rows: dict = {}
    for r in centroids:
        per_year_rows.setdefault(int(r.y), []).append(r)

    return [
        AnnualTrendItem(
            year=int(row.y),
            photo_count=row.cnt,
            distance_km=_travel_distance(per_year_rows.get(int(row.y), [])),
        )
        for row in year_counts
        if row.y is not None
    ]


def get_monthly_radar(db: Session, owner_id: UUID, start_date: Optional[str] = None, end_date: Optional[str] = None) -> List[MonthlyRadarItem]:
    month_counts = db.query(
        extract('month', Photo.photo_time).label('m'),
        func.count(Photo.id).label('cnt'),
    ).filter(Photo.owner_id == owner_id, Photo.is_deleted == False, visible_photo()) \
     .filter(Photo.photo_time.isnot(None))
    month_counts = _apply_date_filter(month_counts, start_date, end_date) \
        .group_by(extract('month', Photo.photo_time)).all()

    count_map = {int(r.m): r.cnt for r in month_counts if r.m is not None}
    max_count = max(count_map.values()) if count_map else 0
    return [
        MonthlyRadarItem(
            month=m,
            photo_count=count_map.get(m, 0),
            activity_score=round(count_map.get(m, 0) / max_count * 100) if max_count else 0,
        )
        for m in range(1, 13)
    ]


def get_places(db: Session, owner_id: UUID, level: str = 'city', start_date: Optional[str] = None,
               end_date: Optional[str] = None, parent_region: Optional[str] = None, limit: int = 10) -> PlacesResponse:
    pm_cte = _sqlite_location_metadata_cte(db)
    pm_src = pm_cte.c if pm_cte is not None else PhotoMetadata
    pm_join = pm_cte if pm_cte is not None else PhotoMetadata

    is_scene = False
    if level == 'province':
        group_col = pm_src.province
    elif level == 'district':
        group_col = pm_src.district
    elif level == 'scene':
        group_col = Scene.name
        is_scene = True
    else:
        group_col = pm_src.city

    date_expr = date_only(db, Photo.photo_time)
    query = db.query(
        group_col.label('name'),
        date_expr.label('d'),
        func.count(Photo.id).label('cnt'),
    ).filter(Photo.owner_id == owner_id, Photo.is_deleted == False, visible_photo()) \
     .filter(Photo.photo_time.isnot(None)) \
     .filter(group_col.isnot(None))

    if is_scene:
        query = query.join(pm_join, Photo.id == pm_src.photo_id) \
                     .join(Scene, pm_src.scene_id == Scene.id)
    else:
        query = query.join(pm_join, Photo.id == pm_src.photo_id)
        query = query.filter(group_col != '')

    if parent_region:
        query = query.filter(pm_src.province == parent_region)
    query = _apply_date_filter(query, start_date, end_date)

    rows = query.group_by(group_col, date_expr).order_by(group_col, date_expr).all()

    places: dict = {}
    for r in rows:
        name = r.name
        d_str = as_date_string(r.d)
        entry = places.setdefault(name, {'name': name, 'photo_count': 0, 'dates': []})
        entry['photo_count'] += r.cnt
        entry['dates'].append(d_str)

    all_places = []
    for p in places.values():
        dates = sorted(set(p['dates']))
        all_places.append(PlaceStats(
            name=p['name'],
            level=level,
            photo_count=p['photo_count'],
            first_date=dates[0] if dates else None,
            last_date=dates[-1] if dates else None,
            visit_count=len(dates),
            visit_dates=dates,
        ))

    top_places = sorted(all_places, key=lambda x: x.photo_count, reverse=True)[:limit]
    revisits = sorted([p for p in all_places if p.visit_count > 1], key=lambda x: x.visit_count, reverse=True)
    return PlacesResponse(top_places=top_places, revisits=revisits)


def get_heatmap_range(db: Session, owner_id: UUID, start_date: Optional[str] = None, end_date: Optional[str] = None) -> HeatmapRangeResponse:
    date_expr = date_only(db, Photo.photo_time)
    query = db.query(
        date_expr.label('d'),
        func.count(Photo.id).label('cnt'),
    ).filter(Photo.owner_id == owner_id, Photo.is_deleted == False, visible_photo()) \
     .filter(Photo.photo_time.isnot(None))
    query = _apply_date_filter(query, start_date, end_date)
    rows = query.group_by(date_expr).order_by(date_expr).all()

    total_photos = 0
    data = []
    for r in rows:
        total_photos += r.cnt
        data.append(HeatmapItem(date=as_date_string(r.d), count=r.cnt))

    return HeatmapRangeResponse(total_photos=total_photos, total_days=len(data), data=data)


def person_photo_condition(db: Session, owner_id: UUID, person_id: UUID):
    """EXISTS keeps one photo once even if the same identity has multiple faces."""
    from app.db.models.face import Face, FaceIdentity
    return db.query(Face.id).join(FaceIdentity, Face.face_identity_id == FaceIdentity.id).filter(
        Face.photo_id == Photo.id,
        Face.is_deleted.is_(False),
        FaceIdentity.id == person_id,
        FaceIdentity.owner_id == owner_id,
        FaceIdentity.is_deleted.is_(False),
        FaceIdentity.is_hidden.is_(False),
    ).exists()


def get_person_places(db: Session, owner_id: UUID, person_id: UUID, level: str = 'city',
                      start_date: Optional[str] = None, end_date: Optional[str] = None,
                      parent_region: Optional[str] = None):
    from sqlalchemy import or_
    from app.schemas.location_stats import PersonPlaceStats, PersonPlacesResponse
    from app.service.relations import REGION_FIELDS, region_key

    pm_cte = _sqlite_location_metadata_cte(db)
    pm_src = pm_cte.c if pm_cte is not None else PhotoMetadata
    pm_join = pm_cte if pm_cte is not None else PhotoMetadata

    date_expr = date_only(db, Photo.photo_time)
    if level == 'scene':
        columns = [Scene.id, Scene.name]
    elif level in REGION_FIELDS[1:]:
        columns = [func.coalesce(func.trim(getattr(pm_src, field)), '') for field in REGION_FIELDS[:REGION_FIELDS.index(level) + 1]]
    else:
        raise ValueError('Unsupported location level')
    query = db.query(*columns, date_expr, func.count(Photo.id)).select_from(Photo).join(
        pm_join, Photo.id == pm_src.photo_id,
    ).filter(Photo.owner_id == owner_id, Photo.is_deleted.is_(False), visible_photo(), person_photo_condition(db, owner_id, person_id))
    if level == 'scene':
        query = query.join(Scene, pm_src.scene_id == Scene.id).filter(or_(Scene.owner_id == owner_id, Scene.owner_id.is_(None)))
    else:
        query = query.filter(columns[-1] != '')
    if parent_region:
        query = query.filter(pm_src.province == parent_region)
    rows = _apply_date_filter(query, start_date, end_date).group_by(*columns, date_expr).all()
    grouped = {}
    all_dates = set()
    for row in rows:
        values, day, count = list(row[:-2]), as_date_string(row[-2]) if row[-2] is not None else None, row[-1]
        key = f'scene:{values[0]}' if level == 'scene' else region_key(level, values)
        item = grouped.setdefault(key, {'values': values, 'count': 0, 'dates': set()})
        item['count'] += count
        if day:
            item['dates'].add(day)
            all_dates.add(day)
    places = []
    for key, item in grouped.items():
        values, dates = item['values'], sorted(item['dates'])
        places.append(PersonPlaceStats(
            name=values[-1], level=level,
            place_key=None if level == 'scene' else key,
            scene_id=str(values[0]) if level == 'scene' else None,
            parent_label=' · '.join(v for v in values[1:-1] if v) if level != 'scene' else '',
            photo_count=item['count'], record_days=len(dates),
            first_date=dates[0] if dates else None, last_date=dates[-1] if dates else None,
        ))
    places.sort(key=lambda p: (-p.photo_count, p.name, p.place_key or p.scene_id or ''))
    return PersonPlacesResponse(places=places, total_places=len(places), total_photos=sum(p.photo_count for p in places), total_days=len(all_dates))


def get_top_person_places(db: Session, owner_id: UUID, level: str = 'city',
                          start_date: Optional[str] = None, end_date: Optional[str] = None,
                          parent_region: Optional[str] = None, limit: int = 5):
    from sqlalchemy import String, cast, or_
    from app.db.models.face import Face, FaceIdentity
    from app.schemas.location_stats import TopPersonPlaces

    pm_cte = _sqlite_location_metadata_cte(db)
    pm_src = pm_cte.c if pm_cte is not None else PhotoMetadata
    pm_join = pm_cte if pm_cte is not None else PhotoMetadata

    count = func.count(func.distinct(Photo.id))
    query = db.query(FaceIdentity.id, FaceIdentity.identity_name,
                     func.max(cast(Photo.id, String)).label('cover'), count.label('photo_count')).select_from(FaceIdentity).join(
        Face, Face.face_identity_id == FaceIdentity.id,
    ).join(Photo, Photo.id == Face.photo_id).join(pm_join, pm_src.photo_id == Photo.id).filter(
        FaceIdentity.owner_id == owner_id, FaceIdentity.is_deleted.is_(False), FaceIdentity.is_hidden.is_(False),
        Face.is_deleted.is_(False), Photo.owner_id == owner_id, Photo.is_deleted.is_(False), visible_photo(),
    )
    if level == 'scene':
        query = query.join(Scene, Scene.id == pm_src.scene_id).filter(or_(Scene.owner_id == owner_id, Scene.owner_id.is_(None)))
    elif level in ('city', 'province', 'district'):
        query = query.filter(func.trim(getattr(pm_src, level)) != '')
    else:
        raise ValueError('Unsupported location level')
    if parent_region:
        query = query.filter(pm_src.province == parent_region)
    leaders = _apply_date_filter(query, start_date, end_date).group_by(
        FaceIdentity.id, FaceIdentity.identity_name,
    ).order_by(count.desc(), FaceIdentity.id).limit(limit).all()
    return [TopPersonPlaces(
        person_id=str(person.id), person_name=person.identity_name or '未命名人物', cover_photo_id=person.cover,
        **get_person_places(db, owner_id, person.id, level, start_date, end_date, parent_region).model_dump(),
    ) for person in leaders]

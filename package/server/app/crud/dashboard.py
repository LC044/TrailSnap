from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session
from sqlalchemy import func, extract, desc
from datetime import datetime, date, timedelta
import colorsys

from app.crud.photo_visibility import visible_photo
from app.crud.face import get_identities_with_details
from app.db.models.photo import Photo, FileType, ImageType
from app.db.models.face import Face, FaceIdentity
from app.db.models.tag import PhotoTag, PhotoTagRelation
from app.db.sql import as_date, as_date_string, date_only
from app.schemas.dashboard import (
    DashboardCard, DashboardFace,
    DashboardContentStats, ContentDetail, DashboardTime,
    DashboardTimeChartItem, DashboardResponse,
    HeatmapResponse, HeatmapItem,
    EmotionCalendarResponse, EmotionCalendarItem
)
from app.utils.color import CURRENT_COLOR_ANALYSIS_VERSION, classify_saved_palette, saved_palette_metrics

_PALETTE_STUB = [{"hex": "#000000", "ratio": 1.0}]


def _select_day_winner_entry(photo_ids: list, color_map: dict, photo_meta: dict):
    """Select the winning daily candidate tuple without requiring palette swatch extraction yet."""
    candidates = []
    for photo_id in photo_ids:
        pid_str = str(photo_id)
        record = color_map.get(pid_str)
        if not record or not record.dominant_colors:
            continue
        hint = record.emotion_hint
        brightness = record.brightness
        saturation = record.saturation
        is_legacy_muted = (
            hint == 'muted'
            and getattr(record, 'analysis_version', 1) < CURRENT_COLOR_ANALYSIS_VERSION
            and record.dominant_colors is not _PALETTE_STUB
        )
        metrics = saved_palette_metrics(record.dominant_colors) if is_legacy_muted else None
        if metrics:
            corrected = classify_saved_palette(record.dominant_colors, brightness, saturation)
            if corrected:
                hint = corrected
                brightness, saturation = metrics[:2]
        brightness = brightness if brightness is not None else 0.5
        saturation = saturation if saturation is not None else 0.0
        shot_time, image_type = photo_meta.get(pid_str, (None, None))
        if isinstance(shot_time, str):
            try:
                shot_time = datetime.fromisoformat(shot_time)
            except ValueError:
                shot_time = None
        salience = saturation * (0.6 + 0.4 * brightness) + 0.1 * (1 - abs(brightness - 0.55))
        bucket = shot_time.replace(minute=(shot_time.minute // 30) * 30, second=0, microsecond=0) if shot_time else photo_id
        candidates.append((photo_id, record, hint, brightness, saturation, salience, bucket, image_type))

    if not candidates:
        return None
    camera_candidates = [c for c in candidates if c[7] != ImageType.SCREENSHOT and c[7] != ImageType.SCREENSHOT.value]
    if camera_candidates:
        candidates = camera_candidates
    burst_best = {}
    for candidate in candidates:
        key = candidate[6]
        if key not in burst_best or candidate[5] > burst_best[key][5]:
            burst_best[key] = candidate
    independent = list(burst_best.values())
    hint_counts = {}
    for candidate in independent:
        hint_counts[candidate[2]] = hint_counts.get(candidate[2], 0) + 1
    return max(independent, key=lambda c: (0.75 * c[5] + 0.25 * hint_counts[c[2]] / len(independent), str(c[0])))


def _finalize_winner_color(selected: tuple):
    """Extract the most chromatic prominent swatch from a selected daily winner."""
    colors = selected[1].dominant_colors
    if isinstance(colors, str):
        import json
        try:
            colors = json.loads(colors)
        except Exception:
            colors = None
    if not colors:
        return None, selected[2], round(selected[3], 3), round(selected[4], 3)
    swatches = [c for c in colors if isinstance(c, dict) and isinstance(c.get('hex'), str)]
    if not swatches:
        color = colors[0] if isinstance(colors[0], str) else None
    else:
        first_ratio = swatches[0].get('ratio', 1)
        eligible = [c for c in swatches if c.get('ratio', 0) >= first_ratio * 0.5] or swatches[:1]
        def chroma(c):
            try:
                hex_color = c['hex']
                rgb = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
                return colorsys.rgb_to_hsv(*rgb)[1] * c.get('ratio', 1)
            except (ValueError, TypeError):
                return 0
        color = max(eligible, key=chroma)['hex']
    return color, selected[2], round(selected[3], 3), round(selected[4], 3)


def _representative_day_color(photo_ids: list, color_map: dict, photo_meta: dict):
    """Choose a distinctive real photo, with one vote per half-hour burst."""
    selected = _select_day_winner_entry(photo_ids, color_map, photo_meta)
    if selected is None:
        return None
    return _finalize_winner_color(selected)

def get_dashboard_stats(db: Session, owner_id: UUID) -> DashboardResponse:
    from sqlalchemy import case, false, select, text
    from app.crud.photo_visibility import covering_visible_photo
    from app.db.sql import is_sqlite_session

    today_start = datetime.combine(date.today(), datetime.min.time())
    is_real_session = isinstance(db, Session)

    if is_real_session:
        # 1 & 3. Merge 5 Photo-table scans (total, today_new, size, image count, video count) into 1 pass.
        if is_sqlite_session(db):
            p_tbl = Photo.__table__.c
            agg_stmt = (
                select(
                    func.count().label("total_media"),
                    func.sum(case((p_tbl.upload_time >= today_start, 1), else_=0)).label("today_new"),
                    func.coalesce(func.sum(p_tbl.size), 0).label("total_size"),
                    func.sum(case((p_tbl.file_type == FileType.image.value, 1), else_=0)).label("photos_count"),
                    func.sum(case((p_tbl.file_type.in_([FileType.video.value, FileType.live_photo.value]), 1), else_=0)).label("videos_count"),
                )
                .with_hint(Photo.__table__, "INDEXED BY ix_photos_dashboard_summary", dialect_name="sqlite")
                .where(
                    p_tbl.owner_id == owner_id,
                    p_tbl.is_deleted == false(),
                    covering_visible_photo(p_tbl),
                )
            )
            agg_row = db.execute(agg_stmt).one()
        else:
            agg_row = db.query(
                func.count(Photo.id).label("total_media"),
                func.sum(case((Photo.upload_time >= today_start, 1), else_=0)).label("today_new"),
                func.coalesce(func.sum(Photo.size), 0).label("total_size"),
                func.sum(case((Photo.file_type == FileType.image, 1), else_=0)).label("photos_count"),
                func.sum(case((Photo.file_type.in_([FileType.video, FileType.live_photo]), 1), else_=0)).label("videos_count"),
            ).filter(Photo.owner_id == owner_id).one()

        total_media = int(agg_row.total_media or 0)
        today_new = int(agg_row.today_new or 0)
        total_size_bytes = int(agg_row.total_size or 0)
        photos_count = int(agg_row.photos_count or 0)
        videos_count = int(agg_row.videos_count or 0)
    else:
        total_media = db.query(Photo).filter(Photo.owner_id == owner_id).count()
        today_new = db.query(Photo).filter(Photo.upload_time >= today_start, Photo.owner_id == owner_id).count()
        total_size_bytes = db.query(func.sum(Photo.size)).filter(Photo.owner_id == owner_id).scalar() or 0

    storage_gb = total_size_bytes / (1024 * 1024 * 1024)
    storage_used = f"{storage_gb:.1f}GB"

    card = DashboardCard(
        total_media=total_media,
        today_new=today_new,
        storage_used=storage_used
    )

    # 2. Face Stats
    total_identified = db.query(FaceIdentity).filter(FaceIdentity.is_deleted == False, FaceIdentity.owner_id == owner_id).count()

    if is_real_session:
        p_table = Photo.__table__
        f_table = Face.__table__
        p_tbl = p_table.c
        f_tbl = f_table.c
        face_stmt = (
            select(
                func.count(f_tbl.id),
                func.count(func.distinct(f_tbl.photo_id)),
            )
            .select_from(f_table.join(p_table, f_tbl.photo_id == p_tbl.id))
            .where(
                f_tbl.face_identity_id.is_(None),
                f_tbl.is_deleted == false(),
                p_tbl.owner_id == owner_id,
            )
        )
        if db.info.get("public_gallery_read"):
            face_stmt = face_stmt.where(p_tbl.is_deleted == false(), covering_visible_photo(p_tbl))
        elif db.info.get("public_gallery"):
            face_stmt = face_stmt.where(p_tbl.vault_id.is_(None))
        pending_row = db.execute(face_stmt).one()
        pending_faces_count = int(pending_row[0] or 0)
        unidentified_photos_count = int(pending_row[1] or 0)
    else:
        pending_faces_count = db.query(Face).join(Photo, Face.photo_id == Photo.id).filter(Face.face_identity_id == None, Face.is_deleted == False, Photo.owner_id == owner_id).count()
        unidentified_photos_count = db.query(func.count(func.distinct(Face.photo_id))).join(Photo, Face.photo_id == Photo.id).filter(Face.face_identity_id == None, Face.is_deleted == False, Photo.owner_id == owner_id).scalar() or 0
        photos_count = db.query(Photo).filter(Photo.file_type == FileType.image, Photo.owner_id == owner_id).count()
        videos_count = db.query(Photo).filter(Photo.file_type.in_([FileType.video, FileType.live_photo]), Photo.owner_id == owner_id).count()

    top_faces = get_identities_with_details(db, owner_id=owner_id, skip=0, limit=3)

    face_stats = DashboardFace(
        total_identified=total_identified,
        top_faces=top_faces,
        pending_faces_count=pending_faces_count,
        unidentified_photos_count=unidentified_photos_count
    )

    # 3. Content Stats
    photos_detail = ContentDetail(
        total=photos_count,
        sub_1_label="普通",
        sub_1_count=photos_count,
        sub_2_label="截图",
        sub_2_count=0
    )

    videos_detail = ContentDetail(
        total=videos_count,
        sub_1_label="短视频",
        sub_1_count=videos_count,
        sub_2_label="长视频",
        sub_2_count=0
    )

    # Tags (Scenery, Food): on SQLite, lock tag -> live-relation index -> covering photo index.
    if is_sqlite_session(db):
        tag_counts = db.execute(
            text("""
                SELECT pt.tag_name, COUNT(*)
                FROM photo_tags pt
                CROSS JOIN photo_tag_relations ptr
                  ON ptr.tag_id = pt.id AND ptr.is_deleted = false
                CROSS JOIN photos p
                  ON p.id = ptr.photo_id
                WHERE pt.is_deleted = 0
                  AND pt.tag_name IN ('风景', '美食')
                  AND p.owner_id = :owner_id
                  AND p.is_deleted = 0
                  AND p.is_hidden = 0
                  AND p.vault_id IS NULL
                GROUP BY pt.tag_name
            """),
            {"owner_id": str(owner_id)},
        ).all()
    else:
        tag_counts = db.query(
            PhotoTag.tag_name, func.count(PhotoTagRelation.id)
        ).join(PhotoTagRelation, PhotoTagRelation.tag_id == PhotoTag.id).join(
            Photo, Photo.id == PhotoTagRelation.photo_id
        ).filter(
            Photo.owner_id == owner_id, Photo.is_deleted.is_(False), visible_photo(),
            PhotoTagRelation.is_deleted.is_(False), PhotoTag.is_deleted.is_(False),
            PhotoTag.tag_name.in_(['风景', '美食']),
        ).group_by(PhotoTag.tag_name).all()
    tag_count_map = dict(tag_counts)
    scenery_count = int(tag_count_map.get('风景', 0) or 0)
    food_count = int(tag_count_map.get('美食', 0) or 0)

    content_stats = DashboardContentStats(
        photos=photos_detail,
        videos=videos_detail,
        scenery_count=scenery_count,
        food_count=food_count
    )

    # 4. Time Stats: compute both year_stats and monthly_peak in 1 covering-index pass on real sessions.
    if is_real_session:
        p_tbl = Photo.__table__.c
        ym_stmt = (
            select(
                func.extract('year', p_tbl.photo_time).label('year'),
                func.extract('month', p_tbl.photo_time).label('month'),
                func.count(p_tbl.id).label('count'),
            )
            .where(p_tbl.owner_id == owner_id)
            .group_by(
                func.extract('year', p_tbl.photo_time),
                func.extract('month', p_tbl.photo_time),
            )
        )
        if db.info.get("public_gallery_read"):
            ym_stmt = ym_stmt.where(p_tbl.is_deleted == false(), covering_visible_photo(p_tbl))
        elif db.info.get("public_gallery"):
            ym_stmt = ym_stmt.where(p_tbl.vault_id.is_(None))
        ym_rows = db.execute(ym_stmt).all()

        year_totals: dict[int, int] = {}
        null_year_count = 0
        best_month = None
        for y_val, m_val, cnt_val in ym_rows:
            cnt_int = int(cnt_val or 0)
            if y_val is None:
                null_year_count += cnt_int
            else:
                yi = int(y_val)
                year_totals[yi] = year_totals.get(yi, 0) + cnt_int
                if m_val is not None:
                    cand = (cnt_int, yi, int(m_val))
                    if best_month is None or cand[0] > best_month[0]:
                        best_month = cand

        year_stats = [(y, c) for y, c in sorted(year_totals.items(), key=lambda kv: -kv[0])]
        if null_year_count:
            year_stats.append((None, null_year_count))
        month_stats = (
            type("_M", (), {"year": best_month[1], "month": best_month[2], "count": best_month[0]})()
            if best_month is not None else None
        )
    else:
        year_stats = db.query(
            func.extract('year', Photo.photo_time).label('year'),
            func.count(Photo.id).label('count')
        ).filter(Photo.owner_id == owner_id)\
        .group_by(func.extract('year', Photo.photo_time))\
        .order_by(desc('year')).all()

        month_stats = db.query(
            func.extract('year', Photo.photo_time).label('year'),
            func.extract('month', Photo.photo_time).label('month'),
            func.count(Photo.id).label('count')
        ).filter(Photo.owner_id == owner_id)\
        .group_by(
            func.extract('year', Photo.photo_time),
            func.extract('month', Photo.photo_time)
        ).order_by(desc('count')).first()

    chart_data = []
    colors = ['#4A90E2', '#67C23A', '#909399', '#E6A23C', '#F56C6C']

    total_for_chart = sum([item[1] for item in year_stats]) if year_stats else 0
    current_year = datetime.now().year
    current_year_percentage = 0

    for i, (year, count) in enumerate(year_stats):
        if year is None: continue
        percentage = round((count / total_for_chart) * 100, 1) if total_for_chart > 0 else 0
        if int(year) == current_year:
            current_year_percentage = int(percentage)

        chart_data.append(DashboardTimeChartItem(
            year=int(year),
            count=count,
            percentage=percentage,
            color=colors[i % len(colors)]
        ))

    if month_stats and month_stats.year is not None and month_stats.month is not None:
        m_year = int(month_stats.year)
        m_month = int(month_stats.month)
        m_count = month_stats.count
        monthly_peak = f"{m_year}年{m_month}月拍摄最多：{m_count}张"
    else:
        monthly_peak = "暂无数据"

    time_stats = DashboardTime(
        current_year_percentage=current_year_percentage,
        chart_data=chart_data,
        monthly_peak=monthly_peak
    )

    return DashboardResponse(
        card=card,
        face=face_stats,
        content=content_stats,
        time=time_stats
    )

def get_heatmap_stats(db: Session, owner_id: UUID, year: int | None = None) -> HeatmapResponse:
    today = datetime.now().date()
    date_expr = date_only(db, Photo.photo_time)
    query = db.query(
        date_expr.label('photo_date'),
        func.count(Photo.id).label('count')
    ).filter(Photo.owner_id == owner_id, Photo.photo_time != None)
    
    if year:
        # filter by specific year
        start_date = date(year, 1, 1)
        end_date = date(year, 12, 31)
        query = query.filter(
            Photo.photo_time >= datetime.combine(start_date, datetime.min.time()), 
            Photo.photo_time <= datetime.combine(end_date, datetime.max.time())
        )
    else:
        # past 365 days
        start_date = today - timedelta(days=364)
        end_date = today
        query = query.filter(
            Photo.photo_time >= datetime.combine(start_date, datetime.min.time()), 
            Photo.photo_time <= datetime.combine(end_date, datetime.max.time())
        )
        
    query = query.group_by(date_expr).order_by(date_expr)
    results = query.all()
    
    total_photos = 0
    total_days = len(results)
    data = []
    
    max_consecutive_days = 0
    current_consecutive = 0
    prev_date = None
    
    for r in results:
        photo_date = as_date(r.photo_date)
        total_photos += r.count
        data.append(HeatmapItem(date=photo_date.isoformat(), count=r.count))
        
        if prev_date and (photo_date - prev_date).days == 1:
            current_consecutive += 1
        else:
            current_consecutive = 1
            
        max_consecutive_days = max(max_consecutive_days, current_consecutive)
        prev_date = photo_date
        
    # Find available years
    years_query = db.query(
        func.extract('year', Photo.photo_time).label('year')
    ).filter(Photo.owner_id == owner_id, Photo.photo_time != None)\
    .group_by(func.extract('year', Photo.photo_time))\
    .order_by(desc('year')).all()
    
    available_years = [int(y.year) for y in years_query if y.year]
    
    return HeatmapResponse(
        total_photos=total_photos,
        total_days=total_days,
        max_consecutive_days=max_consecutive_days,
        data=data,
        available_years=available_years
    )


def get_emotion_calendar_stats(db: Session, owner_id: UUID, year: int | None = None) -> EmotionCalendarResponse:
    """Get emotion calendar data - per-day dominant colors and emotion hints."""
    from types import SimpleNamespace
    from sqlalchemy import false, select
    from app.crud.photo_visibility import covering_visible_photo
    from app.db.models.photo_color import PhotoColor
    from app.db.models.tag import PhotoTag, PhotoTagRelation
    from app.db.sql import is_sqlite_session

    today = datetime.now().date()

    # Date range filter
    if year:
        start_date = date(year, 1, 1)
        end_date = date(year, 12, 31)
    else:
        start_date = today - timedelta(days=364)
        end_date = today

    start_dt = datetime.combine(start_date, datetime.min.time())
    end_dt = datetime.combine(end_date, datetime.max.time())
    time_filter = (
        Photo.photo_time >= start_dt,
        Photo.photo_time <= end_dt,
    )

    if isinstance(db, Session):
        from sqlalchemy import Text, cast

        # Fast two-phase path for both SQLite and PostgreSQL:
        # 1) Single narrow projection over photos LEFT JOIN photo_colors WITHOUT decoding 44k dominant_colors JSON arrays.
        # 2) Pick the <=365 daily winning photo IDs (plus any legacy muted rows needing palette reclassification),
        #    and load dominant_colors JSON ONLY for those IDs.
        # 3) Aggregate YOLO category tags per day in SQL instead of transferring 30k+ tag rows into Python.
        sqlite = is_sqlite_session(db)
        p_table = Photo.__table__
        pc_table = PhotoColor.__table__
        p_tbl = p_table.c
        pc_tbl = pc_table.c
        public_pred = covering_visible_photo(p_tbl) if sqlite else visible_photo(p_tbl)
        vis_clause = (
            public_pred
            if db.info.get("public_gallery_read", True)
            else (p_tbl.vault_id.is_(None) if db.info.get("public_gallery") else True)
        )
        day_str_expr = (
            func.substr(p_tbl.photo_time, 1, 10)
            if sqlite
            else func.to_char(p_tbl.photo_time, "YYYY-MM-DD")
        )
        palette_len_expr = (
            func.length(pc_tbl.dominant_colors)
            if sqlite
            else func.length(cast(pc_tbl.dominant_colors, Text))
        )

        photo_by_date: dict[str, list] = {}
        photo_meta: dict[str, tuple] = {}
        date_counts_map: dict[str, int] = {}
        color_map: dict[str, Any] = {}
        legacy_muted_ids: list = []
        reanalysis_remaining = 0

        try:
            joined_stmt = (
                select(
                    day_str_expr.label("photo_date"),
                    p_tbl.id.label("photo_id"),
                    p_tbl.photo_time.label("shot_time"),
                    p_tbl.image_type.label("image_type"),
                    pc_tbl.photo_id.label("pc_photo_id"),
                    pc_tbl.emotion_hint.label("emotion_hint"),
                    pc_tbl.brightness.label("brightness"),
                    pc_tbl.saturation.label("saturation"),
                    pc_tbl.analysis_version.label("analysis_version"),
                    palette_len_expr.label("palette_len"),
                )
                .select_from(p_table.outerjoin(pc_table, pc_tbl.photo_id == p_tbl.id))
                .where(
                    p_tbl.owner_id == owner_id,
                    p_tbl.is_deleted == false(),
                    vis_clause,
                    p_tbl.photo_time.isnot(None),
                    p_tbl.photo_time >= start_dt,
                    p_tbl.photo_time <= end_dt,
                )
            )
            rows = db.execute(joined_stmt).all()
        except Exception as e:
            db.rollback()
            import logging
            logging.getLogger(__name__).warning(f"PhotoColor joined query failed: {e}")
            rows = [
                (*r, None, None, None, None, None, 0)
                for r in db.execute(
                    select(
                        day_str_expr.label("photo_date"),
                        p_tbl.id.label("photo_id"),
                        p_tbl.photo_time.label("shot_time"),
                        p_tbl.image_type.label("image_type"),
                    ).where(
                        p_tbl.owner_id == owner_id,
                        p_tbl.is_deleted == false(),
                        vis_clause,
                        p_tbl.photo_time.isnot(None),
                        p_tbl.photo_time >= start_dt,
                        p_tbl.photo_time <= end_dt,
                    )
                ).all()
            ]

        for d_str, pid, shot_time, img_type, pc_pid, hint, bright, sat, ver, pal_len in rows:
            if not d_str:
                continue
            date_counts_map[d_str] = date_counts_map.get(d_str, 0) + 1
            photo_by_date.setdefault(d_str, []).append(pid)
            pid_str = str(pid)
            photo_meta[pid_str] = (shot_time, img_type)
            if pc_pid is not None:
                ver_int = 1 if ver is None else int(ver)
                if ver_int < CURRENT_COLOR_ANALYSIS_VERSION:
                    reanalysis_remaining += 1
                if pal_len and pal_len > 2:
                    # Placeholder non-empty palette until winning photo IDs are resolved.
                    stub = SimpleNamespace(
                        photo_id=pid,
                        dominant_colors=_PALETTE_STUB,
                        emotion_hint=hint,
                        brightness=bright,
                        saturation=sat,
                        analysis_version=ver_int,
                    )
                    color_map[pid_str] = stub
                    if hint == "muted" and ver_int < CURRENT_COLOR_ANALYSIS_VERSION:
                        legacy_muted_ids.append(pid)

        if legacy_muted_ids:
            for chunk_start in range(0, len(legacy_muted_ids), 500):
                chunk = legacy_muted_ids[chunk_start:chunk_start + 500]
                for pid, dom in db.execute(
                    select(pc_tbl.photo_id, pc_tbl.dominant_colors).where(pc_tbl.photo_id.in_(chunk))
                ).all():
                    stub = color_map.get(str(pid))
                    if stub is not None:
                        stub.dominant_colors = dom

        # Pre-select winning photo per day using lightweight stub, then load actual dominant_colors for <=366 winners.
        sorted_dates = sorted(date_counts_map.keys())
        day_winners: dict[str, tuple] = {}
        winner_ids: list = []
        for d_str in sorted_dates:
            winner = _select_day_winner_entry(photo_by_date.get(d_str, []), color_map, photo_meta)
            if winner is not None:
                day_winners[d_str] = winner
                if winner[1].dominant_colors is _PALETTE_STUB:
                    winner_ids.append(winner[0])

        if winner_ids:
            for chunk_start in range(0, len(winner_ids), 500):
                chunk = winner_ids[chunk_start:chunk_start + 500]
                for pid, dom in db.execute(
                    select(pc_tbl.photo_id, pc_tbl.dominant_colors).where(pc_tbl.photo_id.in_(chunk))
                ).all():
                    stub = color_map.get(str(pid))
                    if stub is not None:
                        stub.dominant_colors = dom

        day_categories: dict[str, list[str]] = {}
        if rows:
            try:
                pt_table = PhotoTag.__table__
                ptr_table = PhotoTagRelation.__table__
                pt_tbl = pt_table.c
                ptr_tbl = ptr_table.c
                tag_stmt = (
                    select(
                        day_str_expr.label("photo_date"),
                        pt_tbl.tag_name,
                        func.count().label("cnt"),
                    )
                    .select_from(
                        p_table.join(ptr_table, ptr_tbl.photo_id == p_tbl.id)
                        .join(pt_table, pt_tbl.id == ptr_tbl.tag_id)
                    )
                    .where(
                        p_tbl.owner_id == owner_id,
                        p_tbl.is_deleted == false(),
                        vis_clause,
                        p_tbl.photo_time.isnot(None),
                        p_tbl.photo_time >= start_dt,
                        p_tbl.photo_time <= end_dt,
                        ptr_tbl.is_deleted == false(),
                        pt_tbl.is_deleted == false(),
                        pt_tbl.type == "yolo",
                    )
                    .group_by(day_str_expr, pt_tbl.tag_name)
                )
                for d_str, t_name, _ in db.execute(tag_stmt).all():
                    if d_str and t_name:
                        cats = day_categories.setdefault(d_str, [])
                        if len(cats) < 3:
                            cats.append(t_name)
            except Exception as e:
                db.rollback()
                import logging
                logging.getLogger(__name__).warning(f"Tag query failed: {e}")

        total_photos = 0
        data = []
        for d_str in sorted_dates:
            cnt = date_counts_map[d_str]
            total_photos += cnt
            dominant_color = None
            avg_brightness = None
            avg_saturation = None
            emotion_hint = None
            winner = day_winners.get(d_str)
            if winner is not None and winner[1].dominant_colors and winner[1].dominant_colors is not _PALETTE_STUB:
                dominant_color, emotion_hint, avg_brightness, avg_saturation = _finalize_winner_color(winner)
            data.append(
                EmotionCalendarItem(
                    date=d_str,
                    photo_count=cnt,
                    dominant_color=dominant_color,
                    brightness=avg_brightness,
                    saturation=avg_saturation,
                    top_categories=day_categories.get(d_str, []),
                    emotion_hint=emotion_hint,
                )
            )

        years_rows = db.execute(
            select(func.distinct(func.extract("year", p_tbl.photo_time)))
            .where(
                p_tbl.owner_id == owner_id,
                p_tbl.is_deleted == false(),
                vis_clause,
                p_tbl.photo_time.isnot(None),
            )
            .order_by(desc(func.extract("year", p_tbl.photo_time)))
        ).all()
        available_years = [int(y) for (y,) in years_rows if y]

        return EmotionCalendarResponse(
            total_photos=total_photos,
            total_days=len(sorted_dates),
            data=data,
            available_years=available_years,
            reanalysis_remaining=reanalysis_remaining,
        )

    date_expr = date_only(db, Photo.photo_time)

    # 1. Per-day photo counts
    date_counts = db.query(
        date_expr.label('photo_date'),
        func.count(Photo.id).label('count'),
    ).filter(Photo.owner_id == owner_id, Photo.is_deleted == False, visible_photo(), Photo.photo_time != None, *time_filter) \
        .group_by(date_expr).order_by(date_expr).all()

    # 2. Photo IDs per date
    photo_date_rows = db.query(
        date_expr.label('photo_date'),
        Photo.id.label('photo_id'),
        Photo.photo_time.label('shot_time'),
        Photo.image_type.label('image_type'),
    ).filter(Photo.owner_id == owner_id, Photo.is_deleted == False, visible_photo(), Photo.photo_time != None, *time_filter).all()

    photo_by_date: dict = {}
    photo_meta: dict = {}
    for row in photo_date_rows:
        d = as_date_string(row.photo_date)
        photo_by_date.setdefault(d, []).append(row.photo_id)
        photo_meta[str(row.photo_id)] = (getattr(row, 'shot_time', None), getattr(row, 'image_type', None))

    all_photo_ids = [pid for ids in photo_by_date.values() for pid in ids]

    # 3. Fetch PhotoColor records in a single JOIN query (avoids 90+ chunked IN queries)
    color_map: dict = {}  # photo_id -> PhotoColor
    if all_photo_ids:
        try:
            if isinstance(db, Session):
                colors = (
                    db.query(PhotoColor)
                    .join(Photo, Photo.id == PhotoColor.photo_id)
                    .filter(
                        Photo.owner_id == owner_id,
                        Photo.is_deleted == False,
                        visible_photo(),
                        Photo.photo_time != None,
                        *time_filter,
                    )
                    .all()
                )
                for c in colors:
                    color_map[str(c.photo_id)] = c
            else:
                chunk_size = 500
                for i in range(0, len(all_photo_ids), chunk_size):
                    chunk = all_photo_ids[i:i + chunk_size]
                    colors = db.query(PhotoColor).filter(PhotoColor.photo_id.in_(chunk)).all()
                    for c in colors:
                        color_map[str(c.photo_id)] = c
        except Exception as e:
            db.rollback()
            import logging
            logging.getLogger(__name__).warning(f"PhotoColor query failed (table may not exist yet): {e}")
            color_map = {}

    # 4. Fetch classification tags in a single JOIN query (PhotoTagRelation -> PhotoTag -> Photo)
    tag_map: dict = {}  # photo_id -> list of tag_name
    if all_photo_ids:
        try:
            tag_rows = (
                db.query(
                    PhotoTagRelation.photo_id,
                    PhotoTag.tag_name,
                )
                .join(PhotoTag, PhotoTagRelation.tag_id == PhotoTag.id)
                .join(Photo, Photo.id == PhotoTagRelation.photo_id)
                .filter(
                    Photo.owner_id == owner_id,
                    Photo.is_deleted == False,
                    visible_photo(),
                    Photo.photo_time != None,
                    *time_filter,
                    PhotoTag.type == 'yolo',
                )
                .all()
            )
            for row in tag_rows:
                pid_str = str(row.photo_id)
                tag_map.setdefault(pid_str, []).append(row.tag_name)
        except Exception as e:
            db.rollback()
            import logging
            logging.getLogger(__name__).warning(f"Tag query failed: {e}")
            tag_map = {}

    # 5. Aggregate per-day
    total_photos = 0
    data = []

    for r in date_counts:
        total_photos += r.count
        date_str = as_date_string(r.photo_date)
        photo_ids = photo_by_date.get(date_str, [])

        dominant_color = None
        avg_brightness = None
        avg_saturation = None
        emotion_hint = None
        all_categories: list = []

        representative = _representative_day_color(photo_ids, color_map, photo_meta)
        if representative:
            dominant_color, emotion_hint, avg_brightness, avg_saturation = representative

        # Collect classification tags from JOIN (not stored in PhotoColor)
        for pid in photo_ids:
            tags = tag_map.get(str(pid), [])
            all_categories.extend(tags)
        unique_cats = list(dict.fromkeys(all_categories))[:3]

        data.append(EmotionCalendarItem(
            date=date_str,
            photo_count=r.count,
            dominant_color=dominant_color,
            brightness=avg_brightness,
            saturation=avg_saturation,
            top_categories=unique_cats,
            emotion_hint=emotion_hint,
        ))

    # Available years
    years_query = db.query(
        func.extract('year', Photo.photo_time).label('year')
    ).filter(Photo.owner_id == owner_id, Photo.is_deleted == False, visible_photo(), Photo.photo_time != None) \
        .group_by(func.extract('year', Photo.photo_time)) \
        .order_by(desc('year')).all()

    available_years = [int(y.year) for y in years_query if y.year]

    return EmotionCalendarResponse(
        total_photos=total_photos,
        total_days=len(date_counts),
        data=data,
        available_years=available_years,
        reanalysis_remaining=sum(
            getattr(color, 'analysis_version', 1) < CURRENT_COLOR_ANALYSIS_VERSION
            for color in color_map.values()
        ),
    )


"""Regression tests for SQLite P0/P1/P2 query optimizations and dialect compatibility."""

from datetime import datetime
from uuid import uuid4

import pytest
from sqlalchemy import event

import app.db.session  # noqa: F401 - ensures do_orm_execute visibility hook is active
from app.api.storage import get_storage_recoverable_stats, get_time_distribution
from app.crud import album as crud_album
from app.crud import dashboard as crud_dashboard
from app.crud import photo as crud_photo
from app.db.models.cluster import ImageCluster, PhotoCluster
from app.db.models.image_description import ImageDescription
from app.db.models.photo import FileType, ImageType, Photo
from app.db.models.photo_metadata import PhotoExif, PhotoMetadata
from app.db.models.privacy_vault import PrivacyVault
from app.db.models.tag import PhotoTag, PhotoTagRelation
from app.db.models.user import User
from app.dependencies import BaseResponse
from app.schemas.metadata import PhotoDetail
from railway.schemas import TrainOperationPlanListResponse

pytestmark = [pytest.mark.smoke, pytest.mark.module_photo]


def test_storage_time_distribution_works_on_sqlite(face_sqlite_session):
    db = face_sqlite_session
    user = User(id=uuid4(), username="sqlite-time-dist", hashed_password="x")
    db.add(user)
    db.add_all(
        [
            Photo(
                id=uuid4(),
                owner_id=user.id,
                filename="a.jpg",
                file_path="/a.jpg",
                file_type=FileType.image,
                size=100,
                photo_time=datetime(2025, 5, 10, 12, 0, 0),
                is_deleted=False,
            ),
            Photo(
                id=uuid4(),
                owner_id=user.id,
                filename="b.mp4",
                file_path="/b.mp4",
                file_type=FileType.video,
                size=300,
                photo_time=datetime(2025, 5, 11, 8, 30, 0),
                is_deleted=False,
            ),
        ]
    )
    db.commit()

    month_resp = get_time_distribution(
        group_by="month", start_date=None, end_date=None, db=db, current_user=user
    )
    assert month_resp.data == [
        {"name": "2025-05", "size": 400, "count": 2}
    ]

    year_resp = get_time_distribution(
        group_by="year", start_date=None, end_date=None, db=db, current_user=user
    )
    assert year_resp.data == [
        {"name": "2025", "size": 400, "count": 2}
    ]

    day_resp = get_time_distribution(
        group_by="day", start_date=None, end_date=None, db=db, current_user=user
    )
    assert sorted(row["name"] for row in day_resp.data) == ["2025-05-10", "2025-05-11"]


def test_storage_recoverable_stats_avoids_cluster_n_plus_one(face_sqlite_session):
    db = face_sqlite_session
    user = User(id=uuid4(), username="sqlite-recoverable", hashed_password="x")
    db.add(user)
    db.flush()

    for idx in range(5):
        p1 = Photo(
            id=uuid4(),
            owner_id=user.id,
            filename=f"c{idx}_1.jpg",
            file_path=f"/c{idx}_1.jpg",
            file_type=FileType.image,
            image_type=ImageType.SCREENSHOT if idx == 0 else ImageType.CAMERA,
            size=1000 + idx * 100,
            is_deleted=False,
        )
        p2 = Photo(
            id=uuid4(),
            owner_id=user.id,
            filename=f"c{idx}_2.jpg",
            file_path=f"/c{idx}_2.jpg",
            file_type=FileType.image,
            size=500,
            is_deleted=False,
        )
        cluster = ImageCluster(cluster_type="SIMILARITY")
        db.add_all([p1, p2, cluster])
        db.flush()
        db.add_all(
            [
                PhotoCluster(cluster_id=cluster.cluster_id, photo_id=p1.id),
                PhotoCluster(cluster_id=cluster.cluster_id, photo_id=p2.id),
            ]
        )
    db.commit()

    statements = []

    def _before_cursor_execute(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    engine = db.get_bind()
    event.listen(engine, "before_cursor_execute", _before_cursor_execute)
    try:
        resp = get_storage_recoverable_stats(db=db, current_user=user)
    finally:
        event.remove(engine, "before_cursor_execute", _before_cursor_execute)

    assert resp.data["similar"] == {"size": 2500, "count": 5}
    assert resp.data["screenshot"] == {"size": 1000, "count": 1}
    assert len(statements) <= 4


def test_railway_operation_plans_list_response_serializes():
    payload = BaseResponse.success(
        data=TrainOperationPlanListResponse(
            total=1,
            page=1,
            page_size=20,
            total_page=1,
            list=[
                {
                    "operation_id": 1,
                    "train_no": "24000000G100",
                    "start_date": "2026-01-01",
                    "end_date": None,
                    "run_rule": 0,
                    "custom_run_days": None,
                    "station_num": 5,
                    "total_mileage": 1318.0,
                    "total_running_time": 270,
                    "status": 1,
                }
            ],
        )
    )
    dumped = payload.model_dump(mode="json")
    assert dumped["code"] == 0
    assert dumped["data"]["list"][0]["train_no"] == "24000000G100"


def test_photos_eager_detail_prevents_lazy_n_plus_one(face_sqlite_session):
    import json

    db = face_sqlite_session
    user = User(id=uuid4(), username="sqlite-detail", hashed_password="x")
    db.add(user)
    db.flush()

    for idx in range(4):
        photo = Photo(
            id=uuid4(),
            owner_id=user.id,
            filename=f"d{idx}.jpg",
            file_path=f"/d{idx}.jpg",
            file_type=FileType.image,
            size=1024,
            photo_time=datetime(2026, 1, idx + 1),
            is_deleted=False,
        )
        db.add(photo)
        db.flush()
        db.add(PhotoMetadata(photo_id=photo.id, make="Canon", model="R5", city="北京"))
        db.add(PhotoExif(photo_id=photo.id, exif_info=json.dumps({"ISO": 100 + idx})))
        db.add(ImageDescription(photo_id=photo.id, description=f"desc-{idx}"))
    db.commit()
    db.expire_all()

    photos = crud_photo.get_all_photos(db, user_id=user.id, limit=10, eager_detail=True)
    assert len(photos) == 4

    lazy_statements = []

    def _before_cursor_execute(conn, cursor, statement, parameters, context, executemany):
        lazy_statements.append(statement)

    engine = db.get_bind()
    event.listen(engine, "before_cursor_execute", _before_cursor_execute)
    try:
        serialized = [PhotoDetail.model_validate(p) for p in photos]
    finally:
        event.remove(engine, "before_cursor_execute", _before_cursor_execute)

    assert len(serialized) == 4
    assert all(
        item.metadata_info is not None and json.loads(item.metadata_info.exif_info) == {"ISO": 103 - i}
        for i, item in enumerate(serialized)
    )
    assert lazy_statements == []


def test_covering_visibility_paths_exclude_hidden_and_vault_photos(face_sqlite_session):
    db = face_sqlite_session
    db.info["public_gallery"] = True
    db.info["public_gallery_read"] = True
    event.listen(db, "do_orm_execute", app.db.session._exclude_private_gallery_rows)
    user = User(id=uuid4(), username="sqlite-vis", hashed_password="x")
    db.add(user)
    db.flush()
    vault = PrivacyVault(id=uuid4(), owner_id=user.id, password_hash="hash")
    tag = PhotoTag(owner_id=user.id, tag_name="风景", type="clip")
    db.add_all([vault, tag])
    db.flush()

    visible = Photo(
        id=uuid4(),
        owner_id=user.id,
        filename="vis.jpg",
        file_path="/vis.jpg",
        file_type=FileType.image,
        photo_time=datetime(2025, 7, 1, 10, 0, 0),
        is_deleted=False,
        is_hidden=False,
    )
    hidden = Photo(
        id=uuid4(),
        owner_id=user.id,
        filename="hid.jpg",
        file_path="/hid.jpg",
        file_type=FileType.image,
        photo_time=datetime(2024, 6, 1, 10, 0, 0),
        is_deleted=False,
        is_hidden=True,
    )
    vaulted = Photo(
        id=uuid4(),
        owner_id=user.id,
        filename="vlt.jpg",
        file_path="/vlt.jpg",
        file_type=FileType.image,
        photo_time=datetime(2023, 3, 1, 10, 0, 0),
        is_deleted=False,
        is_hidden=False,
        vault_id=vault.id,
    )
    db.add_all([visible, hidden, vaulted])
    db.flush()
    for p, city in [(visible, "杭州"), (hidden, "上海"), (vaulted, "深圳")]:
        db.add(PhotoMetadata(photo_id=p.id, city=city, make="Sony", model="A7C"))
        db.add(PhotoTagRelation(photo_id=p.id, tag_id=tag.id, is_deleted=False))
    db.commit()

    dash = crud_dashboard.get_dashboard_stats(db, owner_id=user.id)
    assert dash.card.total_media == 1
    assert [item.year for item in dash.time.chart_data] == [2025]
    assert dash.content.scenery_count == 1

    filters = crud_photo.get_filter_options(db, user_id=user.id)
    assert filters["years"] == [2025]
    assert filters["cities"] == ["杭州"]

    timeline = crud_photo.get_timeline_stats(db, user_id=user.id)
    assert timeline["timeline"] == [{"year": 2025, "month": 7, "day": 1, "count": 1}]

    smart = crud_album.get_smart_album_overview(db, owner_id=user.id)
    assert smart.classification.item_count == 1
    assert smart.classification.photo_count == 1

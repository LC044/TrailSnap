"""章节预览的单次遍历采样池语义（REQ-304 的 preview 单遍扫描分支）。

覆盖 chapter.preview 新增的 Session 分支：
  1. 有相机照片时只用相机照片做预览采样；
  2. 没有相机照片时退回「非截图」照片；
  3. 全部是截图时退回全部照片（不能返回空预览）；
  4. 采样最多 8 张且按时间顺序展开；
  5. cover_options 的 total 与分页参数无关。
"""

from datetime import date, datetime
from uuid import uuid4

import pytest

from app.db.models.photo import FileType, ImageType, Photo
from app.db.models.user import User
from app.service import chapter

pytestmark = [pytest.mark.smoke, pytest.mark.module_album]


def _user(db, name):
    row = User(id=uuid4(), username=name, hashed_password="x")
    db.add(row)
    db.commit()
    return row


def _photo(db, owner, when, number, image_type=None):
    row = Photo(
        id=uuid4(),
        owner_id=owner.id,
        filename=f"chapter-pool-{number}.jpg",
        file_path=f"/photos/chapter-pool-{number}.jpg",
        file_type=FileType.image,
        photo_time=when,
        upload_time=when,
        image_type=image_type,
        is_deleted=False,
    )
    db.add(row)
    db.flush()
    return row


def test_preview_prefers_camera_photos_over_screenshots(face_sqlite_session):
    db = face_sqlite_session
    owner = _user(db, "chapter-pool-camera")
    cameras = [_photo(db, owner, datetime(2024, 3, 1, 8, index), index, ImageType.CAMERA)
               for index in range(3)]
    shots = [_photo(db, owner, datetime(2024, 3, 2, 8, index), 10 + index, ImageType.SCREENSHOT)
             for index in range(2)]
    db.commit()

    result = chapter.preview(db, owner.id, date(2024, 3, 1), date(2024, 3, 31))

    assert result["photo_count"] == 5
    assert result["preview_photo_ids"]
    camera_ids = {str(item.id) for item in cameras}
    assert set(result["preview_photo_ids"]) <= camera_ids
    assert not (set(result["preview_photo_ids"]) & {str(item.id) for item in shots})
    assert result["month_counts"] == [{"month": "2024-03", "count": 5}]


def test_preview_falls_back_to_non_screenshot_photos(face_sqlite_session):
    db = face_sqlite_session
    owner = _user(db, "chapter-pool-other")
    others = [_photo(db, owner, datetime(2024, 4, index + 1, 9), index, ImageType.OTHER)
              for index in range(3)]
    shot = _photo(db, owner, datetime(2024, 4, 9, 9), 99, ImageType.SCREENSHOT)
    db.commit()

    result = chapter.preview(db, owner.id, date(2024, 4, 1), date(2024, 4, 30))

    assert result["photo_count"] == 4
    assert result["preview_photo_ids"]
    assert set(result["preview_photo_ids"]) <= {str(item.id) for item in others}
    assert str(shot.id) not in result["preview_photo_ids"]


def test_preview_falls_back_to_all_photos_when_only_screenshots_exist(face_sqlite_session):
    db = face_sqlite_session
    owner = _user(db, "chapter-pool-screenshot-only")
    shots = [_photo(db, owner, datetime(2024, 5, 1, 10, index), index, ImageType.SCREENSHOT)
             for index in range(4)]
    db.commit()

    result = chapter.preview(db, owner.id, date(2024, 5, 1), date(2024, 5, 31))

    assert result["photo_count"] == 4
    assert result["preview_photo_ids"]
    assert set(result["preview_photo_ids"]) <= {str(item.id) for item in shots}


def test_preview_spreads_at_most_eight_samples_in_chronological_order(face_sqlite_session):
    db = face_sqlite_session
    owner = _user(db, "chapter-pool-spread")
    cameras = [_photo(db, owner, datetime(2024, 6, 1, 0, index), index, ImageType.CAMERA)
               for index in range(20)]
    db.commit()

    result = chapter.preview(db, owner.id, date(2024, 6, 1), date(2024, 6, 30))

    assert result["photo_count"] == 20
    assert len(result["preview_photo_ids"]) == 8
    order = {str(item.id): index for index, item in enumerate(cameras)}
    positions = [order[photo_id] for photo_id in result["preview_photo_ids"]]
    assert positions == sorted(positions)
    assert positions[0] == 0 and positions[-1] == 19


def test_cover_options_total_is_independent_of_paging(face_sqlite_session):
    db = face_sqlite_session
    owner = _user(db, "chapter-pool-cover")
    for index in range(5):
        _photo(db, owner, datetime(2024, 7, 1, 12, index), index, ImageType.CAMERA)
    db.commit()

    first_page = chapter.cover_options(db, owner.id, date(2024, 7, 1), date(2024, 7, 31), 0, 2)
    later_page = chapter.cover_options(db, owner.id, date(2024, 7, 1), date(2024, 7, 31), 2, 2)

    assert first_page["total"] == 5
    assert later_page["total"] == 5
    assert len(first_page["items"]) == 2
    assert len(later_page["items"]) == 2
    assert {item["id"] for item in first_page["items"]}.isdisjoint({item["id"] for item in later_page["items"]})

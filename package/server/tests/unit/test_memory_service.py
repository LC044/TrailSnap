from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from app.db.models.memory import MemoryStatus
from app.db.models.photo import FileType, ImageType, Photo
from app.db.models.photo_metadata import PhotoMetadata
from app.db.models.user import User
from app.schemas.memory import MemoryCreate, MemorySplitPart, MemorySplitRequest, MemoryUpdate
from app.service import memory as memory_service


pytestmark = [pytest.mark.smoke, pytest.mark.module_album]


def _user(db, name="memory-owner"):
    user = User(id=uuid4(), username=name, hashed_password="x")
    db.add(user)
    db.commit()
    return user


def _photo(db, owner_id, captured_at, index, city="杭州"):
    photo = Photo(
        id=uuid4(), owner_id=owner_id, filename=f"memory-{index}.jpg",
        file_path=f"/photos/memory-{index}.jpg", file_type=FileType.image,
        photo_time=captured_at, upload_time=captured_at, size=100,
        width=1200, height=800, is_deleted=False,
    )
    db.add(photo)
    db.flush()
    db.add(PhotoMetadata(photo_id=photo.id, city=city, province="浙江省"))
    return photo


def test_manual_memory_create_is_confirmed_and_owner_scoped(face_sqlite_session):
    db = face_sqlite_session
    owner = _user(db)
    stranger = _user(db, "memory-stranger")
    photos = [_photo(db, owner.id, datetime(2026, 10, 1, 9) + timedelta(hours=i), i) for i in range(3)]
    db.commit()

    row = memory_service.create(db, owner.id, MemoryCreate(
        title="第一次去杭州", story="沿着湖边慢慢走。",
        photo_ids=[photo.id for photo in photos], cover_photo_id=photos[1].id,
        place_names=["杭州", "西湖"],
    ))

    assert row.status == MemoryStatus.CONFIRMED
    assert row.title_source == "user"
    assert row.cover_photo_id == photos[1].id
    assert [item.name for item in row.places] == ["杭州", "西湖"]
    assert len(row.photo_links) == 3
    assert memory_service.get_owned(db, row.id, stranger.id) is None


def test_discovery_groups_continuous_photos_and_does_not_duplicate(face_sqlite_session):
    db = face_sqlite_session
    owner = _user(db)
    start = datetime(2026, 10, 1, 9)
    photos = [_photo(db, owner.id, start + timedelta(minutes=35 * i), i) for i in range(6)]
    _photo(db, owner.id, start + timedelta(days=3), 99, city="上海")
    db.commit()

    created = memory_service.discover(db, owner.id, min_photos=5)
    repeated = memory_service.discover(db, owner.id, min_photos=5)

    assert len(created) == 1
    assert repeated == []
    candidate = created[0]
    assert candidate.status == MemoryStatus.CANDIDATE
    assert len(candidate.photo_links) == len(photos)
    assert candidate.places[0].name == "杭州"
    assert {item.evidence_type for item in candidate.evidence} >= {"time", "place"}


def test_discovery_requires_location_and_excludes_screenshots(face_sqlite_session):
    db = face_sqlite_session
    owner = _user(db)
    start = datetime(2026, 11, 1, 9)
    located = [_photo(db, owner.id, start + timedelta(minutes=20 * i), i) for i in range(5)]
    for index in range(5, 11):
        _photo(db, owner.id, start + timedelta(minutes=20 * index), index, city=None)
    screenshot = _photo(db, owner.id, start + timedelta(minutes=10), 99)
    screenshot.image_type = ImageType.SCREENSHOT
    db.commit()

    created = memory_service.discover(db, owner.id, min_photos=5)

    assert len(created) == 1
    ids = {link.photo_id for link in created[0].photo_links}
    assert ids == {photo.id for photo in located}


def test_ai_story_normalization_removes_reasoning_and_limits_length():
    raw = "<think>内部推理不能展示</think>\n# 一段记忆\n" + ("这是可核实的记忆片段。" * 80)
    story = memory_service._normalize_ai_story(raw)
    assert "内部推理" not in story
    assert not story.startswith("#")
    assert 180 <= len(story) <= 420
    assert story.endswith("。")


@pytest.mark.asyncio
async def test_story_generation_rejects_duplicate_in_progress(face_sqlite_session):
    db = face_sqlite_session
    owner = _user(db)
    photo = _photo(db, owner.id, datetime(2026, 12, 1, 10), 1)
    db.commit()
    row = memory_service.create(db, owner.id, MemoryCreate(title="测试记忆", photo_ids=[photo.id]))
    row.story_generation_status = "generating"
    row.story_generation_started_at = datetime.now()
    db.commit()

    with pytest.raises(Exception) as exc_info:
        await memory_service.generate_story(db, row, owner.id, tone="温暖")

    assert getattr(exc_info.value, "status_code", None) == 409
    data = memory_service.serialize(db, row)
    assert data["story_generation_status"] == "generating"


def test_ignore_then_restore_preserves_candidate_fingerprint(face_sqlite_session):
    db = face_sqlite_session
    owner = _user(db)
    start = datetime(2026, 8, 1, 10)
    for index in range(5):
        _photo(db, owner.id, start + timedelta(minutes=index * 20), index)
    db.commit()
    row = memory_service.discover(db, owner.id, min_photos=5)[0]
    fingerprint = row.candidate_fingerprint

    memory_service.change_status(db, row, MemoryStatus.IGNORED)
    assert memory_service.discover(db, owner.id, min_photos=5) == []
    memory_service.change_status(db, row, MemoryStatus.CANDIDATE)

    assert row.candidate_fingerprint == fingerprint
    assert row.status == MemoryStatus.CANDIDATE


def test_merge_and_split_keep_sources_for_audit(face_sqlite_session):
    db = face_sqlite_session
    owner = _user(db)
    photos = [_photo(db, owner.id, datetime(2026, 7, 1, 8) + timedelta(hours=i), i) for i in range(4)]
    db.commit()
    first = memory_service.create(db, owner.id, MemoryCreate(title="上午", photo_ids=[photos[0].id, photos[1].id]))
    second = memory_service.create(db, owner.id, MemoryCreate(title="下午", photo_ids=[photos[2].id, photos[3].id]))

    merged = memory_service.merge(db, owner.id, [first.id, second.id], title="完整的一天", story=None, cover_photo_id=None)

    assert merged.status == MemoryStatus.CONFIRMED
    assert len(merged.photo_links) == 4
    assert memory_service.get_owned(db, first.id, owner.id).status == MemoryStatus.SUPERSEDED
    assert memory_service.get_owned(db, second.id, owner.id).status == MemoryStatus.SUPERSEDED

    split = memory_service.split(db, owner.id, merged.id, MemorySplitRequest(parts=[
        MemorySplitPart(title="第一段", photo_ids=[photos[0].id, photos[1].id]),
        MemorySplitPart(title="第二段", photo_ids=[photos[2].id, photos[3].id]),
    ]))

    assert [len(item.photo_links) for item in split] == [2, 2]
    assert all(item.status == MemoryStatus.CONFIRMED for item in split)
    assert memory_service.get_owned(db, merged.id, owner.id).status == MemoryStatus.SUPERSEDED


def test_memory_update_preserves_local_dates_without_timezone_drift(face_sqlite_session):
    db = face_sqlite_session
    owner = _user(db, "memory-tz-owner")
    p1 = _photo(db, owner.id, datetime(2026, 5, 1, 2, 30), 1)
    p2 = _photo(db, owner.id, datetime(2026, 5, 2, 6, 15), 2)
    db.commit()

    row = memory_service.create(db, owner.id, MemoryCreate(
        title="五一出行",
        photo_ids=[p1.id, p2.id],
    ))
    assert row.start_time == datetime(2026, 5, 1, 2, 30)
    assert row.end_time == datetime(2026, 5, 2, 6, 15)

    # Editing non-date fields leaves timestamps completely untouched
    row = memory_service.update(db, row, owner.id, MemoryUpdate(title="五一杭州行", story="天气晴好"))
    assert row.start_time == datetime(2026, 5, 1, 2, 30)
    assert row.end_time == datetime(2026, 5, 2, 6, 15)

    # Explicit non-UTC offset preserves intended local calendar wall-clock time
    tz_cn = timezone(timedelta(hours=8))
    row = memory_service.update(
        db,
        row,
        owner.id,
        MemoryUpdate(
            start_time=datetime(2026, 5, 1, 0, 0, tzinfo=tz_cn),
            end_time=datetime(2026, 5, 2, 23, 59, 59, tzinfo=tz_cn),
        ),
    )
    assert row.start_time.tzinfo is None
    assert row.end_time.tzinfo is None
    assert row.start_time == datetime(2026, 5, 1, 0, 0)
    assert row.end_time == datetime(2026, 5, 2, 23, 59, 59)


def test_memory_update_syncs_photos_by_day_range_and_rotates_stale_cover(face_sqlite_session):
    db = face_sqlite_session
    owner = _user(db, "memory-sync-owner")
    stranger = _user(db, "memory-sync-stranger")

    day1_a = _photo(db, owner.id, datetime(2026, 5, 1, 9, 0), 1)
    day1_b = _photo(db, owner.id, datetime(2026, 5, 1, 18, 0), 2)
    day2_camera = _photo(db, owner.id, datetime(2026, 5, 2, 11, 20), 3, city=None)
    day2_screenshot = _photo(db, owner.id, datetime(2026, 5, 2, 12, 0), 4)
    day2_screenshot.image_type = ImageType.SCREENSHOT
    day3_late = _photo(db, owner.id, datetime(2026, 5, 3, 23, 40), 5)
    _photo(db, stranger.id, datetime(2026, 5, 2, 15, 0), 99)
    db.commit()

    row = memory_service.create(
        db,
        owner.id,
        MemoryCreate(
            title="五一第一天",
            photo_ids=[day1_a.id, day1_b.id],
            cover_photo_id=day1_a.id,
        ),
    )

    # Without sync_photos_by_time, changing dates keeps existing photo_links
    row = memory_service.update(
        db,
        row,
        owner.id,
        MemoryUpdate(
            start_time=datetime(2026, 5, 2, 0, 0),
            end_time=datetime(2026, 5, 3, 23, 59, 59),
            sync_photos_by_time=False,
        ),
    )
    assert {link.photo_id for link in row.photo_links} == {day1_a.id, day1_b.id}

    # With sync_photos_by_time=True (and unchanged old cover_photo_id passed along),
    # photos sync to May 2..3 (excluding screenshots and stranger photos) and cover auto-rotates
    row = memory_service.update(
        db,
        row,
        owner.id,
        MemoryUpdate(
            start_time=datetime(2026, 5, 2, 0, 0),
            end_time=datetime(2026, 5, 3, 23, 59, 59),
            sync_photos_by_time=True,
            cover_photo_id=day1_a.id,
        ),
    )
    synced_ids = [link.photo_id for link in sorted(row.photo_links, key=lambda l: l.sort_order)]
    assert synced_ids == [day2_camera.id, day3_late.id]
    assert row.cover_photo_id in {day2_camera.id, day3_late.id}

    # Empty date range rejects sync rather than leaving a 0-photo memory
    with pytest.raises(Exception) as exc_info:
        memory_service.update(
            db,
            row,
            owner.id,
            MemoryUpdate(
                start_time=datetime(2026, 5, 10, 0, 0),
                end_time=datetime(2026, 5, 11, 23, 59, 59),
                sync_photos_by_time=True,
            ),
        )
    assert getattr(exc_info.value, "status_code", None) == 400

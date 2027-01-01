"""Rebuild-metadata filters must scope the expansion to the requested photos only.

`RebuildMetadataStrategy` gained an optional `filter` payload (master #660 era,
"仅重建地址为空的照片元数据"). The empty-address filter has to keep photos whose
metadata row is missing, whose address is NULL, or whose address is blank, while
skipping photos that already carry an address.
"""

import asyncio
from types import SimpleNamespace

import pytest

from app.db.models.photo_metadata import PhotoMetadata
from app.service.tasks import metadata
from app.service.tasks.metadata import (
    METADATA_REBUILD_FILTER_ALL,
    METADATA_REBUILD_FILTER_EMPTY_ADDRESS,
    RebuildMetadataStrategy,
)
from test_basic_pipeline_performance import seed


def _run_rebuild(db, payload, owner_id):
    """Run the strategy against a recording worker and return the queued entries."""
    queued = []

    worker = SimpleNamespace(add_tasks=lambda _db, entries: queued.extend(entries))
    task = SimpleNamespace(owner_id=owner_id, payload=payload)
    result = asyncio.run(RebuildMetadataStrategy().process(worker, task, db))
    return result, queued


def _seed_photos_with_addresses(db):
    owner_id, photos = seed(db, count=4)
    without_metadata, address_none, address_blank, address_filled = photos

    db.add(PhotoMetadata(photo_id=address_none.id, address=None))
    db.add(PhotoMetadata(photo_id=address_blank.id, address='   '))
    db.add(PhotoMetadata(photo_id=address_filled.id, address='北京市朝阳区望京街道'))
    db.commit()

    return owner_id, {
        'without_metadata': without_metadata.id,
        'address_none': address_none.id,
        'address_blank': address_blank.id,
        'address_filled': address_filled.id,
    }


def test_rebuild_metadata_rejects_unknown_filter(face_sqlite_session):
    db = face_sqlite_session
    owner_id, _ = seed(db, count=1)

    with pytest.raises(ValueError) as excinfo:
        _run_rebuild(db, {'filter': 'only_with_address'}, owner_id)

    assert 'only_with_address' in str(excinfo.value)


def test_rebuild_metadata_without_payload_rebuilds_every_photo(face_sqlite_session):
    db = face_sqlite_session
    owner_id, ids = _seed_photos_with_addresses(db)

    result, queued = _run_rebuild(db, None, owner_id)

    assert result['generated_tasks'] == 4
    assert {entry['payload']['photo_id'] for entry in queued} == {
        str(pid) for pid in ids.values()
    }


def test_rebuild_metadata_all_filter_keeps_photos_with_address(face_sqlite_session):
    db = face_sqlite_session
    owner_id, ids = _seed_photos_with_addresses(db)

    result, queued = _run_rebuild(db, {'filter': METADATA_REBUILD_FILTER_ALL}, owner_id)

    assert result['generated_tasks'] == 4
    assert str(ids['address_filled']) in {entry['payload']['photo_id'] for entry in queued}


def test_rebuild_metadata_empty_address_filter_targets_only_empty_address_photos(face_sqlite_session):
    db = face_sqlite_session
    owner_id, ids = _seed_photos_with_addresses(db)

    result, queued = _run_rebuild(
        db, {'filter': METADATA_REBUILD_FILTER_EMPTY_ADDRESS}, owner_id
    )

    queued_ids = {entry['payload']['photo_id'] for entry in queued}
    assert result['generated_tasks'] == 3
    assert queued_ids == {
        str(ids['without_metadata']),
        str(ids['address_none']),
        str(ids['address_blank']),
    }
    assert str(ids['address_filled']) not in queued_ids


def test_rebuild_metadata_empty_address_filter_skips_other_owners(face_sqlite_session):
    db = face_sqlite_session
    owner_id, _ = seed(db, count=2)
    foreign_owner, _ = seed(db, count=1)

    result, queued = _run_rebuild(
        db, {'filter': METADATA_REBUILD_FILTER_EMPTY_ADDRESS}, owner_id
    )

    assert result['generated_tasks'] == 2
    assert all(entry['owner_id'] == owner_id for entry in queued)
    assert all(entry['owner_id'] != foreign_owner for entry in queued)


def test_rebuild_metadata_empty_address_filter_ignores_already_processed_photos(face_sqlite_session):
    db = face_sqlite_session
    owner_id, photos = seed(db, count=2)
    photos[0].processed_tasks = {'metadata': True}
    db.commit()

    result, queued = _run_rebuild(
        db, {'filter': METADATA_REBUILD_FILTER_EMPTY_ADDRESS}, owner_id
    )

    assert result['generated_tasks'] == 1
    assert [entry['payload']['photo_id'] for entry in queued] == [str(photos[1].id)]


def test_empty_address_filter_matches_photos_without_metadata_row(face_sqlite_session):
    """The filter must be usable on its own against a photo query."""
    db = face_sqlite_session
    _owner_id, ids = _seed_photos_with_addresses(db)

    from app.db.models.photo import Photo

    query = metadata._filter_empty_address(db.query(Photo))
    matched = {photo.id for photo in query.all()}

    assert matched == {ids['without_metadata'], ids['address_none'], ids['address_blank']}

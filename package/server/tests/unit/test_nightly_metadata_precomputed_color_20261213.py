"""Nightly watch 2026-12-13 (slot 3): precomputed thumbnail colour coverage.

REQ-311 (commit 9027c8e4) moved the thumbnail colour analysis out of the
SQLite write lock by extracting the palette on a worker thread and handing the
result to ``update_photo_color_from_thumbnail`` through the new
``precomputed_color`` keyword.

The pre-computed branch had no test coverage: every existing test either
passed no colour at all (which fell back to the disk read) or stubbed the
storage lookup. These tests exercise the new keyword only; no production code
is changed.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest

from app.db.models.photo import FileType
from app.db.models.photo_color import PhotoColor
from app.service.tasks import metadata as metadata_tasks

pytestmark = [pytest.mark.smoke]

_COLOR_INFO = {
    "dominant_colors": ["#112233"],
    "brightness": 0.5,
    "saturation": 0.25,
    "emotion_hint": "calm",
}


def _photo(file_type=FileType.image, *, with_owner=True):
    return SimpleNamespace(
        id=uuid4(),
        owner_id=uuid4() if with_owner else None,
        file_type=file_type,
        file_path="photo.jpg",
    )


def test_precomputed_colour_is_persisted_without_touching_the_disk():
    """A pre-computed palette must be stored without re-reading the thumbnail."""
    photo = _photo()
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = None
    colors = {}

    with patch.object(metadata_tasks, "_extract_photo_color_info") as extract:
        metadata_tasks.update_photo_color_from_thumbnail(
            db, photo, colors=colors, precomputed_color=dict(_COLOR_INFO)
        )

    extract.assert_not_called()
    record = colors[photo.id]
    assert record.dominant_colors == ["#112233"]
    assert record.brightness == 0.5
    assert record.saturation == 0.25
    assert record.emotion_hint == "calm"
    assert record.analysis_version == metadata_tasks.CURRENT_COLOR_ANALYSIS_VERSION
    db.add.assert_called_once_with(record)


def test_precomputed_colour_none_skips_the_write_entirely():
    """A failed pre-computation (None) must not create an empty colour row."""
    photo = _photo()
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = None
    colors = {}

    with patch.object(metadata_tasks, "_extract_photo_color_info") as extract:
        metadata_tasks.update_photo_color_from_thumbnail(
            db, photo, colors=colors, precomputed_color=None
        )

    extract.assert_not_called()
    assert colors == {}
    db.add.assert_not_called()


def test_precomputed_colour_is_ignored_when_the_stored_version_is_current():
    """A row already analysed with the current version is left untouched."""
    photo = _photo()
    record = PhotoColor(photo_id=photo.id)
    record.analysis_version = metadata_tasks.CURRENT_COLOR_ANALYSIS_VERSION
    record.dominant_colors = ["#oldcolour"]
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = record

    with patch.object(metadata_tasks, "_extract_photo_color_info") as extract:
        metadata_tasks.update_photo_color_from_thumbnail(
            db, photo, precomputed_color=dict(_COLOR_INFO)
        )

    extract.assert_not_called()
    assert record.dominant_colors == ["#oldcolour"]
    db.add.assert_not_called()


def test_force_reanalysis_overwrites_the_current_version_row():
    """``force=True`` must refresh a row that already has the current version."""
    photo = _photo()
    record = PhotoColor(photo_id=photo.id)
    record.analysis_version = metadata_tasks.CURRENT_COLOR_ANALYSIS_VERSION
    record.dominant_colors = ["#oldcolour"]
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = record

    with patch.object(metadata_tasks, "_extract_photo_color_info") as extract:
        metadata_tasks.update_photo_color_from_thumbnail(
            db, photo, force=True, precomputed_color=dict(_COLOR_INFO)
        )

    extract.assert_not_called()
    assert record.dominant_colors == ["#112233"]
    assert record.analysis_version == metadata_tasks.CURRENT_COLOR_ANALYSIS_VERSION
    db.add.assert_not_called()


def test_precomputed_colour_is_skipped_for_video_photos():
    """Videos have no still thumbnail, so no colour row may be written."""
    photo = _photo(file_type=FileType.video)
    db = MagicMock()
    colors = {}

    with patch.object(metadata_tasks, "_extract_photo_color_info") as extract:
        metadata_tasks.update_photo_color_from_thumbnail(
            db, photo, colors=colors, precomputed_color=dict(_COLOR_INFO)
        )

    extract.assert_not_called()
    assert colors == {}
    db.add.assert_not_called()
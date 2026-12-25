"""Nightly unit coverage for `app/crud/dashboard.py` daily colour winner.

The three helpers below pick the "representative" colour of a day:

* `_select_day_winner_entry` - candidate selection (screenshot filtering,
  half-hour burst de-duplication, salience ranking);
* `_finalize_winner_color`   - swatch extraction for the chosen candidate;
* `_representative_day_color` - the combined entry point.

They are pure functions over plain data (``color_map`` / ``photo_meta``
dicts), so no database session is required - only stand-in records that
expose the attributes the code reads.
"""
import json
from datetime import datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.crud.dashboard import (
    _finalize_winner_color,
    _representative_day_color,
    _select_day_winner_entry,
)


pytestmark = [pytest.mark.smoke]


def _record(
    colors=None,
    hint="neutral",
    brightness=0.5,
    saturation=0.2,
    analysis_version=2,
):
    """Stand-in for the stored colour analysis record."""
    return SimpleNamespace(
        dominant_colors=colors if colors is not None else [{"hex": "#808080", "ratio": 1.0}],
        emotion_hint=hint,
        brightness=brightness,
        saturation=saturation,
        analysis_version=analysis_version,
    )


def test_select_day_winner_entry_without_usable_colors_returns_none():
    """Records without swatches are skipped, so no candidate is selected."""
    photo_id = uuid4()
    color_map = {str(photo_id): _record(colors=[])}
    photo_meta = {str(photo_id): (datetime(2026, 12, 25, 9, 0), "Camera")}

    assert _select_day_winner_entry([photo_id], color_map, photo_meta) is None


def test_select_day_winner_entry_prefers_camera_over_screenshot():
    """A screenshot candidate is dropped even when it scores higher."""
    camera_id = uuid4()
    shot_id = uuid4()
    color_map = {
        str(camera_id): _record(saturation=0.1),
        str(shot_id): _record(saturation=1.0),
    }
    photo_meta = {
        str(camera_id): (datetime(2026, 12, 25, 9, 0), "Camera"),
        str(shot_id): (datetime(2026, 12, 25, 15, 0), "Screenshot"),
    }

    selected = _select_day_winner_entry([camera_id, shot_id], color_map, photo_meta)

    assert selected is not None
    assert selected[0] == camera_id


def test_select_day_winner_entry_keeps_best_of_same_half_hour_burst():
    """Two photos in the same 30-minute bucket collapse to the salient one."""
    burst_id = uuid4()
    other_id = uuid4()
    color_map = {
        str(burst_id): _record(saturation=0.9),
        str(other_id): _record(saturation=0.2),
    }
    photo_meta = {
        str(burst_id): (datetime(2026, 12, 25, 9, 5), "Camera"),
        str(other_id): (datetime(2026, 12, 25, 9, 25), "Camera"),
    }

    selected = _select_day_winner_entry([burst_id, other_id], color_map, photo_meta)

    assert selected is not None
    assert selected[0] == burst_id
    assert selected[5] > 0.8  # salience of the saturated candidate


def test_finalize_winner_color_picks_most_chromatic_eligible_swatch():
    """The dominant swatch wins unless a more chromatic one qualifies."""
    photo_id = uuid4()
    record = _record(
        colors=[{"hex": "#808080", "ratio": 0.9}, {"hex": "#00ff00", "ratio": 0.5}],
        hint="vibrant",
        brightness=0.6,
        saturation=0.4,
    )
    selected = _select_day_winner_entry(
        [photo_id], {str(photo_id): record}, {str(photo_id): (datetime(2026, 12, 25, 10, 0), "Camera")}
    )
    assert selected is not None

    color, hint, brightness, saturation = _finalize_winner_color(selected)

    assert color == "#00ff00"
    assert hint == "vibrant"
    assert brightness == 0.6
    assert saturation == 0.4


def test_finalize_winner_color_parses_json_string_and_ignores_invalid_swatch():
    """JSON-encoded palettes are decoded; entries without a hex yield no colour."""
    photo_id = uuid4()
    record = _record(
        colors=json.dumps([{"hex": "#0000ff", "ratio": 1.0}]),
        hint="cool",
        brightness=0.4,
        saturation=0.8,
    )
    selected = _select_day_winner_entry(
        [photo_id], {str(photo_id): record}, {str(photo_id): (datetime(2026, 12, 25, 11, 0), "Camera")}
    )
    assert selected is not None
    assert _finalize_winner_color(selected)[0] == "#0000ff"

    broken = _select_day_winner_entry(
        [photo_id],
        {str(photo_id): _record(colors=[{"ratio": 1.0}])},
        {str(photo_id): (datetime(2026, 12, 25, 11, 0), "Camera")},
    )
    assert broken is not None
    assert _finalize_winner_color(broken)[0] is None


def test_representative_day_color_returns_none_without_candidates():
    """The combined helper reports "no colour" when nothing is selectable."""
    assert _representative_day_color([], {}, {}) is None

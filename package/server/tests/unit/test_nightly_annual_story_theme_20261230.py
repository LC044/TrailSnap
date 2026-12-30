"""Unit tests for the annual-story theme ranking and colour-band helpers.

Two helpers that the annual report story builder relies on had no direct
coverage before:

* ``_annual_theme`` ranks candidate subjects by the number of *distinct*
  photo days (never by the number of files in a burst) and only promotes a
  subject when it spans at least 5 days across at least 3 months.
* ``_color_band`` classifies an RGB triple into a display band and tone.
"""

from app.service import annual_story


def _photo(photo_id, date_key, tags):
    return {"id": photo_id, "dateKey": date_key, "tags": tags}


def test_annual_theme_ranks_by_distinct_days_not_by_file_count():
    # A burst of 9 files on one single day must not outrank a subject that
    # shows up on 5 different days.
    photos = [_photo(f"burst-{i}", "2026-01-05", ["露营"]) for i in range(9)]
    photos += [_photo(f"cafe-{m}-{d}", f"2026-{m:02d}-{d:02d}", ["咖啡"])
               for m, d in ((1, 2), (2, 3), (3, 4), (4, 5), (5, 6))]
    subject, line, _keywords = annual_story._annual_theme(photos, ["2026-01-05", "2026-05-06"])
    assert subject == "咖啡"
    assert line == "有 5 天的照片带着这个标签，分布在 5 个月里。"


def test_annual_theme_requires_five_days_across_three_months():
    # 6 days but only 2 months -> not enough spread, so no subject is claimed.
    photos = [_photo(f"p-{i}", f"2026-{m:02d}-{d:02d}", ["徒步"])
               for i, (m, d) in enumerate(((1, 2), (1, 3), (1, 4), (2, 5), (2, 6), (2, 7)))]
    subject, line, _keywords = annual_story._annual_theme(photos, ["2026-01-02", "2026-02-07"])
    assert subject == ""
    assert line == "从 01.02 到 02.07，有 2 天留下了照片。"


def test_annual_theme_falls_back_to_single_day_copy():
    subject, line, keywords = annual_story._annual_theme(
        [_photo("p-1", "2026-02-01", ["随手拍"])], ["2026-02-01"]
    )
    assert subject == ""
    assert line == "相册里只有 02.01 这一天的照片。"
    assert keywords == ["随手拍"]


def test_annual_theme_keywords_are_distinct_and_bounded():
    photos = [_photo(f"p-{i}", f"2026-{i + 1:02d}-01", [tag]) for i, tag in enumerate(
        ["木工", "木工活", "街舞", "球赛", "咖啡", "旅行", "猫", "狗"]
    )]
    subject, _line, keywords = annual_story._annual_theme(photos, ["2026-01-01", "2026-08-01"])
    assert subject == ""
    # "木工活" contains "木工" and is dropped; the list is capped at 6 entries.
    assert "木工" in keywords and "木工活" not in keywords
    assert len(keywords) == 6
    assert len(set(keywords)) == 6


def test_color_band_covers_neutral_and_hue_branches():
    assert annual_story._color_band((16, 16, 16)) == ("墨黑", "INK", "night")
    assert annual_story._color_band((255, 255, 255)) == ("柔白", "WHITE", "neutral")
    assert annual_story._color_band((128, 128, 128)) == ("银灰", "GRAY", "neutral")
    assert annual_story._color_band((255, 0, 0)) == ("红", "RED", "warm")
    assert annual_story._color_band((0, 0, 255)) == ("蓝", "BLUE", "cool")
    # A pale pink with low saturation falls back to the pink band instead of red.
    assert annual_story._color_band((250, 190, 200)) == ("粉", "PINK", "warm")


def test_album_colors_vote_once_per_image_and_sum_to_one_hundred():
    photos = [
        {"id": 1, "colors": [{"hex": "#FD86B8", "ratio": 100}]},
        {"id": 2, "colors": [{"hex": "#9030F0", "ratio": 30}, {"hex": "#9030F0", "ratio": 70}]},
        {"id": 3, "colors": []},
    ]
    count, groups, tones = annual_story._album_colors(photos)
    # Only photos that actually carry colours get a vote.
    assert count == 2
    palette = {g["hex"]: g["pct"] for g in groups}
    assert palette == {"#FD86B8": 50, "#9030F0": 50}
    assert sum(g["pct"] for g in groups) == 100
    assert tones == {"warm": 50, "cool": 50}


"""Unit tests for the annual-report wall similarity rules.

`_sim_reason` decides whether two candidate frames belong to the same
"highlight" bucket (near-duplicate, same composition, same subject burst...).
It only reads the tiny dHash/colour fingerprint and the photo captions, so
every threshold it enforces can be pinned down without a database.
"""

from app.service import annual_story


def _fp(bits: int, rgb=None):
    """A fingerprint shaped like the one `_WallFingerprint` produces."""
    return {"bits": bits, "rgb": list(rgb) if rgb is not None else [128] * 27}


def _rgb_with_offset(offset: int):
    """A 3x3x3 colour fingerprint whose per-channel offset is `offset`."""
    return [128 + offset] * 27


def _photo(description="", city="杭州", tags=("旅行",)):
    return {"description": description, "city": city, "tags": list(tags)}


def test_text_sim_is_zero_when_either_side_has_no_bigrams():
    assert annual_story._text_sim("", "海边日落") == 0.0
    assert annual_story._text_sim("海", "海边日落") == 0.0
    assert annual_story._text_sim("海边日落", "") == 0.0


def test_text_sim_ignores_whitespace_and_punctuation():
    assert annual_story._text_sim("海边的，日落", "海 边 的日落") == 1.0


def test_text_sim_scores_shared_bigrams_over_the_shorter_text():
    assert annual_story._text_sim("海边的日落", "海边的日出") == 0.75
    assert annual_story._text_sim("海边的日落", "海边的日落") == 1.0


def test_sim_reason_flags_near_duplicate_frames():
    a = _photo("海边的日落")
    b = _photo("海边的日落")
    fp_a = _fp(0)
    fp_b = _fp((1 << 12) - 1, _rgb_with_offset(0))
    assert annual_story._sim_reason(a, b, fp_a, fp_b) == "画面几乎重复"


def test_sim_reason_rejects_frames_that_share_almost_no_pixels():
    a = _photo("海边的日落")
    b = _photo("海边的日落")
    fp_a = _fp(0)
    fp_b = _fp((1 << 27) - 1, _rgb_with_offset(0))
    assert annual_story._sim_reason(a, b, fp_a, fp_b) == ""


def test_sim_reason_matches_composition_and_tone_before_tone_only():
    a = _photo("海边的日落")
    b = _photo("海边的日落")
    fp_a = _fp(0)
    composition = annual_story._sim_reason(a, b, fp_a, _fp((1 << 18) - 1, _rgb_with_offset(10)))
    assert composition == "构图与色调近似"

    fp_b = _fp((1 << 21) - 1, _rgb_with_offset(6))
    assert annual_story._sim_reason(a, b, fp_a, fp_b) == "色调近似"


def test_sim_reason_requires_both_frames_to_share_a_wall_family():
    pet = _photo("猫咪在晒太阳", tags=("宠物",))
    travel = _photo("海边的日落", tags=("旅行",))
    assert annual_story._sim_reason(pet, travel, None, None) == ""


def test_sim_reason_matches_long_similar_descriptions_of_the_same_scene():
    a = _photo("海边的日落特别好看颜色很暖")
    b = _photo("海边的日落特别好看颜色很暖")
    assert annual_story._sim_reason(a, b, None, None) == "同一场景描述高度相似"


def test_sim_reason_skips_short_descriptions_and_different_cities():
    short = _photo("海边日落")
    assert annual_story._sim_reason(short, short, None, None) == ""

    a = _photo("海边的日落特别好看颜色很暖")
    b = _photo("海边的日落特别好看颜色很暖", city="北京")
    assert annual_story._sim_reason(a, b, None, None) == ""


def test_sim_reason_uses_the_shared_subject_when_fingerprints_are_available():
    a = _photo("海边的日落")
    b = _photo("海边的日落")
    fp_a = _fp(0)
    fp_b = _fp((1 << 15) - 1, _rgb_with_offset(20))
    assert annual_story._sim_reason(a, b, fp_a, fp_b) == "同一主体连拍"

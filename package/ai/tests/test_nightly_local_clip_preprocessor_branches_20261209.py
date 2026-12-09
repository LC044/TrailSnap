"""Branch coverage for the native CLIP tokenizer / image processor wrappers."""

from __future__ import annotations

import numpy as np
import pytest
from PIL import Image

from app.services.embedding_service import LocalCLIPImageProcessor, LocalCLIPTokenizer

pytestmark = [pytest.mark.smoke, pytest.mark.module_embedding]


class _FakeEncoding:
    def __init__(self, text: str) -> None:
        self.ids = [101, 102]
        self.attention_mask = [1, 1]
        self.type_ids = [0, 0]


class _FakeTokenizer:
    """Duck-typed stand-in for ``tokenizers.Tokenizer`` recording every call."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def no_padding(self) -> None:
        self.calls.append(("no_padding",))

    def no_truncation(self) -> None:
        self.calls.append(("no_truncation",))

    def enable_truncation(self, max_length: int) -> None:
        self.calls.append(("enable_truncation", max_length))

    def enable_padding(self, **kwargs) -> None:
        self.calls.append(("enable_padding", kwargs))

    def encode_batch(self, texts):
        self.calls.append(("encode_batch", list(texts)))
        return [_FakeEncoding(text) for text in texts]


def _tokenizer(**kwargs) -> tuple[LocalCLIPTokenizer, _FakeTokenizer]:
    fake = _FakeTokenizer()
    return LocalCLIPTokenizer(fake, **kwargs), fake


def test_local_clip_tokenizer_wraps_single_text_and_keeps_list_output():
    tokenizer, fake = _tokenizer(pad_token="[PAD]", pad_id=0, padding_side="right")

    result = tokenizer("海边")

    assert ("encode_batch", ["海边"]) in fake.calls
    assert result["input_ids"] == [[101, 102]]
    assert result["attention_mask"] == [[1, 1]]
    assert result["token_type_ids"] == [[0, 0]]
    assert fake.calls[0] == ("no_padding",)
    assert fake.calls[1] == ("no_truncation",)


def test_local_clip_tokenizer_skips_encoding_for_empty_batch():
    tokenizer, fake = _tokenizer()

    result = tokenizer([])

    assert result == {"input_ids": [], "attention_mask": [], "token_type_ids": []}
    assert ("encode_batch", []) not in fake.calls


def test_local_clip_tokenizer_supports_longest_and_max_length_padding():
    tokenizer, fake = _tokenizer(pad_token="[PAD]", pad_id=7, padding_side="left", model_max_length=8)

    tokenizer(["a", "bb"], padding="longest")
    longest = [call for call in fake.calls if call[0] == "enable_padding"][-1]
    assert longest[1] == {"direction": "left", "pad_id": 7, "pad_token": "[PAD]"}

    tokenizer(["a"], padding="max_length", max_length=5)
    fixed = [call for call in fake.calls if call[0] == "enable_padding"][-1]
    assert fixed[1] == {
        "direction": "left",
        "pad_id": 7,
        "pad_token": "[PAD]",
        "length": 5,
    }


def test_local_clip_tokenizer_truncation_prefers_explicit_max_length():
    tokenizer, fake = _tokenizer(model_max_length=8)

    tokenizer(["a"], truncation=True)
    assert ("enable_truncation", 8) in fake.calls

    tokenizer(["a"], truncation=True, max_length=3)
    assert ("enable_truncation", 3) in fake.calls


def test_local_clip_tokenizer_requires_max_length_for_max_length_padding():
    tokenizer, fake = _tokenizer(model_max_length=None)

    with pytest.raises(ValueError, match="max_length is required"):
        tokenizer(["a"], padding="max_length")

    assert [call for call in fake.calls if call[0] == "enable_padding"] == []


def test_local_clip_tokenizer_returns_int64_numpy_tensors():
    tokenizer, _fake = _tokenizer()

    result = tokenizer(["a", "b"], return_tensors="np")

    for key in ("input_ids", "attention_mask", "token_type_ids"):
        assert isinstance(result[key], np.ndarray)
        assert result[key].dtype == np.int64
    assert result["input_ids"].shape == (2, 2)


def test_local_clip_image_processor_resizes_to_explicit_width_and_height():
    processor = LocalCLIPImageProcessor(
        {
            "size": {"height": 224, "width": 224},
            "crop_size": {"width": 224, "height": 224},
            "do_center_crop": True,
        }
    )

    out = processor([Image.new("RGBA", (300, 200), color=(10, 20, 30, 255))], return_tensors="np")

    assert out["pixel_values"].shape == (1, 3, 224, 224)
    assert out["pixel_values"].dtype == np.float32


def test_local_clip_image_processor_resizes_by_shortest_edge_then_crops():
    processor = LocalCLIPImageProcessor(
        {
            "size": {"shortest_edge": 100},
            "crop_size": 50,
            "do_center_crop": True,
        }
    )

    out = processor(Image.new("RGB", (200, 100), color=(10, 20, 30)), return_tensors="np")

    assert out["pixel_values"].shape == (1, 3, 50, 50)


def test_local_clip_image_processor_can_skip_rescale_and_normalize():
    processor = LocalCLIPImageProcessor(
        {"do_resize": False, "do_rescale": False, "do_normalize": False}
    )

    out = processor(Image.new("RGB", (4, 4), color=(10, 20, 30)), return_tensors="np")

    pixels = out["pixel_values"]
    assert pixels.shape == (1, 3, 4, 4)
    assert pixels[0, 0, 0, 0] == pytest.approx(10.0)
    assert pixels[0, 1, 0, 0] == pytest.approx(20.0)
    assert pixels[0, 2, 0, 0] == pytest.approx(30.0)


def test_local_clip_image_processor_returns_list_output_and_empty_batch_shape():
    processor = LocalCLIPImageProcessor({"do_resize": False})

    listed = processor(Image.new("RGB", (4, 4), color=(1, 2, 3)), return_tensors=None)
    assert isinstance(listed["pixel_values"], list)
    assert listed["pixel_values"][0].shape == (3, 4, 4)

    empty = processor([], return_tensors="np")
    assert empty["pixel_values"].shape == (0, 3, 224, 224)
    assert empty["pixel_values"].dtype == np.float32


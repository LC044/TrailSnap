"""Unit tests for app/services/image_classification_service.py.

The service wraps heavy ONNX models; we focus on the pure-helper methods
(`_translate_label`, `_normalize_label`), the input-decoding branches of
`classify_yolo` (bad base64 -> error status; no images -> empty list;
model not ready -> raises), and the single-image shortcut `_classify_single`
which the tests have historically skipped.
"""

import base64
import io
from unittest.mock import MagicMock, patch

import pytest
from PIL import Image

pytestmark = [pytest.mark.smoke]


@pytest.fixture
def service():
    """Build the service without running its model-discovery __init__."""
    from app.services.image_classification_service import ImageClassificationService

    svc = ImageClassificationService.__new__(ImageClassificationService)
    svc.version = "v0.3.10.1"
    svc._category_model_map = {"scenery": "photo-cls-scenery.onnx"}
    return svc


# =========================================================================
# _translate_label / _normalize_label
# =========================================================================


def test_translate_label_returns_chinese_for_known_label(service):
    assert service._translate_label("dog") == "狗"
    assert service._translate_label("scenery") == "风景"
    assert service._translate_label("train_ticket_screenshot") == "火车票截图"


def test_translate_label_passes_through_unknown_label(service):
    assert service._translate_label("mystery_category") == "mystery_category"


def test_translate_label_handles_empty_string(service):
    assert service._translate_label("") == ""


def test_normalize_label_returns_others_for_none(service):
    assert service._normalize_label(None, 0.9) == "others"


def test_normalize_label_returns_others_for_low_confidence(service):
    assert service._normalize_label("dog", 0.3) == "others"


def test_normalize_label_returns_label_for_high_confidence(service):
    assert service._normalize_label("dog", 0.8) == "dog"


def test_normalize_label_uses_custom_min_confidence(service):
    assert service._normalize_label("dog", 0.6, min_conf=0.7) == "others"
    assert service._normalize_label("dog", 0.8, min_conf=0.7) == "dog"


# =========================================================================
# classify_yolo: model-not-ready, empty, bad base64, data-url strip
# =========================================================================


def test_classify_yolo_raises_when_general_model_not_ready(service):
    from app.services import image_classification_service as ics

    with patch.object(ics, "ai_model_manager") as downloader:
        downloader.is_ready.return_value = False
        with pytest.raises(Exception, match="General model is not ready"):
            service.classify_yolo(["aGVsbG8="])  # any base64


@pytest.mark.parametrize("category_input_size, resize_count", [(224, 1), (192, 2)])
def test_classify_yolo_reuses_preprocessing_only_for_matching_input(service, monkeypatch, category_input_size, resize_count):
    from app.services import image_classification_service as ics

    def wrapper(size, label):
        model = ics.ONNXModelWrapper.__new__(ics.ONNXModelWrapper)
        model.input_size = size
        model.input_name = "images"
        model.output_name = "scores"
        model._supports_batch = False
        model.names = {0: label}
        model.session = MagicMock()
        model.session.run.return_value = [[[0.99]]]
        return model

    general = wrapper(224, "scenery")
    category = wrapper(category_input_size, "night")
    monkeypatch.setattr(service, "_register_available_category_models", lambda: None)
    monkeypatch.setattr(ics.ai_model_manager, "is_ready", lambda _: True)
    monkeypatch.setattr(ics.model_manager, "get_model", lambda key: general if key.endswith("general") else category)
    photo = io.BytesIO()
    Image.new("RGB", (320, 240)).save(photo, format="PNG")
    image = base64.b64encode(photo.getvalue()).decode("ascii")

    with patch.object(Image.Image, "resize", autospec=True, side_effect=Image.Image.resize) as resize:
        result = service.classify_yolo([image])

    assert resize.call_count == resize_count
    assert result == [{"status": "success", "predictions": [{"label": "夜景", "confidence": 0.99}]}]


def test_classify_yolo_marks_invalid_base64_as_error(service):
    from app.services import image_classification_service as ics

    valid_png = base64.b64encode(b"\x89PNG\r\n\x1a\nfake").decode()
    images = [valid_png, "not-base64!@#$"]

    fake_general = MagicMock(return_value=[[0.1, 0.9]])
    fake_general.names = {0: "others", 1: "scenery"}
    with patch.object(ics, "ai_model_manager") as downloader:
        downloader.is_ready.return_value = True
        with patch.object(ics, "model_manager") as manager:
            manager.get_model.return_value = fake_general
            results = service.classify_yolo(images)

    assert len(results) == 2
    # bad slot always reports error
    assert results[1]["status"] == "error"
    assert "error" in results[1]


def test_classify_yolo_handles_empty_input_list(service):
    from app.services import image_classification_service as ics

    with patch.object(ics, "ai_model_manager") as downloader:
        downloader.is_ready.return_value = True
        results = service.classify_yolo([])
    assert results == []


def test_classify_yolo_strips_data_url_prefix(service):
    """`data:image/png;base64,XXXX` prefix must be stripped before decoding."""
    from app.services import image_classification_service as ics

    valid_png_bytes = b"\x89PNG\r\n\x1a\nfake"
    valid_png = "data:image/png;base64," + base64.b64encode(valid_png_bytes).decode()

    fake_general = MagicMock(return_value=[[0.1, 0.9]])
    fake_general.names = {0: "others", 1: "scenery"}
    with patch.object(ics, "ai_model_manager") as downloader:
        downloader.is_ready.return_value = True
        with patch.object(ics, "model_manager") as manager:
            manager.get_model.return_value = fake_general
            results = service.classify_yolo([valid_png])

    assert len(results) == 1


# =========================================================================
# _classify_single: previously uncovered branch (covers the decision tree
# inside the single-image classification path used by /classify-yolo-single).
# =========================================================================


def test_classify_single_returns_others_when_general_model_says_others(service):
    from app.services import image_classification_service as ics

    fake_general = MagicMock()
    fake_general.return_value = [MagicMock()]  # wrapped so [0] yields a sequence
    fake_general.return_value[0].__array__ = lambda *a, **k: MagicMock()  # noqa
    # Simpler: explicit numpy-style array via .astype-free Mock
    import numpy as np

    fake_general = MagicMock()
    # general_model(image) returns [probs_for_one_image]
    fake_general.return_value = [np.array([0.9, 0.1])]  # others=0, scenery=1
    fake_general.names = {0: "others", 1: "scenery"}

    with patch.object(ics, "ai_model_manager") as downloader:
        downloader.is_ready.return_value = True
        with patch.object(ics, "model_manager") as manager:
            manager.get_model.return_value = fake_general
            fake_image = MagicMock(name="PILImage")
            result = service._classify_single(fake_image)

    assert result["label"] == "others"
    assert result["confidence"] == pytest.approx(0.9)


def test_classify_single_skips_category_model_when_not_discovered(service):
    """If the big category is not in `_category_model_map`, fall back to big label."""
    from app.services import image_classification_service as ics

    import numpy as np

    fake_general = MagicMock()
    fake_general.return_value = [np.array([0.1, 0.9])]   # max index 1 -> "scenery"
    fake_general.names = {0: "others", 1: "scenery"}

    # Service has no category discovery for any model.
    service._category_model_map = {}

    with patch.object(ics, "ai_model_manager") as downloader:
        downloader.is_ready.return_value = True
        with patch.object(ics, "model_manager") as manager:
            manager.get_model.return_value = fake_general
            result = service._classify_single(MagicMock())

    assert result["label"] == "scenery"  # no Chinese translation in the no-category-model fallback
    assert result["confidence"] == pytest.approx(0.9)


def test_classify_single_routes_to_category_model_when_ready(service):
    """When a category-specific model is registered and ready, route to it."""
    from app.services import image_classification_service as ics

    import numpy as np

    fake_general = MagicMock()
    fake_general.return_value = [np.array([0.1, 0.9])]
    fake_general.names = {0: "others", 1: "scenery"}

    fake_small = MagicMock()
    fake_small.return_value = [np.array([0.2, 0.8])]
    fake_small.names = {0: "unknown", 1: "beach"}

    def get_model_side_effect(key):
        return fake_general if "general" in key else fake_small

    service._category_model_map = {"scenery": "photo-cls-scenery.onnx"}

    with patch.object(ics, "ai_model_manager") as downloader:
        downloader.is_ready.side_effect = lambda k: True
        with patch.object(ics, "model_manager") as manager:
            manager.get_model.side_effect = get_model_side_effect
            result = service._classify_single(MagicMock())

    assert result["label"] == "beach"
    assert result["confidence"] == pytest.approx(0.8)


# =========================================================================
# _discover_category_models: cheap coverage of the listing/dict logic
# =========================================================================


def test_discover_category_models_returns_empty_when_dir_missing(service, tmp_path):
    from app.services import image_classification_service as ics

    with patch.object(ics.ai_model_manager, "get_model_dir", return_value=tmp_path / "does-not-exist"):
        result = service._discover_category_models()
    assert result == {}


def test_discover_category_models_filters_general_and_non_onnx(service, tmp_path):
    from app.services import image_classification_service as ics

    photo_cls = tmp_path / "photo-cls"
    photo_cls.mkdir()
    (photo_cls / "photo-cls-general.onnx").write_bytes(b"")
    (photo_cls / "photo-cls-scenery.onnx").write_bytes(b"")
    (photo_cls / "photo-cls-portrait.onnx").write_bytes(b"")
    (photo_cls / "README.md").write_text("ignored")

    with patch.object(ics.ai_model_manager, "get_model_dir", return_value=photo_cls):
        result = service._discover_category_models()

    assert result == {"scenery": "photo-cls-scenery.onnx",
                      "portrait": "photo-cls-portrait.onnx"}




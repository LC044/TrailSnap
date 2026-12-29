"""Secret-place file routes return their DB connection before streaming."""
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi.responses import FileResponse

from app.api import privacy
from app.db.models.photo import FileType

pytestmark = [pytest.mark.smoke, pytest.mark.module_photo]


@pytest.fixture
def photo_file(tmp_path, monkeypatch):
    original = tmp_path / "IMG_0001.JPG"
    original.write_bytes(b"jpeg")
    clip = tmp_path / "IMG_0001.MOV"
    clip.write_bytes(b"mov")
    thumb = tmp_path / "thumb.webp"
    thumb.write_bytes(b"webp")
    photo = SimpleNamespace(id=uuid4(), owner_id=uuid4(), file_path=str(original),
                            filename="IMG_0001.JPG", file_type=FileType.live_photo)
    monkeypatch.setattr(privacy, "_vault_photo", lambda db, photo_id, vault: photo)
    import app.api.media as media
    import app.service.storage as storage
    monkeypatch.setattr(media, "_get_thumbnail_path", lambda *args, **kwargs: str(thumb))
    monkeypatch.setattr(storage, "get_live_photo_vide", lambda path: str(clip))
    return photo


@pytest.mark.parametrize("route", ["private_thumbnail", "private_file", "private_live_video"])
def test_file_routes_close_the_session_before_returning_the_file(photo_file, route):
    db = MagicMock()
    response = getattr(privacy, route)(photo_file.id, db=db, vault=SimpleNamespace())
    assert isinstance(response, FileResponse)
    db.close.assert_called_once()


def test_missing_file_still_raises_404_without_streaming(photo_file, tmp_path):
    photo_file.file_path = str(tmp_path / "missing.JPG")
    with pytest.raises(Exception) as error:
        privacy.private_file(photo_file.id, db=MagicMock(), vault=SimpleNamespace())
    assert getattr(error.value, "status_code", None) == 404

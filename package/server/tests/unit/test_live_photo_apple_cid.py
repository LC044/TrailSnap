"""iPhone JPG + MOV Live Photos pair by their Apple ContentIdentifier."""
import struct

import pytest
from PIL import Image

from app.service.live_photo import live_photo_service
from app.service.live_photo.apple_cid import image_content_identifier, video_content_identifier

pytestmark = [pytest.mark.smoke, pytest.mark.module_photo]

CID = "5D7C1E2A-3B4F-4A6D-9E8B-1C2D3E4F5A6B"
OTHER = "0F1E2D3C-4B5A-6978-8796-A5B4C3D2E1F0"


def _maker_note(cid: str, order: bytes = b"MM") -> bytes:
    endian = ">" if order == b"MM" else "<"
    value = cid.encode("ascii") + b"\0"
    header = b"Apple iOS\0" + b"\0\x01" + order
    entries = struct.pack(endian + "H", 2)
    value_offset = len(header) + 2 + 2 * 12 + 4
    entries += struct.pack(endian + "HHI", 0x0008, 3, 1) + struct.pack(endian + "HH", 7, 0)
    entries += struct.pack(endian + "HHII", 0x0011, 2, len(value), value_offset)
    return header + entries + b"\0\0\0\0" + value


def _jpg(path, cid=None, order=b"MM"):
    exif = Image.Exif()
    if cid:
        exif.get_ifd(0x8769)[0x927C] = _maker_note(cid, order)
    Image.new("RGB", (8, 8), "white").save(path, "JPEG", exif=exif)
    return str(path)


def _atom(kind: bytes, payload: bytes) -> bytes:
    return struct.pack(">I4s", 8 + len(payload), kind) + payload


def _mov(path, cid=None):
    keys = [b"com.apple.quicktime.make", b"com.apple.quicktime.content.identifier"]
    values = [b"Apple", (cid or "").encode()]
    key_atom = _atom(b"keys", b"\0\0\0\0" + struct.pack(">I", len(keys)) + b"".join(
        struct.pack(">I", 8 + len(k)) + b"mdta" + k for k in keys))
    items = b"".join(
        _atom(struct.pack(">I", i + 1), _atom(b"data", struct.pack(">II", 1, 0) + v))
        for i, v in enumerate(values) if v)
    meta = _atom(b"meta", _atom(b"hdlr", b"\0" * 24) + key_atom + _atom(b"ilst", items))
    data = _atom(b"ftyp", b"qt  \0\0\0\0qt  ") + _atom(b"moov", _atom(b"mvhd", b"\0" * 100) + meta)
    path.write_bytes(data)
    return str(path)


@pytest.mark.parametrize("order", [b"MM", b"II"])
def test_reads_content_identifier_from_jpg_maker_note(tmp_path, order):
    assert image_content_identifier(_jpg(tmp_path / "IMG_0001.JPG", CID, order)) == CID


def test_reads_content_identifier_from_mov_metadata(tmp_path):
    assert video_content_identifier(_mov(tmp_path / "IMG_0001.MOV", CID)) == CID


def test_jpg_and_mov_with_same_identifier_are_a_live_pair(tmp_path):
    jpg = _jpg(tmp_path / "IMG_0001.JPG", CID)
    mov = _mov(tmp_path / "IMG_0001.MOV", CID)
    assert live_photo_service.is_live_pair(jpg, mov) is True


def test_jpg_and_mov_with_different_identifiers_are_not_paired(tmp_path):
    jpg = _jpg(tmp_path / "IMG_0001.JPG", CID)
    mov = _mov(tmp_path / "IMG_0001.MOV", OTHER)
    assert live_photo_service.is_live_pair(jpg, mov) is False


def test_plain_jpg_and_mov_without_identifiers_stay_separate(tmp_path):
    jpg = _jpg(tmp_path / "IMG_0001.JPG")
    mov = _mov(tmp_path / "IMG_0001.MOV")
    assert image_content_identifier(jpg) is None
    assert video_content_identifier(mov) is None
    assert live_photo_service.is_live_pair(jpg, mov) is False


def test_unreadable_files_return_none(tmp_path):
    broken = tmp_path / "broken.JPG"
    broken.write_bytes(b"not an image")
    truncated = tmp_path / "broken.MOV"
    truncated.write_bytes(b"\0\0\0\x20moov")
    assert image_content_identifier(str(broken)) is None
    assert video_content_identifier(str(truncated)) is None
    assert image_content_identifier(str(tmp_path / "missing.JPG")) is None

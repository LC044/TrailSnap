"""Read Apple Live Photo content identifiers.

iPhone Live Photos store the same ContentIdentifier (a UUID) in both halves:
- the still image (JPG or HEIC): Apple MakerNote tag 0x0011
- the clip (MOV): QuickTime metadata key ``com.apple.quicktime.content.identifier``

Both readers are best effort and return None on any problem.
"""
import os
import struct
from typing import Optional

_MOV_KEY = b'com.apple.quicktime.content.identifier'
_EXIF_IFD = 0x8769
_MAKER_NOTE = 0x927C
_APPLE_CID_TAG = 0x0011


def image_content_identifier(file_path: str) -> Optional[str]:
    try:
        from PIL import Image
        ext = os.path.splitext(file_path)[1].lower()
        if ext in ('.heic', '.heif'):
            try:
                from pillow_heif import register_heif_opener  # type: ignore
                register_heif_opener()
            except Exception:
                pass
        with Image.open(file_path) as img:
            maker_note = img.getexif().get_ifd(_EXIF_IFD).get(_MAKER_NOTE)
        if isinstance(maker_note, bytes):
            return _apple_maker_note_cid(maker_note)
    except Exception:
        return None
    return None


def _apple_maker_note_cid(data: bytes) -> Optional[str]:
    # "Apple iOS\0" + version(2) + byte order(2), IFD at offset 14;
    # value offsets are relative to the start of the maker note.
    if not data.startswith(b'Apple iOS') or len(data) < 16:
        return None
    order = data[12:14]
    if order == b'MM':
        endian = '>'
    elif order == b'II':
        endian = '<'
    else:
        return None
    count = struct.unpack(endian + 'H', data[14:16])[0]
    for i in range(count):
        entry = 16 + i * 12
        if entry + 12 > len(data):
            return None
        tag, typ, n = struct.unpack(endian + 'HHI', data[entry:entry + 8])
        if tag != _APPLE_CID_TAG or typ != 2:  # ASCII
            continue
        if n <= 4:
            raw = data[entry + 8:entry + 8 + n]
        else:
            offset = struct.unpack(endian + 'I', data[entry + 8:entry + 12])[0]
            raw = data[offset:offset + n]
        value = raw.split(b'\0', 1)[0].decode('ascii', 'ignore').strip()
        return value or None
    return None


def _atoms(f, start: int, end: int):
    pos = start
    while pos + 8 <= end:
        f.seek(pos)
        header = f.read(8)
        if len(header) < 8:
            return
        size, kind = struct.unpack('>I4s', header)
        head = 8
        if size == 1:
            size = struct.unpack('>Q', f.read(8))[0]
            head = 16
        elif size == 0:
            size = end - pos
        if size < head:
            return
        yield kind, pos + head, pos + size
        pos += size


def video_content_identifier(file_path: str) -> Optional[str]:
    try:
        with open(file_path, 'rb') as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            for kind, body, end in _atoms(f, 0, size):
                if kind != b'moov':
                    continue
                for kind2, body2, end2 in _atoms(f, body, end):
                    if kind2 == b'meta':
                        cid = _mov_meta_cid(f, body2, end2)
                        if cid:
                            return cid
                return None
    except Exception:
        return None
    return None


def _mov_meta_cid(f, start: int, end: int) -> Optional[str]:
    keys = {}
    items = {}
    for kind, body, stop in _atoms(f, start, end):
        if kind == b'keys':
            f.seek(body + 4)  # version + flags
            count = struct.unpack('>I', f.read(4))[0]
            pos = body + 8
            for index in range(1, count + 1):
                f.seek(pos)
                key_size = struct.unpack('>I', f.read(4))[0]
                if key_size < 8:
                    break
                f.read(4)  # namespace, e.g. mdta
                keys[index] = f.read(key_size - 8)
                pos += key_size
        elif kind == b'ilst':
            for item, ibody, istop in _atoms(f, body, stop):
                index = struct.unpack('>I', item)[0]
                for dkind, dbody, dstop in _atoms(f, ibody, istop):
                    if dkind == b'data' and dstop - dbody > 8:
                        f.seek(dbody + 8)  # type + locale
                        items[index] = f.read(min(dstop - dbody - 8, 256))
                        break
    for index, name in keys.items():
        if name == _MOV_KEY and index in items:
            value = items[index].split(b'\0', 1)[0].decode('utf-8', 'ignore').strip()
            return value or None
    return None

import os
from typing import List, Optional
from .apple_cid import image_content_identifier, video_content_identifier
from .base import LivePhotoParser
from .apple import AppleLivePhotoParser
from .android import AndroidLivePhotoParser
from .vivo import VivoLivePhotoParser



class LivePhotoService:
    def __init__(self):
        self.parsers: List[LivePhotoParser] = [
            AppleLivePhotoParser(),
            VivoLivePhotoParser()
        ]

    def get_content_identifier(self, file_path: str) -> Optional[str]:
        for parser in self.parsers:
            if parser.is_supported(file_path):
                cid = parser.parse(file_path)
                if cid:
                    return cid
        return None

    def is_live_pair(self, image_path: str, video_path: str) -> bool:
        # iPhone JPG + MOV Live Photos (older iPhones, or "Most Compatible")
        # carry a ContentIdentifier in both files; match on it rather than on
        # the file name, which the name-based parsers miss for upper-case .JPG.
        image_ext = os.path.splitext(image_path)[1].lower()
        video_ext = os.path.splitext(video_path)[1].lower()
        if image_ext in ('.jpg', '.jpeg') and video_ext == '.mov':
            cid = image_content_identifier(image_path)
            if cid:
                return cid == video_content_identifier(video_path)
        cid1 = self.get_content_identifier(image_path)
        cid2 = self.get_content_identifier(video_path)
        return bool(cid1 and cid2 and cid1 == cid2)

live_photo_service = LivePhotoService()

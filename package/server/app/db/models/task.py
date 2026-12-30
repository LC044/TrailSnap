from sqlalchemy import Column, String, Integer, JSON, DateTime, Text, ForeignKey, Index, text
from app.db.types import UUID, PortableJSON
from sqlalchemy.sql import func
from sqlalchemy.orm import validates
import enum
import uuid
from app.db.base import Base

class TaskStatus(str, enum.Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"

class TaskType(str, enum.Enum):
    SCAN_PANORAMA = "SCAN_PANORAMA"
    SCAN_FOLDER = "SCAN_FOLDER"
    REMOVE_GALLERY = "REMOVE_GALLERY"
    PROCESS_BASIC = "PROCESS_BASIC"  # Basic info, thumbnail, preview
    # PROCESS_IMAGE = "PROCESS_IMAGE"  # Deprecated or Full Legacy
    GENERATE_THUMBNAIL = "GENERATE_THUMBNAIL"
    EXTRACT_METADATA = "EXTRACT_METADATA" # Heavy metadata, geolocation
    CLASSIFY_IMAGE = "CLASSIFY_IMAGE"
    CLASSIFY_IMAGE_CLIP = "CLASSIFY_IMAGE_CLIP"
    RECOGNIZE_FACE = "RECOGNIZE_FACE"
    # Clustering is deliberately a separate type from RECOGNIZE_FACE: it is a
    # CPU-bound whole-library pass, so running it inline held the single 'face'
    # resource slot and blocked further recognition batches.
    CLUSTER_FACES = "CLUSTER_FACES"
    RECOGNIZE_TICKET = "RECOGNIZE_TICKET"
    REBUILD_METADATA = "REBUILD_METADATA"
    OCR = "OCR"
    VISUAL_DESCRIPTION = "VISUAL_DESCRIPTION"
    SIMILAR_PHOTO_CLUSTERING = "SIMILAR_PHOTO_CLUSTERING"
    FIND_DUPLICATE_PHOTOS = "FIND_DUPLICATE_PHOTOS"
    IMAGE_SCORE = "IMAGE_SCORE"
    IMAGE_EMBEDDING = "IMAGE_EMBEDDING"
    SCAN_ALBUM = "SCAN_ALBUM"
    ORGANIZE_PHOTOS = "ORGANIZE_PHOTOS"
    BATCH_RENAME = "BATCH_RENAME"
    BATCH_TIME_FROM_FILENAME = "BATCH_TIME_FROM_FILENAME"
    EXTRACT_EMOTION = "EXTRACT_EMOTION"
    DISCOVER_CHAPTERS = "DISCOVER_CHAPTERS"
    ASSOCIATE_JOURNEYS = "ASSOCIATE_JOURNEYS"
    RENDER_DAILY_FRAME = "RENDER_DAILY_FRAME"

# Tasks started explicitly by a user are allowed to run even when the same
# category is paused for the automatic photo-processing pipeline.
INTERACTIVE_TASK_PRIORITY = 10_000

DEFAULT_PRIORITIES = {
    TaskType.SCAN_PANORAMA: 96,
    TaskType.SCAN_ALBUM: 100,
    TaskType.SCAN_FOLDER: 100,
    TaskType.REMOVE_GALLERY: INTERACTIVE_TASK_PRIORITY,
    TaskType.PROCESS_BASIC: 99,
    TaskType.GENERATE_THUMBNAIL: 98,
    TaskType.EXTRACT_METADATA: 97,
    TaskType.REBUILD_METADATA: 96,
    TaskType.RECOGNIZE_FACE: 7,
    # Below RECOGNIZE_FACE so a fresh import round finishes recognising before
    # the clustering row is picked up. Priority alone is not enough (the two
    # types live in different category queues), hence the explicit defer guard
    # in ClusterFacesStrategy.
    TaskType.CLUSTER_FACES: 6,
    TaskType.CLASSIFY_IMAGE: 10,
    TaskType.CLASSIFY_IMAGE_CLIP: 8,
    TaskType.IMAGE_SCORE: 8,
    TaskType.IMAGE_EMBEDDING: 9,
    TaskType.OCR: 5,
    TaskType.RECOGNIZE_TICKET: 4,
    TaskType.VISUAL_DESCRIPTION: 1,
    TaskType.SIMILAR_PHOTO_CLUSTERING: 1000,
    TaskType.FIND_DUPLICATE_PHOTOS: 1000,
    TaskType.ORGANIZE_PHOTOS: 1000,
    TaskType.BATCH_RENAME: 1000,
    TaskType.BATCH_TIME_FROM_FILENAME: 1000,
    TaskType.EXTRACT_EMOTION: 6,
    TaskType.DISCOVER_CHAPTERS: 1000,
    TaskType.ASSOCIATE_JOURNEYS: 0,
    TaskType.RENDER_DAILY_FRAME: INTERACTIVE_TASK_PRIORITY,
}

CATEGORY_DESCRIPTION_MAP = {
    TaskType.SCAN_PANORAMA: "识别已拼接全景照片",
    TaskType.SCAN_FOLDER: '用于扫描文件夹中的文件',
    TaskType.REMOVE_GALLERY: '清理已移除外部图库的索引和缩略图',
    TaskType.PROCESS_BASIC: '用于基本文件处理',
    TaskType.GENERATE_THUMBNAIL: '用于生成缩略图',
    TaskType.EXTRACT_METADATA: '用于提取文件元数据（GPS位置、拍摄参数等）',
    TaskType.REBUILD_METADATA: '用于重建文件元数据',
    TaskType.RECOGNIZE_FACE: '用于识别图片中的人脸',
    TaskType.CLUSTER_FACES: '用于将识别出的人脸聚合成人物',
    TaskType.RECOGNIZE_TICKET: '用于识别火车票、飞机票等',
    TaskType.CLASSIFY_IMAGE: '用于场景分类',
    TaskType.CLASSIFY_IMAGE_CLIP: '使用可编辑描述进行 CLIP 多标签分类',
    TaskType.VISUAL_DESCRIPTION: '用于生成图片的视觉描述',
    TaskType.OCR: '用于识别图片中的文字',
    TaskType.SIMILAR_PHOTO_CLUSTERING: '用于相似照片聚类',
    TaskType.FIND_DUPLICATE_PHOTOS: '用于扫描重复照片',
    TaskType.IMAGE_SCORE: '使用已有中文 CLIP 向量补算缺失或过期的照片评分',
    TaskType.IMAGE_EMBEDDING: '用于生成图片的特征向量',
    TaskType.ORGANIZE_PHOTOS: '用于图片文件整理',
    TaskType.BATCH_RENAME: '用于批量重命名文件',
    TaskType.BATCH_TIME_FROM_FILENAME: '用于根据文件名提取时间并批量修改照片的拍摄时间和设备信息',
    TaskType.EXTRACT_EMOTION: '用于提取照片的主色调、亮度、饱和度及情绪色彩',
    TaskType.DISCOVER_CHAPTERS: '用于从照片时间与地点线索发现人生章节建议',
    TaskType.ASSOCIATE_JOURNEYS: '根据乘车时间和车站城市关联照片与记忆',
    TaskType.RENDER_DAILY_FRAME: '用于生成一日一帧回忆影片',
}

CATEGORY_NAME_MAP = {
    TaskType.SCAN_PANORAMA: "全景补识别",
    TaskType.SCAN_ALBUM: '扫描文件夹',
    TaskType.REMOVE_GALLERY: '移除图库',
    TaskType.GENERATE_THUMBNAIL: '生成缩略图',
    TaskType.PROCESS_BASIC: '基本处理',
    TaskType.EXTRACT_METADATA: '元数据提取',
    TaskType.RECOGNIZE_FACE: '人脸识别',
    TaskType.CLUSTER_FACES: '人脸聚类',
    TaskType.RECOGNIZE_TICKET: '车票识别',
    TaskType.CLASSIFY_IMAGE: '场景识别',
    TaskType.CLASSIFY_IMAGE_CLIP: 'CLIP 智能分类',
    TaskType.VISUAL_DESCRIPTION: '大模型智能分析',
    TaskType.OCR: '文字识别',
    TaskType.SIMILAR_PHOTO_CLUSTERING: '相似照片清理',
    TaskType.FIND_DUPLICATE_PHOTOS: '重复照片清理',
    TaskType.IMAGE_SCORE: '照片评分',
    TaskType.IMAGE_EMBEDDING: '图片特征提取',
    TaskType.ORGANIZE_PHOTOS: '图片文件整理',
    TaskType.BATCH_RENAME: '批量重命名',
    TaskType.BATCH_TIME_FROM_FILENAME: '修改拍摄信息',
    TaskType.EXTRACT_EMOTION: '色彩情绪提取',
    TaskType.DISCOVER_CHAPTERS: '发现人生章节',
    TaskType.ASSOCIATE_JOURNEYS: '关联行程照片',
    TaskType.RENDER_DAILY_FRAME: '一日一帧影片',
}

class Task(Base):
    __tablename__ = "tasks"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    type = Column(String(50), nullable=False)
    status = Column(String(20), default=TaskStatus.PENDING.value)
    priority = Column(Integer, default=0) # Higher number = Higher priority
    payload = Column(PortableJSON, nullable=True)
    result = Column(JSON, nullable=True)
    error = Column(Text, nullable=True)
    owner_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=True)
    photo_id = Column(UUID(as_uuid=True), ForeignKey("photos.id", ondelete="CASCADE"), index=True, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now(), server_default=func.now())
    
    # Progress tracking
    total_items = Column(Integer, default=0)
    processed_items = Column(Integer, default=0)
    attempt_count = Column(Integer, default=0, nullable=False)
    next_retry_at = Column(DateTime(timezone=True), nullable=True, index=True)

    __table_args__ = (
        Index('ix_tasks_status_priority_created', status, priority.desc(), created_at.asc()),
        Index('ix_tasks_type_status', 'type', 'status'),
        Index(
            'ix_tasks_pending_error_type', 'type', 'status', 'error', 'next_retry_at',
            sqlite_where=text("status = 'pending' AND error IS NOT NULL"),
            postgresql_where=text("status = 'pending' AND error IS NOT NULL AND length(error) <= 1024"),
        ),
        Index('ix_tasks_type_status_priority_created', type, status, priority.desc(), created_at.asc()),
    )

    @validates("payload")
    def _associate_photo(self, _key, payload):
        # Also runs for bulk_save_objects, which bypasses ORM insert events.
        # Scans/global jobs have no single photo yet and keep a nullable link.
        value = payload.get("photo_id") if isinstance(payload, dict) else None
        self.photo_id = uuid.UUID(str(value)) if value else None
        return payload

    def __str__(self):
        return f"Task(id: {self.id}, type: {self.type}, status: {self.status}, priority: {self.priority})"


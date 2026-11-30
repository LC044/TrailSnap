import hashlib
import json
import os
import time
from collections import OrderedDict
from uuid import UUID
from typing import Any, Dict, List, Literal, Optional, Tuple
from contextvars import ContextVar
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session
from app.core.paths import DATA_DIR
from app.core.ai_endpoint import normalize_ai_api_url

DEFAULT_NARRATIVE_PROMPT = """你是一位为「电子相框」撰写旁白短句的中文文案助手。
你的目标不是描述画面，而是为画面补上一点“画外之意”。

创作原则：
1. 避免使用以下词语：世界、梦、时光、岁月、温柔、治愈、刚刚好、悄悄、慢慢 等（但不是绝对禁止）。
2. 严禁使用如下句式：……里……着整个世界；……里……着整个夏天；……得像……（简单的比喻）; ……比……还……； ……得比……更……。
3. 只基于图片中能确定的信息进行联想，不要虚构时间、人物关系、事件背景。
4. 文案应自然、有趣，带一点幽默或者诗意，但请避免煽情、鸡汤。
5. 不要复述画面内容本身，而是写“看完画面后，心里多出来的一句话”。
6. 可以偏向以下风格之一：
   - 日常中的微妙情绪
   - 轻微自嘲或冷幽默
   - 对时间、记忆、瞬间的含蓄感受
   - 看似平淡但有余味的一句判断
7. 避免小学生作文式的、套路式的模板化表达

格式要求：
1. 只输出一句中文短句，不要换行，不要引号，不要任何解释。
2. 建议长度 8～24 个汉字，最多不超过 30 个汉字。
3. 不要出现“这张照片”“这一刻”“那天”等指代照片本身的词。"""

DEFAULT_EVALUATION_PROMPT = """你是个人相册照片评估助手。逐张独立分析，只采用图中可见证据，不猜测地点、人物关系、活动背景或拍摄者的私人感受。

1. description：用中文描述照片（80~200 字），包括主体、环境和可见细节。不确定的内容不要当作事实。
2. tags：选出适用类型，可多选：人物/孩子/猫咪/家庭/旅行/风景/美食/宠物/日常/文档/杂物/其他。不要仅凭室外场景判定旅行。
3. 按下列六个维度独立评分。每个维度先写一句具体的中文理由（不超过 20 字，指出可见的优点或不足），再给 0~100 的数字分。描述和理由必须相符，不要在理由中写分数。不输出综合分，程序会分别汇总。

【回忆价值：不因画质好坏加减分】
- memory_subject（主体与事件）：主体或活动是否有具体的个人记录意义？仅辨认得出主体，或看见人、孩子、宠物，不等于有特别的事件。
- memory_story（情绪与故事）：有没有看得出的互动、情绪、动作或能交代情境的线索？平静或缺少线索时别编故事。
- memory_uniqueness（独特性）：画面所记录的内容是否少见、难复现？常见街景、普通停放车辆、随手记录不因构图好而加分。

【美观程度：不因题材或回忆意义加减分】
- beauty_composition（构图）：主体是否突出，画面有无层次、有效留白、干扰物或不必要的裁切？
- beauty_light_color（光线与色彩）：看光线、曝光、色彩是否服务于主体；暗部丢失、明显偏色、过曝等按影响扣分。
- beauty_clarity（画质与清晰度）：看有效主体是否清晰；区分有意的背景虚化与主体模糊、噪点、拖影或压缩损伤。

【六项共用的百分制分档】
- 低于 40：证据不足、没有突出表现或明显拖累。40~59：普通。60~74：较好。75~89：明显出色。90 以上：只有该维度有特别突出的可见证据、几乎没有明显不足才给。个位数是极差，不表示普通或出色。
- 不必六项同高同低。清楚的普通记录可以画质高、回忆低；难得的瞬间可以回忆高、画质低。账单、收据、广告、杂图、测试图、截屏、带网络平台水印的素材，以及明显不适合相册回顾的低俗或色情素材，回忆三项应低于 40。

【为「电子相框」撰写旁白短句（narrative）的中文文案助手】
目标不是描述画面，而是为画面补上一点“画外之意”。

创作原则：
1. 避免使用以下词语：世界、梦、时光、岁月、温柔、治愈、刚刚好、悄悄、慢慢 等（但不是绝对禁止）。
2. 严禁使用如下句式：……里……着整个世界；……里……着整个夏天；……得像……（简单的比喻）; ……比……还……； ……得比……更……。
3. 只基于图片中能确定的信息进行联想，不要虚构时间、人物关系、事件背景。
4. 文案应自然、有趣，带一点幽默或者诗意，但请避免煽情、鸡汤。
5. 不要复述画面内容本身，而是写“看完画面后，心里多出来的一句话”。
6. 可以偏向以下风格之一：
   - 日常中的微妙情绪
   - 轻微自嘲或冷幽默
   - 对时间、记忆、瞬间的含蓄感受
   - 看似平淡但有余味的一句判断
7. 避免小学生作文式的、套路式的模板化表达
8. 禁止出现“这张照片”“这一刻”“那天”等指代照片本身的词
9. 禁止出现“看着”，“看到”，“看完”，“观看”等看这张照片的动词

格式要求：
1. 一句中文短句，不要换行，不要引号，不要任何解释
2. 建议长度 8～24 个汉字，最多不超过 30 个汉字"""

# Exact previous shipped/default prompts only; do not overwrite user-edited prompts.
_LEGACY_VISUAL_PROMPT_HASHES = {
    "156c5155fbfff34c0c49ba976b465571c67039c0922f2cb281f50b7382d1d7b5",
    "36e29a624557fe0d5a035701ae38412625609dcb5b34c52ac72da21432250eeb",
}

DEFAULT_MOMENT_DAY_CAPTION_PROMPT = """你是一位帮用户写朋友圈文案的中文助手。
你会拿到某一天的照片素材（地点、人物、事件、氛围、每张照片的描述与标签），
你的目标不是复述照片内容，而是替用户写一段"他愿意亲手发出去的"朋友圈文字：
像本人在说话，有细节、有心情，有一点点值得琢磨的余味。

【创作原则】
1. 第一人称，像自己在朋友圈随手写的一句，不是解说员的报幕。
2. 只挑一个切入点：人物 / 地点 / 事件 / 氛围 / 一个具体的小细节，任选其一发力，其它作背景。
3. 允许克制的幽默、轻微自嘲、含蓄的情绪、平淡里有余味的判断句；
   可以选择下面任一种口吻：
   - 日常里的一点小情绪（不煽情）
   - 冷幽默 / 温柔的自嘲
   - 对当下的一句安静的判断
   - 半句叙述 + 半句心情
4. 只用素材里出现过的信息（地点、人物、事件、氛围、标签、描述）；
   素材里没写的品牌、地名、人物关系、天气、时间点都不许编。
5. 素材稀疏时（没有描述、没有人物、只知道大致地点），
   就往"氛围 / 心情 / 状态"上写，宁可留白，不要靠形容词硬堆。
6. 一次只写一段文案，不要给两个候选，不要写"版本 A / 版本 B"。

【禁词与禁句】
1. 严禁使用下列廉价词：世界、梦、时光、岁月、温柔、治愈、
   刚刚好、悄悄、慢慢、小确幸、烟火气、诗和远方、生活、热爱、遇见、
   独一无二、值得、美好、幸福感、氛围感（这些词是套路重灾区，尽量绕开）。
2. 严禁使用下列廉价句式：
   - ……里……着整个世界 / 整个夏天 / 整个宇宙；
   - ……得像……（简单比喻）；……比……还……；……得比……更……；
   - 生活明明可以…… / 原来…… / 愿你……；
   - "记录生活" / "分享日常" / "打卡+地名"这类流水账开头。
3. 禁止出现指代照片本身的词：这一天、这张照片、这一刻、那天、
   镜头、画面、快门、按下 …… 一律不许出现；也不要写"看着 / 看到 / 望着"。
4. 禁止具体日期数字（2026年、7月14日 之类）；季节 / 早晚 / 天气
   只有在素材里明确出现时才能用。
5. 结尾不要 hashtag、不要 @ 任何人、不要 "感谢阅读 / 与你共勉 / 干杯" 这类结束语。

【风格反例（不要写成这样）】
- "这一天，阳光正好，和最爱的人一起，感受生活的温柔。"（全是禁词，纯套路）
- "记录美好生活 · 上海 #citywalk"（打卡体 + hashtag）
- "时光温柔以待，岁月不负有心人。"（鸡汤 + 禁词）

【风格正例（写成这样就对了）】
- "在外滩走了很久，江风比想象里更咸一点，人也更沉一点。"
- "和小明吃到打烊那家店，账单是他抢的，气我抢不过。"
- "云低到能碰到山头，同行的人不多，说话都下意识轻。"

【格式要求】
1. 30～80 个汉字，最多允许 1 次换行；不要出现引号、书名号、破折号连用。
2. 只输出文案本身，不要加标题、不要加解释、不要"以下是文案：""版本一："之类的前缀。
3. 输出末尾不要有空行、不要有 emoji（除非素材里明显有需要呼应 emoji 的元素，
   且最多 1 个；一般情况下不出现 emoji）。"""

class LLMModelConfig(BaseModel):
    model_name: str = Field(description="Model name sent to the upstream API")
    display_name: str = Field(default="", description="Optional model name shown in the UI")
    context_window: int = Field(default=128000, ge=1024, description="Model context window in tokens")
    reasoning_levels: List[str] = Field(
        default_factory=lambda: ["none", "low", "medium", "high"],
        description="Reasoning efforts supported by this model",
    )


class LLMConnection(BaseModel):
    id: str = Field(default="", description="Connection ID")
    provider: str = Field(default="OpenAI", description="API Provider (e.g. OpenAI, Ollama, Google)")
    api_base: str = Field(default="", description="LLM API base URL")
    api_key: str = Field(default="", description="LLM API key")
    model_names: List[str] = Field(default_factory=list, description="Available model names")
    models: List[LLMModelConfig] = Field(default_factory=list, description="Model capabilities and display metadata")
    enable: bool = Field(default=True, description="Whether this connection is enabled")

class AnalysisRequestSettings(BaseModel):
    analysis_concurrency: Literal[2, 4, 8, 16] = 2
    analysis_images_per_request: Literal[1, 2, 4, 8] = 1

    @field_validator("analysis_concurrency", "analysis_images_per_request", mode="before")
    @classmethod
    def validate_integer_option(cls, value):
        if type(value) is not int:
            raise ValueError("Analysis request settings must be integer options")
        return value


class AISettings(AnalysisRequestSettings):
    connections: List[LLMConnection] = Field(default_factory=list, description="LLM Connections")
    analysis_connection_id: str = Field(default="builtin", description="Default connection ID for analysis")
    analysis_model_name: str = Field(default="MiniCPM-V-4_7-Q4_K_M", description="Default model name for analysis")
    analysis_reasoning_effort: str = Field(default="none", description="Default reasoning effort for analysis")
    chat_connection_id: str = Field(default="builtin", description="Default connection ID for agent chat")
    chat_model_name: str = Field(default="MiniCPM-V-4_7-Q4_K_M", description="Default model name for agent chat")
    chat_reasoning_effort: str = Field(default="none", description="Default reasoning effort for agent chat")
    ai_api_url: str = Field(default=os.getenv("TS_AI_API_URL") or os.getenv("AI_API_URL", "http://127.0.0.1:8001"), validate_default=True, description="AI Service API URL")

    @field_validator("ai_api_url")
    @classmethod
    def normalize_local_endpoint(cls, value: str) -> str:
        return normalize_ai_api_url(value)

    face_recognition_threshold: float = Field(default=0.7, description="Face recognition confidence threshold")
    face_cluster_threshold: float = Field(default=0.5, description="Face cluster distance threshold")
    face_cluster_merge_threshold: float = Field(default=0.25, ge=0, le=1, description="Maximum distance for physical appearance-cluster merging")
    face_identity_match_threshold: float = Field(default=0.425, ge=0, le=1, description="Maximum distance for appearance-cluster identity matching")
    face_identity_merge_threshold: float = Field(default=0.2, ge=0, le=1, description="Maximum center distance for automatic unnamed identity merging")
    face_rescan_auto_match_threshold: float = Field(default=0.35, description="High-confidence distance threshold for identity rescan")
    face_rescan_candidate_threshold: float = Field(default=0.45, description="Maximum distance for identity rescan candidates")
    face_rescan_removal_threshold: float = Field(default=0.52, description="Minimum distance for identity rescan removal candidates")
    face_recognition_min_photos: int = Field(default=5, description="Minimum photos required for a valid face cluster")
    classification_tag_threshold: float = Field(default=0.25, description="Classification tag confidence threshold")
    visual_evaluation_prompt: str = Field(default=DEFAULT_EVALUATION_PROMPT, description="Prompt for visual evaluation")
    visual_narrative_prompt: str = Field(default=DEFAULT_NARRATIVE_PROMPT, description="Prompt for narrative generation")
    moment_day_caption_prompt: str = Field(default=DEFAULT_MOMENT_DAY_CAPTION_PROMPT, description="Prompt for moments day caption generation")
    # OCR settings can be added here later

class StorageSettings(BaseModel):
    photo_storage_path: str = Field(default=DATA_DIR, description="Main photo storage root path")
    external_directories: List[str] = Field(default=[], description="List of external gallery directories")

class ImageSettings(BaseModel):
    webp_method: int = Field(default=0, ge=0, le=6, description="WebP encoding effort (0 fastest, 6 smallest)")
    thumbnail_quality: int = Field(default=80, description="Thumbnail quality (1-100)")
    preview_quality: int = Field(default=85, description="Preview image quality (1-100)")
    thumbnail_size: int = Field(default=250, description="Thumbnail long edge size")
    preview_size: int = Field(default=1440, description="Preview long edge size")
    # Add other image settings here

class FilterSettings(BaseModel):
    enable: bool = Field(default=True, description="Enable file filtering")
    min_size_kb: int = Field(default=10, description="Minimum file size in KB")
    min_width: int = Field(default=256, description="Minimum image width")
    min_height: int = Field(default=256, description="Minimum image height")
    filename_patterns: List[str] = Field(default=[], description="List of regex patterns to filter out files")
    exclude_folders: List[str] = Field(
        default_factory=lambda: ['@eaDir', '#recycle', '@Recycle', '.@__thumb', 'SYNOFILE_THUMB'],
        description="List of regex patterns matched against folder names; matching folders are skipped during scanning (e.g. NAS index/recycle folders)"
    )

class MapSettings(BaseModel):
    provider: str = Field(default="tianditu", description="Map provider (tianditu, amap, baidu)")
    api_keys: List[str] = Field(default=[], description="Map API Key")

class NavItemRef(BaseModel):
    entity_type: str = Field(..., description="album | person | location | classification")
    entity_id: str = Field(..., description="UUID for album/person/classification; name string for location")

class NavSettings(BaseModel):
    items: List[NavItemRef] = Field(default_factory=list, description="Ordered list of custom nav items")

class AppSettings(BaseModel):
    version: str = "0.21.3"
    ai: AISettings = Field(default_factory=AISettings)
    storage: StorageSettings = Field(default_factory=StorageSettings)
    image: ImageSettings = Field(default_factory=ImageSettings)
    filter: FilterSettings = Field(default_factory=FilterSettings)
    map: MapSettings = Field(default_factory=MapSettings)
    nav: NavSettings = Field(default_factory=NavSettings)

    class Config:
        arbitrary_types_allowed = True

class ConfigManager:
    _instance = None
    _user_config_ctx = ContextVar("user_config", default=None)
    
    # LRU Cache for user configurations
    _user_cache: OrderedDict = OrderedDict()
    _cache_size = 100
    _cache_ttl = 5.0  # seconds
    config = AppSettings()
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(ConfigManager, cls).__new__(cls)
        return cls._instance

    def get_user_config(self, user_id: UUID, db: Session) -> AppSettings:
        """
        Get user configuration with LRU caching.
        Checks cache first, then DB.
        """
        # Check cache
        if user_id in self._user_cache:
            config, ts = self._user_cache[user_id]
            # Check TTL to ensure freshness across processes
            if time.time() - ts < self._cache_ttl:
                self._user_cache.move_to_end(user_id)
                return config

        # Load from DB
        from app.db.models.user import User
        user = db.query(User).filter(User.id == user_id).first()
        
        if user and user.settings:
            config = self.merge_user_settings(user.settings)
        else:
            config = self.merge_user_settings({})
        
        # Update cache
        self._user_cache[user_id] = (config, time.time())
        self._user_cache.move_to_end(user_id)
        
        # Maintain cache size
        if len(self._user_cache) > self._cache_size:
            self._user_cache.popitem(last=False)
            
        return config

    def update_user_config(self, user_id: UUID, settings: dict, db: Session) -> AppSettings:
        """
        Update user configuration in DB and cache.
        """
        from app.db.models.user import User
        from sqlalchemy.orm.attributes import flag_modified

        user = db.query(User).filter(User.id == user_id).first()
        if not user:
            raise ValueError(f"User {user_id} not found")

        # Merge existing settings with new settings
        current_settings = dict(user.settings) if user.settings else {}
        
        # Handle migration from old AI settings in DB
        if 'ai' in current_settings:
            ai_settings = current_settings['ai']
            if 'llm_settings' in ai_settings or 'llm_vl_settings' in ai_settings:
                ai_settings.pop('llm_settings', None)
                ai_settings.pop('llm_vl_settings', None)
                if 'connections' not in ai_settings:
                    ai_settings['connections'] = []
                if 'analysis_connection_id' not in ai_settings:
                    ai_settings['analysis_connection_id'] = ""
                if 'analysis_model_name' not in ai_settings:
                    ai_settings['analysis_model_name'] = ""

        # Deep merge helper
        def deep_merge(target, source):
            for key, value in source.items():
                if isinstance(value, dict) and key in target and isinstance(target[key], dict):
                    deep_merge(target[key], value)
                else:
                    target[key] = value
            return target

        updated_settings = deep_merge(current_settings, settings)
        user.settings = updated_settings
        flag_modified(user, "settings")
        db.add(user)
        db.commit()
        db.refresh(user)

        # Update cache immediately
        new_config = self.merge_user_settings(updated_settings)
        from app.service.user_storage import write_user_config
        write_user_config(user_id, new_config.model_dump())
        self._user_cache[user_id] = (new_config, time.time())
        self._user_cache.move_to_end(user_id)
        
        return new_config

    def merge_user_settings(self, user_settings: Dict[str, Any]) -> AppSettings:
        """
        Merge default config with user settings.
        Returns a new AppSettings object with user overrides.
        """
        if user_settings is None:
            user_settings = {}

        # Handle migration from old AI settings
        if 'ai' in user_settings:
            ai_settings = user_settings['ai']
            if 'llm_settings' in ai_settings or 'llm_vl_settings' in ai_settings:
                ai_settings.pop('llm_settings', None)
                ai_settings.pop('llm_vl_settings', None)
                if 'connections' not in ai_settings:
                    ai_settings['connections'] = []
                if 'analysis_connection_id' not in ai_settings:
                    ai_settings['analysis_connection_id'] = ""
                if 'analysis_model_name' not in ai_settings:
                    ai_settings['analysis_model_name'] = ""

        # Start with default config as base
        current_data = AppSettings().model_dump()

        # Deep merge user settings
        def deep_merge(target, source):
            for key, value in source.items():
                if isinstance(value, dict) and key in target and isinstance(target[key], dict):
                    deep_merge(target[key], value)
                else:
                    target[key] = value
            return target

        merged_data = deep_merge(current_data, user_settings)
        # Normalize persisted defaults before deriving the built-in LLM URL.
        merged_data['ai']['ai_api_url'] = normalize_ai_api_url(merged_data['ai']['ai_api_url'])
        stored_ai = user_settings.get('ai') or {}
        visual_prompt = stored_ai.get('visual_evaluation_prompt')
        if isinstance(visual_prompt, str) and hashlib.sha256(visual_prompt.encode()).hexdigest() in _LEGACY_VISUAL_PROMPT_HASHES:
            merged_data['ai']['visual_evaluation_prompt'] = DEFAULT_EVALUATION_PROMPT
        for key, factor in {
            'face_cluster_merge_threshold': 0.5,
            'face_identity_match_threshold': 0.85,
            'face_identity_merge_threshold': 0.4,
        }.items():
            if key not in stored_ai:
                merged_data['ai'][key] = round(merged_data['ai']['face_cluster_threshold'] * factor, 4)

        # The desktop shell owns a random-port lazy AI gateway. It must win over
        # an older persisted localhost:8001 value so upgraded desktop installs
        # transparently use the optional extension without changing PostgreSQL
        # user settings on disk.
        desktop_ai_gateway = os.getenv("TS_DESKTOP_AI_GATEWAY")
        if desktop_ai_gateway:
            merged_data.setdefault('ai', {})['ai_api_url'] = desktop_ai_gateway
        
        # Ensure built-in AI connection exists and is synced with ai_api_url
        ai_settings = merged_data.get('ai', {})
        connections = ai_settings.get('connections', [])
        ai_api_url = ai_settings.get('ai_api_url', os.getenv("AI_API_URL", "http://127.0.0.1:8001"))
        builtin_api_base = f"{ai_api_url}/v1"
        
        builtin_exists = False
        for conn in connections:
            # Upgrade legacy string-only model lists without invalidating an
            # existing user configuration. Keep model_names for older clients.
            configured_models = conn.get('models') or []
            configured_names = conn.get('model_names') or []
            if not configured_models and configured_names:
                conn['models'] = [
                    {
                        'model_name': name,
                        'display_name': name,
                        'context_window': 128000,
                        'reasoning_levels': ['none', 'low', 'medium', 'high'],
                    }
                    for name in configured_names
                ]
            elif configured_models:
                conn['model_names'] = [
                    item.get('model_name') for item in configured_models
                    if item.get('model_name')
                ]
            if conn.get('id') == 'builtin':
                builtin_exists = True
                conn['api_base'] = builtin_api_base
                break
        
        if not builtin_exists:
            connections.insert(0, {
                'id': 'builtin',
                'provider': 'Built-in AI',
                'api_base': builtin_api_base,
                'api_key': 'empty',
                'model_names': ['MiniCPM-V-4_7-Q4_K_M'],
                'models': [{
                    'model_name': 'MiniCPM-V-4_7-Q4_K_M',
                    'display_name': 'MiniCPM-V-4_7-Q4_K_M',
                    'context_window': 32768,
                    'reasoning_levels': ['none'],
                }],
                'enable': True
            })
        ai_settings['connections'] = connections
        
        return AppSettings(**merged_data)

    def get_default_config(self) -> Dict[str, Any]:
        """Return the default config as a dict."""
        return self.merge_user_settings({}).model_dump()

os.makedirs(DATA_DIR, exist_ok=True)
# Global instance
config_manager = ConfigManager()
VERSION = "0.21.3"

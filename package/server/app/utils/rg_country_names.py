#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""逆地理编码国家名归一化。

内置 CN.csv 的 country 列是中文国名（如「中国」），而通过 GeoNames 下载的
国家数据 country 列是 ISO 国家代码（如 ``KR``）。这里把代码统一映射成中文
国名，保证地点相册、筛选和 MCP 地点搜索在不同数据来源下表现一致。
"""
import json
from functools import lru_cache

from app.core.paths import COUNTRY_NAMES_ZH_FILE


@lru_cache(maxsize=1)
def _country_name_map() -> dict:
    try:
        with open(COUNTRY_NAMES_ZH_FILE, 'r', encoding='utf-8') as f:
            raw = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    return {
        str(code).strip().upper(): str(name).strip()
        for code, name in raw.items()
        if isinstance(code, str) and isinstance(name, str) and name.strip()
    }


def localize_country_name(value) -> str:
    """把两字母 ISO 国家代码转成中文国名；已是中文名或未知代码原样保留。"""
    text = (value or '').strip()
    if not text:
        return ''
    if len(text) == 2 and text.isascii() and text.isalpha():
        return _country_name_map().get(text.upper(), text)
    return text

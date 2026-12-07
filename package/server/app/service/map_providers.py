"""Map provider policies for the server-side map proxy (REQ-286).

TrailSnap loads every map resource through ``/api/system/map-proxy/{token}/...``
so that API keys stay on the server and the mobile App (served from
``http://localhost``) never talks to third-party hosts directly.  Each
provider below allow-lists the exact hosts and path shapes the web client
needs, so the proxy can never be used as an open relay.
"""

from __future__ import annotations

import re
from typing import Any, Literal

MapProvider = Literal["tianditu", "maptiler", "osm"]
SUPPORTED_PROVIDERS: tuple[str, ...] = ("tianditu", "maptiler", "osm")
MAPTILER_MODES: tuple[str, ...] = ("raster", "vector")
DEFAULT_MAPTILER_MAP_ID = "streets-v4"

MAPTILER_HOST = "api.maptiler.com"
OSM_TILE_HOST = "tile.openstreetmap.org"
NOMINATIM_HOST = "nominatim.openstreetmap.org"

# OSM tile and Nominatim usage policies require an identifying User-Agent.
PROXY_USER_AGENT = "TrailSnap-Map-Proxy/1.0 (+https://github.com/LC044/TrailSnap)"

MAP_ID_PATTERN = re.compile(r"^[A-Za-z0-9-]{1,64}$")

_MAP_ID = r"[A-Za-z0-9-]{1,64}"
_TILESET = r"[A-Za-z0-9_-]{1,64}"
_ZXY = r"\d{1,2}/\d{1,7}/\d{1,7}"

_MAPTILER_PATHS = tuple(
    re.compile(pattern)
    for pattern in (
        # standard (raster) tiles, e.g. maps/streets-v4/256/3/6/2.png
        rf"maps/{_MAP_ID}/256/{_ZXY}(?:@2x)?\.(?:png|jpg|jpeg|webp)",
        # map drawn locally (MapLibre): style, sprites, TileJSON, vector tiles, glyphs
        rf"maps/{_MAP_ID}/style\.json",
        rf"maps/{_MAP_ID}/sprite(?:@2x)?\.(?:json|png)",
        # current MapTiler styles keep shared sprites under sprites/<name>/
        rf"sprites/{_TILESET}/sprite(?:@2x)?\.(?:json|png)",
        rf"tiles/{_TILESET}/tiles\.json",
        # TileJSON tile URLs may come with or without a file extension
        rf"tiles/{_TILESET}/{_ZXY}(?:\.(?:pbf|png|jpg|jpeg|webp))?",
        r"fonts/[^/]{1,200}/\d{1,5}-\d{1,5}\.pbf",
        # place search and reverse geocoding
        r"geocoding/[^/]{1,300}\.json",
    )
)
_OSM_TILE_PATH = re.compile(rf"{_ZXY}\.png")
_NOMINATIM_PATHS = ("search", "reverse")


def normalize_provider(value: Any) -> str:
    return str(value or "tianditu").strip().lower()


def provider_keys(map_config: Any, provider: str | None = None) -> list[str]:
    """Return the non-empty server-side keys of ``provider`` (default: the configured one)."""
    provider = normalize_provider(
        provider or getattr(map_config, "provider", "tianditu")
    )
    if provider == "maptiler":
        raw = getattr(map_config, "maptiler_api_keys", None) or []
    elif provider == "tianditu":
        raw = getattr(map_config, "api_keys", None) or []
    else:
        raw = []
    return [str(key).strip() for key in raw if str(key).strip()]


def provider_requires_key(provider: str) -> bool:
    return provider in ("tianditu", "maptiler")


def maptiler_mode(map_config: Any) -> str:
    mode = (
        str(getattr(map_config, "maptiler_mode", "raster") or "raster").strip().lower()
    )
    return mode if mode in MAPTILER_MODES else "raster"


def maptiler_map_id(map_config: Any) -> str:
    map_id = str(getattr(map_config, "maptiler_map_id", "") or "").strip()
    return map_id if MAP_ID_PATTERN.fullmatch(map_id) else DEFAULT_MAPTILER_MAP_ID


def provider_for_host(host: str) -> str | None:
    host = host.lower()
    if host == MAPTILER_HOST:
        return "maptiler"
    if host in (OSM_TILE_HOST, NOMINATIM_HOST):
        return "osm"
    return None


def is_allowed_path(host: str, path: str) -> bool:
    """Whether ``path`` on a non-Tianditu ``host`` may be proxied."""
    host = host.lower()
    if ".." in path or path.startswith("/"):
        return False
    if host == MAPTILER_HOST:
        return any(pattern.fullmatch(path) for pattern in _MAPTILER_PATHS)
    if host == OSM_TILE_HOST:
        return bool(_OSM_TILE_PATH.fullmatch(path))
    if host == NOMINATIM_HOST:
        return path in _NOMINATIM_PATHS
    return False


def rewrite_maptiler_json(value: str, proxy_prefix: str, map_key: str | None) -> str:
    """Point MapTiler URLs inside style/TileJSON documents back at the proxy.

    MapTiler echoes the request key into every URL of a style or TileJSON
    document.  The key is removed before the document reaches the browser;
    the proxy adds it again when the follow-up requests come back.
    """
    value = value.replace(
        f"https://{MAPTILER_HOST}/", f"{proxy_prefix}/{MAPTILER_HOST}/"
    )
    if map_key:
        escaped = re.escape(map_key)
        value = re.sub(rf"\?key={escaped}&", "?", value)
        value = re.sub(rf"[?&]key={escaped}(?=[\"&#]|$)", "", value)
        value = value.replace(map_key, "server")
    return value

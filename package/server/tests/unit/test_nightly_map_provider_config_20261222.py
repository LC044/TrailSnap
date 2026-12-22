"""Coverage for the map provider policy helpers in ``app/service/map_providers.py``.

The map proxy introduced in REQ-286 / #554 only ever talks to three hosts
(tianditu, MapTiler, OSM) and resolves the per-provider settings through the
small helpers in this module.  The proxy path itself is covered by
``test_nightly_system_map_proxy_providers_20261205.py``, but the pure policy
helpers that pick the API keys, the MapTiler mode/map id and that strip the
secret key out of proxied JSON documents had no direct assertion: a silent
regression there would hand out the wrong key, serve the wrong style, or leak
the server-side MapTiler key to the browser.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.service.map_providers import (
    DEFAULT_MAPTILER_MAP_ID,
    NOMINATIM_HOST,
    OSM_TILE_HOST,
    MAPTILER_HOST,
    maptiler_map_id,
    maptiler_mode,
    normalize_provider,
    provider_for_host,
    provider_keys,
    provider_requires_key,
    rewrite_maptiler_json,
)


pytestmark = [pytest.mark.smoke, pytest.mark.module_system]


def _map_config(**overrides) -> SimpleNamespace:
    config = SimpleNamespace(
        provider="tianditu",
        api_keys=[],
        maptiler_api_keys=[],
        maptiler_mode="raster",
        maptiler_map_id=DEFAULT_MAPTILER_MAP_ID,
    )
    for key, value in overrides.items():
        setattr(config, key, value)
    return config


def test_provider_keys_selects_the_key_list_of_the_active_provider():
    config = _map_config(api_keys=["  tianditu-key  "], maptiler_api_keys=["maptiler-key"])

    assert provider_keys(config) == ["tianditu-key"]
    assert provider_keys(config, provider="maptiler") == ["maptiler-key"]


def test_provider_keys_drops_blank_entries_and_ignores_keys_for_keyless_providers():
    config = _map_config(api_keys=["", "   ", "keep"], maptiler_api_keys=["also-keep"])

    assert provider_keys(config) == ["keep"]
    assert provider_keys(config, provider="osm") == []
    assert provider_keys(config, provider="unknown-provider") == []


def test_provider_keys_ignores_blank_or_unknown_provider_names():
    config = _map_config(provider="  ", api_keys=["tianditu-key"])

    # A blank provider name normalizes to an empty string, which matches no
    # known provider and therefore exposes no keys at all.
    assert provider_keys(config) == []
    assert provider_keys(config, provider="unknown") == []
    assert normalize_provider(None) == "tianditu"
    assert normalize_provider(" MapTiler ") == "maptiler"


def test_provider_requires_key_only_for_keyed_providers():
    assert provider_requires_key("tianditu") is True
    assert provider_requires_key("maptiler") is True
    assert provider_requires_key("osm") is False
    assert provider_requires_key("nonsense") is False


def test_maptiler_mode_falls_back_to_raster_for_unknown_values():
    assert maptiler_mode(_map_config(maptiler_mode="vector")) == "vector"
    assert maptiler_mode(_map_config(maptiler_mode="  VECTOR ")) == "vector"
    assert maptiler_mode(_map_config(maptiler_mode="satellite")) == "raster"
    assert maptiler_mode(_map_config(maptiler_mode="")) == "raster"
    assert maptiler_mode(SimpleNamespace()) == "raster"


def test_maptiler_map_id_keeps_valid_ids_and_rejects_unsafe_ones():
    assert maptiler_map_id(_map_config(maptiler_map_id="streets-v4")) == "streets-v4"
    assert maptiler_map_id(_map_config(maptiler_map_id="custom-map-2")) == "custom-map-2"
    # Underscores, path separators and over-long ids are not valid MapTiler ids.
    assert maptiler_map_id(_map_config(maptiler_map_id="streets_v4")) == DEFAULT_MAPTILER_MAP_ID
    assert maptiler_map_id(_map_config(maptiler_map_id="../etc/passwd")) == DEFAULT_MAPTILER_MAP_ID
    assert maptiler_map_id(_map_config(maptiler_map_id="a" * 65)) == DEFAULT_MAPTILER_MAP_ID
    assert maptiler_map_id(_map_config(maptiler_map_id="")) == DEFAULT_MAPTILER_MAP_ID


def test_provider_for_host_maps_only_the_three_proxied_hosts():
    assert provider_for_host(MAPTILER_HOST) == "maptiler"
    assert provider_for_host("API.MAPTILER.COM") == "maptiler"
    assert provider_for_host(OSM_TILE_HOST) == "osm"
    assert provider_for_host(NOMINATIM_HOST) == "osm"
    assert provider_for_host("evil.example.com") is None


def test_rewrite_maptiler_json_hides_the_server_key_and_points_urls_at_the_proxy():
    document = (
        '{"sources":[{"url":"https://api.maptiler.com/maps/streets-v4/tiles.json?key=SECRET"}],'
        '"tiles":["https://api.maptiler.com/maps/streets-v4/256/1/2/3.png?key=SECRET&x=1"]}'
    )

    rewritten = rewrite_maptiler_json(document, "/api/system/map-proxy/token", "SECRET")

    assert "SECRET" not in rewritten
    assert "/api/system/map-proxy/token/api.maptiler.com/maps/streets-v4/tiles.json" in rewritten
    assert "/api/system/map-proxy/token/api.maptiler.com/maps/streets-v4/256/1/2/3.png" in rewritten


def test_rewrite_maptiler_json_keeps_documents_untouched_without_a_key():
    document = '{"url":"https://api.maptiler.com/maps/streets-v4/style.json"}'

    rewritten = rewrite_maptiler_json(document, "/api/system/map-proxy/token", None)

    assert rewritten == '{"url":"/api/system/map-proxy/token/api.maptiler.com/maps/streets-v4/style.json"}'



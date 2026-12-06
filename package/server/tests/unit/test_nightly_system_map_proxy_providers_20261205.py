"""MapTiler / OpenStreetMap map providers (REQ-286, 2026-12-05).

The map proxy now also serves MapTiler and OpenStreetMap so that users
outside mainland China (where Tianditu answers HTTP 418) can use the maps.
The same rules as for Tianditu apply:

* only allow-listed hosts and path shapes are forwarded (no open relay);
* only the provider the user selected may be used with their map token;
* the MapTiler key is injected on the server, client-supplied keys are
  dropped, and no response (style / TileJSON) ever contains the key;
* OpenStreetMap needs no key and identifies TrailSnap with a User-Agent, as
  the OSM tile and Nominatim usage policies require.
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app.api import settings as settings_api
from app.api import system as system_api
from app.service import map_providers

pytestmark = [pytest.mark.smoke]

FAKE_KEY = "test-maptiler-key"


class AsyncMock(MagicMock):
    async def __call__(self, *args, **kwargs):
        return super().__call__(*args, **kwargs)


def _request(host: str, path: str, query: bytes = b"") -> Request:
    return Request(
        {
            "type": "http",
            "method": "GET",
            "scheme": "http",
            "server": ("localhost", 8000),
            "path": f"/api/system/map-proxy/map-token/{host}/{path}",
            "query_string": query,
            "headers": [(b"host", b"nas.example:3180"), (b"accept-language", b"zh-CN")],
        }
    )


def _upstream(status=200, content_type="image/png", body=b"tile-bytes"):
    response = SimpleNamespace(
        status=status,
        headers={"Content-Type": content_type},
        charset=None,
        read=AsyncMock(return_value=body),
    )
    context = MagicMock()
    context.__aenter__ = AsyncMock(return_value=response)
    context.__aexit__ = AsyncMock(return_value=False)
    session = MagicMock()
    session.__aenter__ = AsyncMock(return_value=session)
    session.__aexit__ = AsyncMock(return_value=False)
    session.get = MagicMock(return_value=context)
    return session


def _config(provider="maptiler", keys=(FAKE_KEY,), mode="raster", map_id="streets-v2"):
    return SimpleNamespace(
        map=SimpleNamespace(
            provider=provider,
            api_keys=["tianditu-test-key"],
            maptiler_api_keys=list(keys),
            maptiler_mode=mode,
            maptiler_map_id=map_id,
        )
    )


def _proxy(host, path, config, session=None, query=b""):
    session = session or _upstream()
    with patch.object(system_api, "_map_user_id", return_value="user-1"), patch.object(
        system_api.config_manager, "get_user_config", return_value=config
    ), patch.object(
        system_api.aiohttp, "ClientSession", MagicMock(return_value=session)
    ):
        response = asyncio.run(
            system_api.proxy_server_tianditu_resource(
                "map-token", host, path, _request(host, path, query), db=MagicMock()
            )
        )
    return response, session


# ---------------------------------------------------------------------------
# allow-list
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "host,path",
    [
        ("api.maptiler.com", "maps/streets-v2/256/3/6/2.png"),
        ("api.maptiler.com", "maps/satellite/256/12/3400/1500.jpg"),
        ("api.maptiler.com", "maps/my-custom-map-01/style.json"),
        ("api.maptiler.com", "maps/streets-v2/sprite@2x.json"),
        ("api.maptiler.com", "tiles/v3/tiles.json"),
        ("api.maptiler.com", "tiles/v3/14/13500/6200.pbf"),
        # paths seen live in current MapTiler styles (2026-12)
        ("api.maptiler.com", "sprites/general/sprite.json"),
        ("api.maptiler.com", "sprites/general/sprite@2x.png"),
        ("api.maptiler.com", "tiles/v3/3/5/3"),
        ("api.maptiler.com", "tiles/terrain-rgb-v2/3/6/2"),
        ("api.maptiler.com", "fonts/Noto Sans Regular/0-255.pbf"),
        ("api.maptiler.com", "geocoding/北京.json"),
        ("api.maptiler.com", "geocoding/116.39,39.9.json"),
        ("tile.openstreetmap.org", "5/26/12.png"),
        ("nominatim.openstreetmap.org", "search"),
        ("nominatim.openstreetmap.org", "reverse"),
    ],
)
def test_allowed_provider_paths(host, path):
    assert map_providers.is_allowed_path(host, path)


@pytest.mark.parametrize(
    "host,path",
    [
        ("api.maptiler.com", "accounts/me"),
        ("api.maptiler.com", "maps/streets-v2/../../accounts"),
        ("api.maptiler.com", "maps/bad id/style.json"),
        ("api.maptiler.com", "data/123/features.json"),
        ("api.maptiler.com", "sprites/../maps/x/sprite.json"),
        ("api.maptiler.com", "tiles/v3/3/5/3.exe"),
        ("tile.openstreetmap.org", "5/26/12.png/../../x"),
        ("tile.openstreetmap.org", "cgi-bin/export"),
        ("nominatim.openstreetmap.org", "details"),
        ("example.com", "5/26/12.png"),
    ],
)
def test_other_paths_are_rejected(host, path):
    assert not map_providers.is_allowed_path(host, path)


def test_proxy_rejects_paths_outside_the_allow_list_before_any_request():
    session = _upstream()
    with pytest.raises(HTTPException) as error:
        _proxy("api.maptiler.com", "accounts/me", _config(), session)
    assert error.value.status_code == 404
    session.get.assert_not_called()


def test_proxy_refuses_a_provider_the_user_did_not_select():
    with pytest.raises(HTTPException) as error:
        _proxy("tile.openstreetmap.org", "5/26/12.png", _config(provider="maptiler"))
    assert error.value.status_code == 403


def test_tianditu_hosts_keep_the_original_proxy():
    with patch.object(
        system_api, "_proxy_tianditu_resource", AsyncMock(return_value="tdt")
    ) as tdt:
        result = asyncio.run(
            system_api.proxy_server_tianditu_resource(
                "map-token",
                "t0.tianditu.gov.cn",
                "DataServer",
                _request("t0.tianditu.gov.cn", "DataServer"),
                db=MagicMock(),
            )
        )
    assert result == "tdt"
    tdt.assert_called_once()


# ---------------------------------------------------------------------------
# keys
# ---------------------------------------------------------------------------


def test_maptiler_key_is_injected_and_client_keys_are_dropped():
    response, session = _proxy(
        "api.maptiler.com",
        "maps/streets-v2/256/3/6/2.png",
        _config(),
        query=b"key=client-value",
    )
    sent = session.get.call_args.kwargs
    assert response.status_code == 200
    assert ("key", FAKE_KEY) in sent["params"]
    assert ("key", "client-value") not in sent["params"]
    assert sent["headers"]["User-Agent"] == map_providers.PROXY_USER_AGENT
    assert response.headers["cache-control"] == "private, max-age=86400"


def test_maptiler_without_key_is_reported_as_missing():
    with pytest.raises(HTTPException) as error:
        _proxy("api.maptiler.com", "maps/streets-v2/256/3/6/2.png", _config(keys=()))
    assert error.value.status_code == 400
    assert error.value.detail == "Map API Key is missing"


def test_style_and_tilejson_point_back_to_the_proxy_without_the_key():
    style = {
        "sources": {
            "openmaptiles": {
                "type": "vector",
                "url": f"https://api.maptiler.com/tiles/v3/tiles.json?key={FAKE_KEY}",
            }
        },
        "glyphs": f"https://api.maptiler.com/fonts/{{fontstack}}/{{range}}.pbf?key={FAKE_KEY}",
        "sprite": f"https://api.maptiler.com/maps/streets-v2/sprite?key={FAKE_KEY}&mtsid=abc",
    }
    session = _upstream(
        content_type="application/json", body=json.dumps(style).encode()
    )
    response, _ = _proxy(
        "api.maptiler.com",
        "maps/streets-v2/style.json",
        _config(mode="vector"),
        session,
    )

    text = response.body.decode()
    assert FAKE_KEY not in text
    data = json.loads(text)
    prefix = "http://nas.example:3180/api/system/map-proxy/map-token/api.maptiler.com/"
    assert data["sources"]["openmaptiles"]["url"] == prefix + "tiles/v3/tiles.json"
    assert data["glyphs"] == prefix + "fonts/{fontstack}/{range}.pbf"
    assert data["sprite"] == prefix + "maps/streets-v2/sprite?mtsid=abc"


def test_errors_are_not_cached():
    session = _upstream(
        status=403, content_type="application/json", body=b'{"message":"Invalid key"}'
    )
    response, _ = _proxy(
        "api.maptiler.com", "maps/streets-v2/256/3/6/2.png", _config(), session
    )
    assert response.status_code == 403
    assert response.headers["cache-control"] == "no-store"


def test_osm_needs_no_key_and_identifies_trailsnap():
    response, session = _proxy(
        "tile.openstreetmap.org", "5/26/12.png", _config(provider="osm", keys=())
    )
    sent = session.get.call_args.kwargs
    assert response.status_code == 200
    assert session.get.call_args.args[0] == "https://tile.openstreetmap.org/5/26/12.png"
    assert all(name != "key" for name, _ in sent["params"])
    assert sent["headers"]["User-Agent"] == map_providers.PROXY_USER_AGENT
    assert sent["headers"]["Accept-Language"] == "zh-CN"


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        # Starlette hands over {path} already decoded: "#" and "?" must not
        # turn into a fragment or query string upstream.
        (
            "geocoding/Cafe #1.json",
            "https://api.maptiler.com/geocoding/Cafe%20%231.json",
        ),
        ("geocoding/why?.json", "https://api.maptiler.com/geocoding/why%3F.json"),
        ("geocoding/100%.json", "https://api.maptiler.com/geocoding/100%25.json"),
        (
            "geocoding/白马寺.json",
            "https://api.maptiler.com/geocoding/%E7%99%BD%E9%A9%AC%E5%AF%BA.json",
        ),
        (
            "maps/streets-v4/256/3/6/2.png",
            "https://api.maptiler.com/maps/streets-v4/256/3/6/2.png",
        ),
    ],
)
def test_upstream_path_is_encoded(path, expected):
    response, session = _proxy("api.maptiler.com", path, _config())
    assert response.status_code == 200
    assert session.get.call_args.args[0] == expected


def test_upstream_failure_becomes_502():
    session = _upstream()
    session.get = MagicMock(side_effect=system_api.aiohttp.ClientError("boom"))
    with pytest.raises(HTTPException) as error:
        _proxy(
            "tile.openstreetmap.org",
            "5/26/12.png",
            _config(provider="osm", keys=()),
            session,
        )
    assert error.value.status_code == 502


# ---------------------------------------------------------------------------
# /api/settings/map/runtime and /map/test-key
# ---------------------------------------------------------------------------


def _user():
    return SimpleNamespace(id="user-1")


def _runtime(config):
    with patch.object(
        settings_api.config_manager, "get_user_config", return_value=config
    ), patch.object(
        settings_api.security, "create_access_token", return_value="map-token"
    ):
        return settings_api.get_map_runtime(db=MagicMock(), current_user=_user())


def test_runtime_for_osm_needs_no_key():
    result = _runtime(_config(provider="osm", keys=()))
    assert result.data == {"provider": "osm", "access_token": "map-token"}


def test_runtime_for_maptiler_returns_display_options_but_never_the_key():
    result = _runtime(_config(mode="vector", map_id="my-custom-map"))
    assert result.data == {
        "provider": "maptiler",
        "access_token": "map-token",
        "mode": "vector",
        "map_id": "my-custom-map",
    }
    assert FAKE_KEY not in str(result.data)


def test_runtime_falls_back_to_safe_display_options():
    result = _runtime(_config(mode="3d", map_id="../../accounts"))
    assert result.data["mode"] == "raster"
    assert result.data["map_id"] == "streets-v4"


def test_runtime_for_maptiler_without_key_is_missing():
    with pytest.raises(HTTPException) as error:
        _runtime(_config(keys=()))
    assert error.value.detail == "Map API Key is missing"


def test_runtime_rejects_unknown_providers():
    with pytest.raises(HTTPException) as error:
        _runtime(_config(provider="baidu"))
    assert error.value.status_code == 400


def test_maptiler_key_test_runs_from_the_server():
    response = MagicMock(ok=True, status_code=200)
    response.json.return_value = {"features": [{"place_name": "北京"}]}
    with patch.object(settings_api.requests, "get", return_value=response) as request:
        result = settings_api.test_map_key(
            settings_api.MapKeyTestRequest(
                api_key=f" {FAKE_KEY} ", provider="maptiler"
            ),
            current_user=_user(),
        )
    assert result.data == {"valid": True}
    assert request.call_args.kwargs["params"]["key"] == FAKE_KEY
    assert request.call_args.args[0].startswith("https://api.maptiler.com/geocoding/")


def test_invalid_maptiler_key_is_reported():
    response = MagicMock(ok=False, status_code=403)
    with patch.object(settings_api.requests, "get", return_value=response):
        result = settings_api.test_map_key(
            settings_api.MapKeyTestRequest(api_key=FAKE_KEY, provider="maptiler"),
            current_user=_user(),
        )
    assert result.data["valid"] is False


def test_key_test_for_osm_is_refused():
    with pytest.raises(HTTPException) as error:
        settings_api.test_map_key(
            settings_api.MapKeyTestRequest(api_key="anything", provider="osm"),
            current_user=_user(),
        )
    assert error.value.status_code == 400

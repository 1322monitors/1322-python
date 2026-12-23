"""The final WebSocket URL, the handshake headers and the REST call behind them.

One test per source, against a scripted session (no network). Responses are in
the documented shape (https://1322.io/docs); every key is a placeholder.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any
from urllib.parse import parse_qs, urlsplit

import aiohttp
import pytest

from client1322 import Client
from client1322.exceptions import ConfigurationError
from client1322.platforms._base import with_ws_key

from _fakes import FakeSession, FakeWebSocket

API_KEY = "rest-api-key"

INSTAGRAM_DASHBOARD = {
    "server_id": "1000000000000000001",
    "status": "active",
    "max_tracked": 5,
    "ws_enabled": True,
    "ws_url": "wss://1322.io/ig_0a1b2c3d",
    "ws_key": "ig-ws-key",
    "tracked": [{"handle": "examplebrand", "display_name": "Example Brand", "added_at": None}],
}
TRUTH_DASHBOARD = {
    "server_id": "1000000000000000001",
    "status": "active",
    "max_tracked": 5,
    "ws_enabled": True,
    "ws_url": "wss://truth.1322.io/truth_0a1b2c",
    "ws_key": "truth-ws-key",
    "tracked": [{"handle": "examplecampaign"}],
}
NEWS_DASHBOARD = {
    "server_id": "1000000000000000001",
    "status": "active",
    "max_feeds": 30,
    "ws_enabled": True,
    "ws_url": "wss://newsfeed.1322.io/news_0a1b2c3d",
    "ws_key": "news-ws-key",
    "feeds": [{"name": "BBC News", "subscribed_at": ""}],
    "available_feeds": ["BBC News", "NYPost"],
}
BINANCE_WS_STATUS = {
    "tenant_id": "example",
    "ws_enabled": True,
    "ws_key": "ws_example",
    "ws_path": "/ws/0a1b2c3d",
    "ws_url": "wss://binance.1322.io/ws/0a1b2c3d?key=ws_example",
}


def connect(platform: str, rest: list[dict[str, Any]] | None = None, **kwargs: Any) -> FakeSession:
    """Open the stream once against a scripted session and return that session."""

    async def run() -> FakeSession:
        session = FakeSession(ws_script=[FakeWebSocket([])], rest_script=[(200, body) for body in rest or []])
        client = Client(platform=platform, api_key=API_KEY, session=session, auto_reconnect=False, **kwargs)
        async with client:
            async for _event in client.stream():
                pass
        return session

    return asyncio.run(run())


@pytest.mark.parametrize(
    ("platform", "body", "rest_url", "auth", "ws_url"),
    [
        (
            "instagram",
            INSTAGRAM_DASHBOARD,
            "https://1322.io/v1/dashboard",
            {"Authorization": f"Bearer {API_KEY}"},
            "wss://1322.io/ig_0a1b2c3d?key=ig-ws-key",
        ),
        (
            "truth",
            TRUTH_DASHBOARD,
            "https://truth.1322.io/v1/dashboard",
            {"X-Api-Key": API_KEY},
            "wss://truth.1322.io/truth_0a1b2c?key=truth-ws-key",
        ),
        (
            "news",
            NEWS_DASHBOARD,
            "https://newsfeed.1322.io/v1/dashboard",
            {"X-Api-Key": API_KEY},
            "wss://newsfeed.1322.io/news_0a1b2c3d?key=news-ws-key",
        ),
        (
            "binance",
            BINANCE_WS_STATUS,
            "https://binance.1322.io/v1/ws/status",
            {"X-Api-Key": API_KEY},
            "wss://binance.1322.io/ws/0a1b2c3d?key=ws_example",
        ),
    ],
)
def test_url_and_ws_key_are_read_from_the_account(platform, body, rest_url, auth, ws_url):
    session = connect(platform, [body])
    assert [(c["method"], c["url"], c["headers"]) for c in session.request_calls] == [("GET", rest_url, auth)]
    assert session.ws_connect_calls == [{"url": ws_url, "headers": {}}]
    # The key appears once, and it is never the API key.
    assert parse_qs(urlsplit(ws_url).query)["key"] == [body["ws_key"]]
    assert API_KEY not in session.ws_connect_calls[0]["url"]


@pytest.mark.parametrize(
    ("platform", "host"),
    [("instagram", "1322.io"), ("truth", "truth.1322.io"), ("news", "newsfeed.1322.io"), ("binance", "binance.1322.io")],
)
def test_explicit_values_need_no_rest_call(platform, host):
    cases = [
        ({"ws_path": "mine", "ws_key": "k&1"}, f"wss://{host}/mine?key=k%261"),
        ({"ws_path": "/mine", "ws_key": "k"}, f"wss://{host}/mine?key=k"),
        ({"ws_url": f"wss://{host}/mine", "ws_key": "k"}, f"wss://{host}/mine?key=k"),
        ({"ws_url": f"wss://{host}/mine?key=copied", "ws_key": "k"}, f"wss://{host}/mine?key=copied"),
        ({"ws_url": f"wss://{host}/mine?key=copied"}, f"wss://{host}/mine?key=copied"),
        ({"ws_url": "wss://proxy.example.test/feed"}, "wss://proxy.example.test/feed"),
    ]
    for kwargs, expected in cases:
        session = connect(platform, **kwargs)
        assert session.request_calls == []
        assert session.ws_connect_calls[0]["url"] == expected


def test_a_path_without_a_key_reads_the_key():
    session = connect("truth", [TRUTH_DASHBOARD], ws_path="truth_mine")
    assert session.ws_connect_calls[0]["url"] == "wss://truth.1322.io/truth_mine?key=truth-ws-key"


@pytest.mark.parametrize("platform", ["instagram", "truth", "news", "binance"])
def test_an_account_without_websocket_delivery_gets_a_clear_error(platform):
    with pytest.raises(ConfigurationError, match="no WebSocket URL or WS key"):
        connect(platform, [{"ws_enabled": False, "ws_url": "", "ws_path": "", "ws_key": ""}])


def test_x_sends_the_key_as_a_header():
    for tier in ("normal", "ultimate"):
        session = connect("x", tier=tier)
        assert session.ws_connect_calls == [
            {"url": f"wss://ws.{tier}.1322.io/ws/{tier}", "headers": {"X-API-Key": API_KEY}}
        ]


def test_youtube_uses_ws_url_as_given_and_sends_no_api_key():
    url = "wss://youtube.1322.io/yt_0a1b2c?key=yt-ws-key"
    assert connect("youtube", ws_url=url).ws_connect_calls == [{"url": url, "headers": {}}]


def test_tiktok_sends_the_ws_key_as_a_header_only():
    session = connect("tiktok", [{"enabled": True, "path": "/ws/0123456789abcdef0123456789abcdef"}], ws_key="tt-ws-key")
    assert session.request_calls[0]["url"] == "https://tiktok.1322.io/v1/ws/status"
    assert session.ws_connect_calls == [
        {"url": "wss://tiktok.1322.io/ws/0123456789abcdef0123456789abcdef", "headers": {"X-WS-Key": "tt-ws-key"}}
    ]


def test_fomo_uses_its_one_key():
    session = connect("fomo", [{"ws_url": "wss://fomo.1322.io/fomo_0a1b2c", "ws_key": API_KEY}])
    assert session.ws_connect_calls == [{"url": f"wss://fomo.1322.io/fomo_0a1b2c?key={API_KEY}", "headers": {}}]


def test_with_ws_key_keeps_other_parameters_and_never_adds_a_second_key():
    assert with_ws_key("wss://example.test/a?b=1", "k&v") == "wss://example.test/a?b=1&key=k%26v"
    assert with_ws_key("wss://example.test/a?key=old", "new") == "wss://example.test/a?key=old"


def test_the_ws_key_does_not_reach_the_logs(caplog):
    async def run() -> None:
        error = aiohttp.ClientConnectionError("cannot open wss://1322.io/ig_0a1b2c3d?key=ig-ws-key")
        session = FakeSession(ws_script=[error, FakeWebSocket([])], rest_script=[(200, INSTAGRAM_DASHBOARD)] * 2)
        for _ in range(2):
            async with Client(platform="instagram", api_key=API_KEY, session=session, auto_reconnect=False) as client:
                async for _event in client.stream():
                    pass

    with caplog.at_level(logging.DEBUG, logger="client1322"):
        asyncio.run(run())
    assert "connection lost" in caplog.text and "connected to" in caplog.text
    assert "ig-ws-key" not in caplog.text


def test_dashboard_helpers_exist_for_instagram_and_truth():
    async def run(platform: str, body: dict[str, Any]) -> tuple[Any, FakeSession]:
        session = FakeSession(rest_script=[(200, body)])
        async with Client(platform=platform, api_key=API_KEY, session=session) as client:
            return await client.dashboard(), session

    for platform, body, url in [
        ("instagram", INSTAGRAM_DASHBOARD, "https://1322.io/v1/dashboard"),
        ("truth", TRUTH_DASHBOARD, "https://truth.1322.io/v1/dashboard"),
    ]:
        result, session = asyncio.run(run(platform, body))
        assert result == body
        assert session.request_calls[0]["url"] == url

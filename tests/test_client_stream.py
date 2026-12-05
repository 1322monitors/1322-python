"""End-to-end Client.stream()/REST behavior against a fake aiohttp session.

No real socket is opened. This exercises the exact code path a real
connection would use (BaseAdapter.stream()'s reconnect loop, JSON decoding,
and per-platform parsing dispatch), just with a scripted transport -- the
same approach used for the post-install smoke test in scripts/smoke_test.py.
"""

from __future__ import annotations

import asyncio
import json

import aiohttp
import pytest

from client1322 import Client
from client1322.exceptions import APIError
from client1322.platforms.x import MiniTweetUpdate

from _fakes import FakeSession, FakeWebSocket, FakeWSMessage

MINI_TWEET_FRAME = {
    "id": "evt1",
    "type": "tweet.mini.update",
    "source": "1322",
    "tweet": {
        "id": "1",
        "type": "TWEET",
        "created_at": 1700000000000,
        "author": {"id": "1", "handle": "someone"},
        "subtweet": None,
        "reply": None,
        "quoted": None,
        "body": {"text": "hi", "urls": [], "mentions": []},
        "media": {"images": [], "videos": [], "thumbnails": [], "proxied": None},
    },
}


def _text_message(payload: dict) -> FakeWSMessage:
    return FakeWSMessage(type=aiohttp.WSMsgType.TEXT, data=json.dumps(payload))


def test_stream_yields_parsed_events_then_stops_without_auto_reconnect():
    async def run() -> list:
        ws = FakeWebSocket([_text_message(MINI_TWEET_FRAME), _text_message(MINI_TWEET_FRAME)])
        session = FakeSession(ws_script=[ws])
        client = Client(
            platform="x",
            api_key="test-key",
            session=session,
            auto_reconnect=False,
        )
        events = []
        async with client:
            async for event in client.stream():
                events.append(event)
        return events

    events = asyncio.run(run())
    assert len(events) == 2
    assert all(isinstance(e, MiniTweetUpdate) for e in events)
    assert events[0].tweet["id"] == "1"


def test_stream_reconnects_after_a_dropped_connection():
    async def run() -> tuple[list, FakeSession]:
        first_ws = FakeWebSocket([])  # connects, then immediately ends (drop)
        second_ws = FakeWebSocket([_text_message(MINI_TWEET_FRAME)])
        session = FakeSession(ws_script=[first_ws, second_ws])
        client = Client(
            platform="x",
            api_key="test-key",
            session=session,
            auto_reconnect=True,
            backoff_base=0.0,
            backoff_cap=0.0,
        )
        events = []
        agen = client.stream()
        async with client:
            async for event in agen:
                events.append(event)
                break
            await agen.aclose()
        return events, session

    events, session = asyncio.run(run())
    assert len(events) == 1
    assert len(session.ws_connect_calls) == 2  # first drop, then a real reconnect


def test_stream_reconnects_after_a_connection_error():
    async def run() -> tuple[list, FakeSession]:
        second_ws = FakeWebSocket([_text_message(MINI_TWEET_FRAME)])
        session = FakeSession(
            ws_script=[aiohttp.ClientConnectionError("refused"), second_ws]
        )
        client = Client(
            platform="x",
            api_key="test-key",
            session=session,
            backoff_base=0.0,
            backoff_cap=0.0,
        )
        events = []
        agen = client.stream()
        async with client:
            async for event in agen:
                events.append(event)
                break
            await agen.aclose()
        return events, session

    events, session = asyncio.run(run())
    assert len(events) == 1
    assert len(session.ws_connect_calls) == 2


def test_stream_uses_platform_specific_ws_headers_and_url():
    async def run() -> FakeSession:
        session = FakeSession(ws_script=[FakeWebSocket([])])
        client = Client(
            platform="x",
            api_key="secret-key",
            tier="ultimate",
            session=session,
            auto_reconnect=False,
        )
        async with client:
            async for _event in client.stream():
                pass
        return session

    session = asyncio.run(run())
    call = session.ws_connect_calls[0]
    assert call["url"] == "wss://ws.ultimate.1322.io/ws/ultimate"
    assert call["headers"] == {"X-API-Key": "secret-key"}


def test_list_tracked_rest_helper_builds_correct_request():
    async def run() -> tuple[dict, FakeSession]:
        session = FakeSession(
            rest_script=[(200, {"success": True, "tier": "normal", "trackedAccounts": []})]
        )
        client = Client(platform="x", api_key="secret-key", session=session)
        async with client:
            result = await client.list_tracked()
        return result, session

    result, session = asyncio.run(run())
    assert result == {"success": True, "tier": "normal", "trackedAccounts": []}
    call = session.request_calls[0]
    assert call["method"] == "GET"
    assert call["url"] == "https://api.1322.io/v1/tracked"
    assert call["headers"]["X-API-Key"] == "secret-key"


def test_rest_helper_raises_api_error_on_http_error_status():
    async def run() -> None:
        session = FakeSession(rest_script=[(429, {"error": "rate limited"})])
        client = Client(platform="x", api_key="secret-key", session=session)
        async with client:
            await client.list_tracked()

    with pytest.raises(APIError) as excinfo:
        asyncio.run(run())
    assert excinfo.value.status == 429
    assert excinfo.value.payload == {"error": "rate limited"}


def test_unknown_platform_raises_configuration_error():
    from client1322.exceptions import ConfigurationError

    with pytest.raises(ConfigurationError):
        Client(platform="myspace", api_key="k")


def test_twitter_alias_resolves_to_x_platform():
    client = Client(platform="twitter", api_key="k")
    assert client.platform == "x"


TIKTOK_UPLOAD_FRAME = {
    "schema": "1322.tiktok.event.v1",
    "event_id": "01J9Z8QX4T7C2V1M0K3R5B6N7P",
    "type": "tiktok.upload.created",
    "platform": "tiktok",
    "account": {"username": "examplecreator"},
    "object": {"video_id": "7300000000000000000", "kind": "video"},
    "occurred_at": "2026-10-15T14:03:11Z",
    "observed_at": "2026-10-15T14:03:12Z",
}


def test_tiktok_reads_path_from_ws_status_and_sends_the_ws_key_as_a_header():
    from client1322.platforms.tiktok import TikTokContentEvent

    async def run() -> tuple[list, FakeSession]:
        session = FakeSession(
            ws_script=[FakeWebSocket([_text_message(TIKTOK_UPLOAD_FRAME)])],
            rest_script=[(200, {"enabled": True, "path": "/ws/0123456789abcdef0123456789abcdef", "max_connections": 16})],
        )
        client = Client(
            platform="tiktok",
            api_key="tt-api-key",
            ws_key="tt-ws-key",
            session=session,
            auto_reconnect=False,
        )
        events = []
        async with client:
            async for event in client.stream():
                events.append(event)
        return events, session

    events, session = asyncio.run(run())
    rest = session.request_calls[0]
    assert rest["method"] == "GET"
    assert rest["url"] == "https://tiktok.1322.io/v1/ws/status"
    assert rest["headers"]["X-API-Key"] == "tt-api-key"
    ws = session.ws_connect_calls[0]
    assert ws["url"] == "wss://tiktok.1322.io/ws/0123456789abcdef0123456789abcdef"
    assert "key=" not in ws["url"]
    assert ws["headers"] == {"X-WS-Key": "tt-ws-key"}
    assert len(events) == 1 and isinstance(events[0], TikTokContentEvent)


def test_tiktok_track_and_untrack_send_one_identifier():
    async def run() -> FakeSession:
        session = FakeSession(rest_script=[(200, {"status": "ok"}), (200, {"status": "ok"}), (200, {"status": "ok"})])
        client = Client(platform="tiktok", api_key="tt-api-key", ws_key="tt-ws-key", session=session)
        async with client:
            await client.track("examplecreator")
            await client.track(sec_uid="MS4wLjABAAAB-example")
            await client.untrack(track_id="trk_8f21")
        return session

    session = asyncio.run(run())
    bodies = [(c["method"], c["url"], c["kwargs"]["json"]) for c in session.request_calls]
    assert bodies == [
        ("POST", "https://tiktok.1322.io/v1/track", {"username": "examplecreator"}),
        ("POST", "https://tiktok.1322.io/v1/track", {"sec_uid": "MS4wLjABAAAB-example"}),
        ("POST", "https://tiktok.1322.io/v1/untrack", {"track_id": "trk_8f21"}),
    ]


def test_tiktok_requires_a_separate_ws_key():
    from client1322.exceptions import ConfigurationError

    with pytest.raises(ConfigurationError):
        Client(platform="tiktok", api_key="k")
    with pytest.raises(ConfigurationError):
        Client(platform="tiktok", api_key="same", ws_key="same")


def test_fomo_builds_the_stream_url_from_the_dashboard_and_parses_the_status_frame():
    from client1322.platforms.fomo import FomoLiveModeActivated, FomoTradeEvent

    trade = {
        "v": 1,
        "t": "account",
        "op": "trade",
        "id": "fomo:trade:1",
        "ts": 1760537101233,
        "d": {"platform": "fomo", "side": "buy", "trade": {"usdAmount": "2500"}},
    }

    async def run() -> tuple[list, FakeSession]:
        session = FakeSession(
            ws_script=[
                FakeWebSocket(
                    [_text_message({"status": "LIVE_MODE_ACTIVATED", "platform": "fomo"}), _text_message(trade)]
                )
            ],
            rest_script=[(200, {"ws_url": "wss://fomo.1322.io/fomo_0a1b2c", "ws_key": "fomo-key", "ws_enabled": True})],
        )
        client = Client(platform="fomo", api_key="fomo-key", session=session, auto_reconnect=False)
        events = []
        async with client:
            async for event in client.stream():
                events.append(event)
        return events, session

    events, session = asyncio.run(run())
    assert session.request_calls[0]["url"] == "https://fomo.1322.io/v1/dashboard"
    assert session.request_calls[0]["headers"]["X-Api-Key"] == "fomo-key"
    assert session.ws_connect_calls[0]["url"] == "wss://fomo.1322.io/fomo_0a1b2c?key=fomo-key"
    assert isinstance(events[0], FomoLiveModeActivated)
    assert isinstance(events[1], FomoTradeEvent)
    assert events[1].trade["usdAmount"] == "2500"


def test_fomo_rest_helpers_use_the_documented_methods():
    async def run() -> FakeSession:
        session = FakeSession(rest_script=[(200, {})] * 5)
        client = Client(platform="fomo", api_key="fomo-key", session=session)
        async with client:
            await client.track_user("exampletrader")
            await client.untrack_coin("solana:Exmp1eCoinMint4Fake9aBcDeFgHjKmNpQrStUvWxYz")
            await client.set_feeds(["verified_all", "listings"])
            await client.set_filters(min_trade_usd=500, trade_sides=["buy"])
            await client.list_tracked()
        return session

    session = asyncio.run(run())
    calls = [(c["method"], c["url"], c["kwargs"].get("json")) for c in session.request_calls]
    assert calls == [
        ("POST", "https://fomo.1322.io/v1/users", {"input": "exampletrader"}),
        ("DELETE", "https://fomo.1322.io/v1/coins", {"input": "solana:Exmp1eCoinMint4Fake9aBcDeFgHjKmNpQrStUvWxYz"}),
        ("PUT", "https://fomo.1322.io/v1/feeds", {"feeds": ["verified_all", "listings"]}),
        ("PUT", "https://fomo.1322.io/v1/filters", {"min_trade_usd": 500, "trade_sides": ["buy"]}),
        ("GET", "https://fomo.1322.io/v1/tracked", None),
    ]

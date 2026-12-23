"""Binance Square: REST management API + WebSocket event envelope.

Ground truth: https://1322.io/docs ("Binance Square" reference).

- REST base: https://binance.1322.io
- WebSocket: wss://binance.1322.io/{ws_path}?key={ws_key} -- path and key
  come from GET /v1/ws/status (its ws_url already carries the key). If you
  don't pass them explicitly, the adapter reads them once before connecting.
- Auth: header X-Api-Key (REST). WebSocket: the WS key as the key= query
  parameter; the API key is refused.
- Every WS frame is ``{type, data}``; ``type`` is ``"binance.post"`` or
  ``"binance.pin.update"``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, TypedDict, Union

from ..exceptions import UnknownEventError
from ._base import KeyedWsAdapter

REST_BASE = "https://binance.1322.io"
WS_HOST = "binance.1322.io"

ContentType = Literal["post", "video", "space", "article"]
Tendency = Literal["bullish", "bearish", ""]


class MediaItem(TypedDict, total=False):
    kind: str  # "image" | "video" | "gif" | other
    url: str
    preview: str  # poster / thumbnail
    mime_type: str
    width: int
    height: int
    duration_s: float
    scope: Literal["post", "quote", "quote_nested", "reply_to"]


class PostPollOption(TypedDict, total=False):
    label: str
    value: str
    votes: int
    ratio: float


class PostPoll(TypedDict, total=False):
    question: str
    total_votes: int
    ends_at: str
    closed: bool
    options: list[PostPollOption]


class PostLink(TypedDict, total=False):
    url: str
    kind: str
    domain: str
    label: str


class PostTranslation(TypedDict, total=False):
    body: str
    source_language: str
    target_language: str
    need_translate: bool


class PostQuote(TypedDict, total=False):
    """The quoted or replied-to post (``quote``, ``reply_to``, ``nested``)."""

    id: str
    username: str
    display_name: str
    avatar_url: str
    text: str
    link: str
    published_at: str
    tendency: str
    bullish_ratio: float
    bearish_ratio: float
    coin_pairs: list[str]
    hashtags: list[str]
    mentions: list[str]
    links: list[PostLink]
    media: list[MediaItem]
    poll: PostPoll
    nested: "PostQuote"
    translation: PostTranslation


class SpaceLiveReplay(TypedDict, total=False):
    title: str
    duration_s: float
    replay_url: str
    status: int
    live_type: int
    live_status: int
    view_count: int
    audio_web_url: str
    content_type: str


class PostResolvedLink(TypedDict, total=False):
    kind: str
    label: str
    url: str
    raw: str


class BinancePost(TypedDict, total=False):
    id: str
    username: str
    display_name: str
    avatar_url: str
    square_uid: str
    content_type: ContentType
    title: str
    text: str
    web_link: str
    share_link: str
    is_reply: bool
    parent_id: str
    reply_count: int
    like_count: int
    comment_count: int
    share_count: int
    view_count: int
    tendency: Tendency
    bullish_ratio: float
    bearish_ratio: float
    coin_pairs: list[str]
    hashtags: list[str]
    mentions: list[str]
    media: list[MediaItem]
    poll: PostPoll
    quote: PostQuote
    reply_to: PostQuote
    translation: PostTranslation
    live_replay: SpaceLiveReplay
    resolved_links: list[PostResolvedLink]
    published_at: str
    detected_at: str


class PinUpdate(TypedDict, total=False):
    username: str
    display_name: str
    avatar_url: str
    square_uid: str
    added: list[BinancePost]
    removed: list[BinancePost]
    removed_ids: list[str]
    note: str
    detected_at: str


@dataclass(slots=True)
class BinancePostEvent:
    type: Literal["binance.post"]
    post: BinancePost
    raw: dict[str, Any]


@dataclass(slots=True)
class BinancePinUpdateEvent:
    type: Literal["binance.pin.update"]
    pin: PinUpdate
    raw: dict[str, Any]


BinanceEvent = Union[BinancePostEvent, BinancePinUpdateEvent]


def parse_binance_event(raw: dict[str, Any]) -> BinanceEvent:
    """Parse one decoded Binance Square WebSocket frame: ``{type, data}``."""
    event_type = raw.get("type")
    data = raw.get("data", {})
    if event_type == "binance.post":
        return BinancePostEvent(type=event_type, post=data, raw=raw)
    if event_type == "binance.pin.update":
        return BinancePinUpdateEvent(type=event_type, pin=data, raw=raw)
    raise UnknownEventError(f"Unrecognized Binance Square event type: {event_type!r}")


class BinanceAdapter(KeyedWsAdapter):
    """Binance Square connection + REST management API."""

    rest_base = REST_BASE
    source = "Binance Square"
    ws_host = WS_HOST

    async def _fetch_ws(self) -> tuple[str | None, str | None]:
        data = await self.ws_status()
        return self._join_path(data.get("ws_path")), data.get("ws_key")

    def _rest_headers(self) -> dict[str, str]:
        return {"X-Api-Key": self.api_key}

    def _parse(self, raw: dict[str, Any]) -> BinanceEvent:
        return parse_binance_event(raw)

    # -- REST: GET /v1/dashboard, GET /v1/ws/status, POST /v1/track,
    # POST /v1/untrack

    async def dashboard(self) -> dict[str, Any]:
        """Limits, expiry and ``tracked`` (objects with ``username``). No WS key here."""
        return await self._request("GET", "/v1/dashboard")

    async def ws_status(self) -> dict[str, Any]:
        """``ws_enabled``, ``ws_path``, ``ws_key`` and ``ws_url`` (with the key in it)."""
        return await self._request("GET", "/v1/ws/status")

    async def track(self, username: str) -> dict[str, Any]:
        return await self._request("POST", "/v1/track", json={"username": username})

    async def untrack(self, username: str) -> dict[str, Any]:
        return await self._request("POST", "/v1/untrack", json={"username": username})


__all__ = [
    "BinanceAdapter",
    "BinanceEvent",
    "BinancePostEvent",
    "BinancePinUpdateEvent",
    "BinancePost",
    "PinUpdate",
    "parse_binance_event",
]

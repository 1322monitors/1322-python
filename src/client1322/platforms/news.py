"""News: REST management API + WebSocket article payload.

Ground truth: https://1322.io/docs ("News Feed" reference).

- REST base: https://newsfeed.1322.io
- WebSocket: {ws_url}?key={ws_key} -- your own ws_url
  (wss://newsfeed.1322.io/news_<hex>) and a separate WS key, both from
  GET /v1/dashboard. If you don't pass them explicitly, the adapter reads
  them once before connecting.
- Auth: header X-Api-Key (REST). WebSocket: the WS key as the key= query
  parameter; the API key is refused.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, TypedDict

from ._base import KeyedWsAdapter

REST_BASE = "https://newsfeed.1322.io"
WS_HOST = "newsfeed.1322.io"


class NewsMediaAttachment(TypedDict, total=False):
    url: str
    type: Literal["image", "video"]
    caption: str


@dataclass(slots=True)
class NewsArticleEvent:
    """A ``WebSocketNewsFeedPayload`` frame (raw, no envelope)."""

    feed: str
    guid: str
    url: str
    title: str
    publish_time: str
    modified_time: str | None
    primary_category: str
    categories: list[str]
    author: str
    keywords: list[str]
    description: str
    summary: str
    media: list[NewsMediaAttachment]
    full_text: str
    language: str | None
    copyright: str | None
    event_type: Literal["LIVE_POST"]
    sent_time: str
    raw: dict[str, Any]


def parse_news_event(raw: dict[str, Any]) -> NewsArticleEvent:
    """Parse one decoded News WebSocket frame (a full article payload)."""
    return NewsArticleEvent(
        feed=raw.get("feed", ""),
        guid=raw.get("guid", ""),
        url=raw.get("url", ""),
        title=raw.get("title", ""),
        publish_time=raw.get("publish_time", ""),
        modified_time=raw.get("modified_time"),
        primary_category=raw.get("primary_category", ""),
        categories=raw.get("categories") or [],
        author=raw.get("author", ""),
        keywords=raw.get("keywords") or [],
        description=raw.get("description", ""),
        summary=raw.get("summary", ""),
        media=raw.get("media") or [],
        full_text=raw.get("full_text", ""),
        language=raw.get("language"),
        copyright=raw.get("copyright"),
        event_type=raw.get("_event_type", "LIVE_POST"),
        sent_time=raw.get("_sent_time", ""),
        raw=raw,
    )


class NewsAdapter(KeyedWsAdapter):
    """News connection + REST management API."""

    rest_base = REST_BASE
    source = "News"
    ws_host = WS_HOST

    async def _fetch_ws(self) -> tuple[str | None, str | None]:
        data = await self.dashboard()
        return data.get("ws_url"), data.get("ws_key")

    def _rest_headers(self) -> dict[str, str]:
        return {"X-Api-Key": self.api_key}

    def _parse(self, raw: dict[str, Any]) -> NewsArticleEvent:
        return parse_news_event(raw)

    # -- REST: GET /v1/dashboard, POST /v1/subscribe, POST /v1/unsubscribe

    async def dashboard(self) -> dict[str, Any]:
        """Flat: status, limits, ``feeds`` (objects with ``name``), ``available_feeds``,
        ``ws_url`` (without the key) and ``ws_key``."""
        return await self._request("GET", "/v1/dashboard")

    async def subscribe(self, feed: str) -> dict[str, Any]:
        return await self._request("POST", "/v1/subscribe", json={"feed": feed})

    async def unsubscribe(self, feed: str) -> dict[str, Any]:
        return await self._request("POST", "/v1/unsubscribe", json={"feed": feed})


__all__ = [
    "NewsAdapter",
    "NewsArticleEvent",
    "NewsMediaAttachment",
    "parse_news_event",
]

"""TikTok: REST management API + WebSocket content and media-ready frames.

Ground truth: https://1322.io/docs/tiktok and https://1322.io/docs
("TikTok" reference: "WS Data Types" and "Management API").

- REST base: https://tiktok.1322.io. Auth: your API key as ``X-API-Key``
  (or ``Authorization: Bearer``).
- WebSocket: ``wss://tiktok.1322.io{ws_path}``, where the path is an opaque,
  account-specific ``/ws/<32 hex>`` value from ``GET /v1/ws/status``
  (``path``). If you don't pass ``ws_path``, the adapter reads it once
  before connecting.
- Auth on the WebSocket: a separate WebSocket key, sent as the ``X-WS-Key``
  header. There is no query-string key, and sending the API key on the
  stream returns 401.
- Two frame schemas share one stream: content events
  (``1322.tiktok.event.v1``: upload, repost, live start, live end) and the
  smaller media-ready frame (``1322.tiktok.media.v1``). Branch on ``type``.
- Uploads, reposts and go-lives arrive sub-second from the moment they go
  public or live. A live end follows once it is confirmed and carries the
  same ``room_id`` as its start.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, TypedDict, Union

from ..exceptions import ConfigurationError, UnknownEventError
from ._base import BaseAdapter

REST_BASE = "https://tiktok.1322.io"
WS_HOST = "tiktok.1322.io"

TikTokEventType = Literal[
    "tiktok.upload.created",
    "tiktok.repost.created",
    "tiktok.live.started",
    "tiktok.live.ended",
]
TikTokContentKind = Literal["video", "photo", "carousel"]

_CONTENT_TYPES = (
    "tiktok.upload.created",
    "tiktok.repost.created",
    "tiktok.live.started",
    "tiktok.live.ended",
)


class TikTokAccount(TypedDict, total=False):
    sec_uid: str  # stable across username changes
    username: str
    display_name: str
    verified: bool  # present (True) only when the creator is verified


class TikTokAuthor(TypedDict, total=False):
    """``object.original_author`` on a repost: an object, not a username string."""

    sec_uid: str
    username: str
    display_name: str
    avatar_url: str
    verified: bool  # present (True) only when verified


class TikTokMusic(TypedDict, total=False):
    title: str
    author_name: str
    original: bool  # True only for the creator's own sound
    duration: float  # seconds


class TikTokEventObject(TypedDict, total=False):
    # upload / repost
    video_id: str
    url: str
    kind: TikTokContentKind
    title: str
    description: str
    cover_url: str
    avatar_url: str
    mentions: list[str]  # without the leading "@"
    hashtags: list[str]  # without the leading "#"
    duration: float  # seconds
    music: TikTokMusic
    image_urls: list[str]  # photo posts and carousels
    media_url: str  # only on tiktok.media.ready; there is no play_url
    original_author: TikTokAuthor
    # live.started / live.ended
    room_id: str
    previous_state: str
    current_state: str
    session_generation: int


class TikTokMediaObject(TypedDict, total=False):
    video_id: str
    url: str
    media_url: str  # short-lived signed URL; no API key needed


@dataclass(slots=True)
class TikTokContentEvent:
    """A ``1322.tiktok.event.v1`` frame: upload, repost, live start or live end.

    Dedupe on ``event_id``. ``occurred_at`` is set on uploads and ``None`` on
    reposts and LIVE frames, so sort on ``observed_at`` for a total order.
    """

    type: TikTokEventType
    event_id: str
    account: TikTokAccount
    object: TikTokEventObject
    occurred_at: str | None
    observed_at: str
    sequence: int | None
    raw: dict[str, Any]


@dataclass(slots=True)
class TikTokMediaReadyEvent:
    """A ``1322.tiktok.media.v1`` frame.

    It repeats the ``event_id`` of an upload that was already announced, once
    the file can be fetched. Attach ``object["media_url"]`` to that upload;
    do not treat it as a second post.
    """

    type: Literal["tiktok.media.ready"]
    event_id: str
    object: TikTokMediaObject
    observed_at: str
    raw: dict[str, Any]


TikTokEvent = Union[TikTokContentEvent, TikTokMediaReadyEvent]


def parse_tiktok_event(raw: dict[str, Any]) -> TikTokEvent:
    """Parse one decoded TikTok WebSocket frame into a typed event."""
    event_type = raw.get("type")
    if event_type in _CONTENT_TYPES:
        return TikTokContentEvent(
            type=event_type,
            event_id=raw.get("event_id", ""),
            account=raw.get("account") or {},
            object=raw.get("object") or {},
            occurred_at=raw.get("occurred_at"),
            observed_at=raw.get("observed_at", ""),
            sequence=raw.get("sequence"),
            raw=raw,
        )
    if event_type == "tiktok.media.ready":
        return TikTokMediaReadyEvent(
            type=event_type,
            event_id=raw.get("event_id", ""),
            object=raw.get("object") or {},
            observed_at=raw.get("observed_at", ""),
            raw=raw,
        )
    raise UnknownEventError(f"Unrecognized TikTok event type: {event_type!r}")


class TikTokAdapter(BaseAdapter):
    """TikTok connection + REST management API.

    ``api_key`` is the REST key. ``ws_key`` is the separate WebSocket key
    from the API access page in your 1322 dashboard (required).
    """

    rest_base = REST_BASE

    def __init__(
        self,
        api_key: str,
        *,
        ws_key: str | None = None,
        ws_path: str | None = None,
        ws_url: str | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(api_key, **kwargs)
        if not ws_key:
            raise ConfigurationError(
                "TikTok requires ws_key: the separate WebSocket key from the API "
                "access page in your 1322 dashboard (not the API key). See "
                "https://1322.io/docs/tiktok."
            )
        if ws_key == api_key:
            raise ConfigurationError(
                "TikTok ws_key is the same as api_key. TikTok uses two separate "
                "keys and the stream rejects the API key with 401; pass the "
                "WebSocket key from the API access page in your 1322 dashboard."
            )
        self.ws_key = ws_key
        self.ws_path = ws_path
        self._ws_url_override = ws_url

    async def _resolve_ws(self) -> None:
        if self._ws_url_override or self.ws_path:
            return
        data = await self.ws_status()
        self.ws_path = data.get("path")

    def _ws_url(self) -> str:
        if self._ws_url_override:
            return self._ws_url_override
        if not self.ws_path:
            raise RuntimeError(
                "ws_path not resolved yet; call 'await adapter._resolve_ws()' "
                "(done automatically by stream()), or pass ws_path/ws_url explicitly."
            )
        path = self.ws_path if self.ws_path.startswith("/") else f"/{self.ws_path}"
        return f"wss://{WS_HOST}{path}"

    def _ws_headers(self) -> dict[str, str]:
        # The WebSocket key, never the API key. No query-string key on TikTok.
        return {"X-WS-Key": self.ws_key}

    def _rest_headers(self) -> dict[str, str]:
        return {"X-API-Key": self.api_key}

    def _parse(self, raw: dict[str, Any]) -> TikTokEvent:
        return parse_tiktok_event(raw)

    async def stream(self):  # type: ignore[override]
        await self._resolve_ws()
        async for event in super().stream():
            yield event

    # -- REST: GET /v1/health, GET /v1/status, GET /v1/dashboard, GET /v1/list,
    # GET /v1/limits, GET /v1/ws/status, POST /v1/track, POST /v1/untrack

    async def health(self) -> dict[str, Any]:
        """Authenticated liveness. ``/healthz`` and ``/readyz`` are public and take no key."""
        return await self._request("GET", "/v1/health")

    async def status(self) -> dict[str, Any]:
        return await self._request("GET", "/v1/status")

    async def dashboard(self) -> dict[str, Any]:
        """Nested: ``client``, ``limits``, ``tracks``, ``websocket``."""
        return await self._request("GET", "/v1/dashboard")

    async def list_tracked(self) -> dict[str, Any]:
        return await self._request("GET", "/v1/list")

    async def limits(self) -> dict[str, Any]:
        return await self._request("GET", "/v1/limits")

    async def ws_status(self) -> dict[str, Any]:
        return await self._request("GET", "/v1/ws/status")

    async def track(self, username: str | None = None, *, sec_uid: str | None = None) -> dict[str, Any]:
        """Add a creator by ``username`` or ``sec_uid``."""
        body = _creator_body(username=username, sec_uid=sec_uid)
        return await self._request("POST", "/v1/track", json=body)

    async def untrack(
        self,
        username: str | None = None,
        *,
        sec_uid: str | None = None,
        track_id: str | None = None,
    ) -> dict[str, Any]:
        """Remove a creator by ``username``, ``sec_uid`` or ``track_id``."""
        body = _creator_body(username=username, sec_uid=sec_uid, track_id=track_id)
        return await self._request("POST", "/v1/untrack", json=body)


def _creator_body(**fields: str | None) -> dict[str, str]:
    body = {name: value for name, value in fields.items() if value}
    if len(body) != 1:
        raise ValueError(f"pass exactly one of: {', '.join(fields)}")
    return body


__all__ = [
    "TikTokAdapter",
    "TikTokEvent",
    "TikTokContentEvent",
    "TikTokMediaReadyEvent",
    "TikTokAccount",
    "TikTokAuthor",
    "TikTokEventObject",
    "TikTokMediaObject",
    "TikTokMusic",
    "parse_tiktok_event",
]

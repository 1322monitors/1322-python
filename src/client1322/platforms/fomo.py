"""FOMO: REST management API + WebSocket event envelope.

Ground truth: https://1322.io/docs/fomo and https://1322.io/docs ("FOMO"
reference: "WS Data Types" and "Management API").

FOMO (fomo.family) is an independent social trading app; 1322 is not
affiliated with or endorsed by FOMO.

- REST base: https://fomo.1322.io. Auth: ``X-Api-Key`` (or
  ``Authorization: Bearer``). FOMO uses one key for REST and the WebSocket.
- WebSocket: ``wss://fomo.1322.io/fomo_<hex>?key=<key>``. ``GET
  /v1/dashboard`` returns the URL as ``ws_url`` (without the key) and the key
  as ``ws_key``. If you don't pass ``ws_url``, the adapter reads both once
  before connecting.
- The first message is ``{"status": "LIVE_MODE_ACTIVATED", "platform":
  "fomo"}`` (yielded as :class:`FomoLiveModeActivated`). Every later message
  is one envelope ``{v, t, op, id, ts, d}``; branch on ``op``. Times are Unix
  milliseconds, money and amounts are decimal strings, and a missing field
  means unavailable, never zero. Events arrive within seconds.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, TypedDict, Union
from urllib.parse import parse_qs, quote, urlsplit

from ..exceptions import UnknownEventError
from ._base import BaseAdapter

REST_BASE = "https://fomo.1322.io"

FomoOp = Literal[
    "thesis",
    "trade",
    "token_verified",
    "new_account",
    "multi_user",
    "listing",
    "milestone",
    "profile_update",
]
FomoSignalOp = Literal["multi_user", "listing", "milestone"]
FomoFeed = Literal["joins", "verified_all", "large_trades", "multi_user", "listings", "milestones"]
FomoUserEvent = Literal["thesis", "trade", "profile_update"]


class FomoCoin(TypedDict, total=False):
    # 1399811149 solana, 8453 base, 56 bnb, 143 monad, 1 ethereum,
    # 1337 hyperliquid, 4663 robinhood
    networkId: int
    network: str
    address: str
    symbol: str
    name: str
    image: str
    priceUsd: str
    marketCapUsd: str
    url: str  # fomo.family/tokens/<network>/<address>


class FomoUser(TypedDict, total=False):
    id: str  # FOMO user id
    username: str  # FOMO handle
    displayName: str
    avatar: str
    url: str  # fomo.family/profile/<handle>
    twitter: str  # X handle, when linked


class FomoThesis(TypedDict, total=False):
    id: str
    text: str
    createdAt: int
    url: str
    marketCapAtCreation: str
    likes: int
    replies: int
    parentId: str  # set on a reply to another thesis


class FomoPosition(TypedDict, total=False):
    usdValue: str
    unrealizedPnlUsd: str
    realizedPnlUsd: str
    unrealizedPnlPercent: str
    realizedPnlPercent: str


class FomoTrade(TypedDict, total=False):
    usdAmount: str
    tokenAmount: str
    priceUsd: str
    createdAt: int
    isFirstBuy: bool
    positionUsd: str
    realizedPnlUsd: str  # sells and closes, when available
    pnlPercent: str  # sells and closes, when available


class FomoProfileFields(TypedDict, total=False):
    username: str
    displayName: str
    avatar: str


class FomoFilters(TypedDict, total=False):
    min_trade_usd: float
    trade_sides: list[Literal["buy", "sell"]]
    user_events: list[FomoUserEvent]


@dataclass(slots=True)
class FomoLiveModeActivated:
    """The first message after connecting."""

    status: str
    platform: str
    raw: dict[str, Any]


@dataclass(slots=True)
class FomoThesisEvent:
    op: Literal["thesis"]
    id: str  # stable per event: dedupe on it
    ts: int  # Unix ms, when 1322 sent the event
    author: FomoUser
    coin: FomoCoin
    thesis: FomoThesis
    position: FomoPosition | None
    raw: dict[str, Any]


@dataclass(slots=True)
class FomoTradeEvent:
    op: Literal["trade"]
    id: str
    ts: int
    side: Literal["buy", "sell"] | None
    kind: Literal["swap", "transfer_in", "transfer_out", "close"] | None
    user: FomoUser
    coin: FomoCoin
    trade: FomoTrade
    raw: dict[str, Any]


@dataclass(slots=True)
class FomoTokenVerifiedEvent:
    op: Literal["token_verified"]
    id: str
    ts: int
    coin: FomoCoin
    verified_at: int | None
    raw: dict[str, Any]


@dataclass(slots=True)
class FomoNewAccountEvent:
    op: Literal["new_account"]
    id: str
    ts: int
    user: FomoUser
    wallets: dict[str, str]
    smart_follower_count: int | None
    created_at: int | None
    raw: dict[str, Any]


@dataclass(slots=True)
class FomoSignalEvent:
    """``multi_user``, ``listing`` or ``milestone``: FOMO's own signals, passed through.

    ``kind`` names the signal (``multi_user_buy``, ``multi_user_sell``,
    ``new_token_listing``, ``price_since_listing``,
    ``user_trade_profit_milestone``); ``user`` is set when the signal names a
    trader; ``body`` carries FOMO's details.
    """

    op: FomoSignalOp
    id: str
    ts: int
    kind: str | None
    coin: FomoCoin | None
    user: FomoUser | None
    body: dict[str, Any]
    created_at: int | None
    raw: dict[str, Any]


@dataclass(slots=True)
class FomoProfileUpdateEvent:
    """A tracked user changed handle, display name or picture (off until enabled).

    ``user`` is the profile now; ``changes`` and ``previous`` hold the new and
    old values of the changed fields. ``observed_at`` is when 1322 saw it.
    """

    op: Literal["profile_update"]
    id: str
    ts: int
    user: FomoUser
    changes: FomoProfileFields
    previous: FomoProfileFields
    observed_at: int | None
    raw: dict[str, Any]


FomoEvent = Union[
    FomoLiveModeActivated,
    FomoThesisEvent,
    FomoTradeEvent,
    FomoTokenVerifiedEvent,
    FomoNewAccountEvent,
    FomoSignalEvent,
    FomoProfileUpdateEvent,
]


def parse_fomo_event(raw: dict[str, Any]) -> FomoEvent:
    """Parse one decoded FOMO WebSocket frame into a typed event."""
    if raw.get("status") == "LIVE_MODE_ACTIVATED":
        return FomoLiveModeActivated(status=raw["status"], platform=raw.get("platform", "fomo"), raw=raw)

    op = raw.get("op")
    event_id = raw.get("id", "")
    ts = raw.get("ts", 0)
    d: dict[str, Any] = raw.get("d") or {}
    if op == "thesis":
        return FomoThesisEvent(
            op=op,
            id=event_id,
            ts=ts,
            author=d.get("author") or {},
            coin=d.get("coin") or {},
            thesis=d.get("thesis") or {},
            position=d.get("position"),
            raw=raw,
        )
    if op == "trade":
        return FomoTradeEvent(
            op=op,
            id=event_id,
            ts=ts,
            side=d.get("side"),
            kind=d.get("kind"),
            user=d.get("user") or {},
            coin=d.get("coin") or {},
            trade=d.get("trade") or {},
            raw=raw,
        )
    if op == "token_verified":
        return FomoTokenVerifiedEvent(
            op=op, id=event_id, ts=ts, coin=d.get("coin") or {}, verified_at=d.get("verifiedAt"), raw=raw
        )
    if op == "new_account":
        return FomoNewAccountEvent(
            op=op,
            id=event_id,
            ts=ts,
            user=d.get("user") or {},
            wallets=d.get("wallets") or {},
            smart_follower_count=d.get("smartFollowerCount"),
            created_at=d.get("createdAt"),
            raw=raw,
        )
    if op in ("multi_user", "listing", "milestone"):
        return FomoSignalEvent(
            op=op,
            id=event_id,
            ts=ts,
            kind=d.get("kind"),
            coin=d.get("coin"),
            user=d.get("user"),
            body=d.get("body") or {},
            created_at=d.get("createdAt"),
            raw=raw,
        )
    if op == "profile_update":
        return FomoProfileUpdateEvent(
            op=op,
            id=event_id,
            ts=ts,
            user=d.get("user") or {},
            changes=d.get("changes") or {},
            previous=d.get("previous") or {},
            observed_at=d.get("observedAt"),
            raw=raw,
        )
    raise UnknownEventError(f"Unrecognized FOMO op: {op!r}")


class FomoAdapter(BaseAdapter):
    """FOMO connection + REST management API (one key for both)."""

    rest_base = REST_BASE

    def __init__(self, api_key: str, *, ws_url: str | None = None, **kwargs: Any) -> None:
        super().__init__(api_key, **kwargs)
        # The dashboard ws_url (without the key); the key is appended unless
        # the URL already carries a key= parameter.
        self.ws_url = ws_url
        self.ws_key: str = api_key

    async def _resolve_ws(self) -> None:
        if self.ws_url:
            return
        data = await self.dashboard()
        self.ws_url = data.get("ws_url")
        self.ws_key = data.get("ws_key") or self.api_key

    def _ws_url(self) -> str:
        if not self.ws_url:
            raise RuntimeError(
                "ws_url not resolved yet; call 'await adapter._resolve_ws()' "
                "(done automatically by stream()), or pass ws_url explicitly."
            )
        if "key" in parse_qs(urlsplit(self.ws_url).query):
            return self.ws_url
        separator = "&" if "?" in self.ws_url else "?"
        return f"{self.ws_url}{separator}key={quote(self.ws_key, safe='')}"

    def _ws_headers(self) -> dict[str, str]:
        return {}

    def _rest_headers(self) -> dict[str, str]:
        return {"X-Api-Key": self.api_key}

    def _parse(self, raw: dict[str, Any]) -> FomoEvent:
        return parse_fomo_event(raw)

    async def stream(self):  # type: ignore[override]
        await self._resolve_ws()
        async for event in super().stream():
            yield event

    # -- REST: GET /v1/dashboard, GET /v1/tracked, POST/DELETE /v1/users,
    # POST/DELETE /v1/coins, PUT /v1/feeds, PUT /v1/filters, GET /v1/ws/status

    async def dashboard(self) -> dict[str, Any]:
        """Flat: status, limits, tracked users and coins, feeds, filters, ws_url, ws_key."""
        return await self._request("GET", "/v1/dashboard")

    async def list_tracked(self) -> dict[str, Any]:
        """GET /v1/tracked: users, coins, feeds and the two limits."""
        return await self._request("GET", "/v1/tracked")

    async def track_user(self, user: str) -> dict[str, Any]:
        """``@handle``, ``handle``, ``fomo.family/profile/<handle>`` or the FOMO user id."""
        return await self._request("POST", "/v1/users", json={"input": user})

    async def untrack_user(self, user: str) -> dict[str, Any]:
        return await self._request("DELETE", "/v1/users", json={"input": user})

    async def track_coin(self, coin: str) -> dict[str, Any]:
        """A ``fomo.family/tokens/<chain>/<address>`` link, ``<chain>:<address>``,
        ``<address>:<networkId>`` or a bare Solana address. An ``0x`` address
        must name its chain."""
        return await self._request("POST", "/v1/coins", json={"input": coin})

    async def untrack_coin(self, coin: str) -> dict[str, Any]:
        return await self._request("DELETE", "/v1/coins", json={"input": coin})

    async def set_feeds(self, feeds: list[FomoFeed]) -> dict[str, Any]:
        """Replace the set of global feeds. Feeds do not use a user or coin slot."""
        return await self._request("PUT", "/v1/feeds", json={"feeds": list(feeds)})

    async def set_filters(
        self,
        *,
        min_trade_usd: float | None = None,
        trade_sides: list[Literal["buy", "sell"]] | None = None,
        user_events: list[FomoUserEvent] | None = None,
    ) -> dict[str, Any]:
        """Send only the fields you want to change."""
        body: dict[str, Any] = {}
        if min_trade_usd is not None:
            body["min_trade_usd"] = min_trade_usd
        if trade_sides is not None:
            body["trade_sides"] = list(trade_sides)
        if user_events is not None:
            body["user_events"] = list(user_events)
        return await self._request("PUT", "/v1/filters", json=body)

    async def ws_status(self) -> dict[str, Any]:
        return await self._request("GET", "/v1/ws/status")


__all__ = [
    "FomoAdapter",
    "FomoEvent",
    "FomoLiveModeActivated",
    "FomoThesisEvent",
    "FomoTradeEvent",
    "FomoTokenVerifiedEvent",
    "FomoNewAccountEvent",
    "FomoSignalEvent",
    "FomoProfileUpdateEvent",
    "FomoCoin",
    "FomoUser",
    "FomoThesis",
    "FomoPosition",
    "FomoTrade",
    "FomoFilters",
    "parse_fomo_event",
]

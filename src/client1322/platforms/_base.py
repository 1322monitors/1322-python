"""Shared WebSocket reconnect loop + REST plumbing for one 1322 platform.

Each concrete adapter (:mod:`client1322.platforms.x`,
:mod:`client1322.platforms.truth`, etc.) implements the small set of
abstract hooks below; everything else -- connecting, auto-reconnect with
backoff, JSON decoding, dispatching to the per-platform parser, and REST
request plumbing -- lives here once.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from abc import ABC, abstractmethod
from types import TracebackType
from typing import Any, AsyncIterator
from urllib.parse import parse_qs, quote, urlsplit

import aiohttp

from .._backoff import BackoffPolicy
from ..exceptions import APIError, ConfigurationError

logger = logging.getLogger("client1322")

#: aiohttp message types that mean "this connection is over, reconnect."
_TERMINAL_WS_TYPES = (
    aiohttp.WSMsgType.CLOSED,
    aiohttp.WSMsgType.CLOSE,
    aiohttp.WSMsgType.CLOSING,
    aiohttp.WSMsgType.ERROR,
)


def with_ws_key(url: str, key: str) -> str:
    """Add ``key=<key>`` to a WebSocket URL, unless it already has a ``key``."""
    if "key" in parse_qs(urlsplit(url).query):
        return url
    separator = "&" if "?" in url else "?"
    return f"{url}{separator}key={quote(key, safe='')}"


def _redact(text: object) -> str:
    """Hide the key of a WebSocket URL before it reaches a log line."""
    return re.sub(r"([?&]key=)[^&\s'\")]+", r"\1***", str(text))


class BaseAdapter(ABC):
    """Base class for a single platform's connection + REST logic."""

    #: REST base URL for this platform, e.g. "https://api.1322.io".
    rest_base: str

    def __init__(
        self,
        api_key: str,
        *,
        session: aiohttp.ClientSession | None = None,
        auto_reconnect: bool = True,
        backoff_base: float = 1.0,
        backoff_cap: float = 30.0,
    ) -> None:
        if not api_key:
            raise ValueError("api_key is required")
        self.api_key = api_key
        self._session = session
        self._owns_session = session is None
        self.auto_reconnect = auto_reconnect
        self._backoff = BackoffPolicy(base=backoff_base, cap=backoff_cap)
        self._closed = False
        self._ws: aiohttp.ClientWebSocketResponse | None = None

    # -- lifecycle ---------------------------------------------------------

    async def __aenter__(self) -> "BaseAdapter":
        if self._session is None:
            self._session = aiohttp.ClientSession()
            self._owns_session = True
        self._closed = False
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.close()

    async def close(self) -> None:
        self._closed = True
        if self._ws is not None and not self._ws.closed:
            await self._ws.close()
        self._ws = None
        if self._owns_session and self._session is not None:
            await self._session.close()

    def _require_session(self) -> aiohttp.ClientSession:
        if self._session is None:
            raise RuntimeError(
                "No open session. Use 'async with Client(...) as client:' "
                "(or await adapter.__aenter__()) before streaming or making "
                "REST calls."
            )
        return self._session

    # -- hooks implemented by each platform ---------------------------------

    @abstractmethod
    def _ws_url(self) -> str:
        """Return the WebSocket URL to connect to."""

    @abstractmethod
    def _ws_headers(self) -> dict[str, str]:
        """Return extra headers to send on the WebSocket handshake."""

    @abstractmethod
    def _rest_headers(self) -> dict[str, str]:
        """Return auth headers to send on REST requests."""

    @abstractmethod
    def _parse(self, raw: dict[str, Any]) -> Any:
        """Turn one decoded JSON frame into a typed event object."""

    # -- streaming -----------------------------------------------------------

    async def stream(self) -> AsyncIterator[Any]:
        """Connect (with auto-reconnect) and yield parsed events forever.

        Reconnection follows 1322's documented policy: exponential backoff
        starting at 1s, doubling, capped at 30s (see
        :mod:`client1322._backoff`). No events are queued while
        disconnected -- this matches the documented server behavior, so a
        client that is offline will simply miss whatever happened during
        that window, the same as any other 1322 WebSocket client.

        aiohttp answers server-sent WebSocket pings with pongs at the
        protocol layer automatically; callers do not need to handle this.
        """
        self._closed = False
        while not self._closed:
            session = self._require_session()
            url = self._ws_url()
            try:
                async with session.ws_connect(
                    url, headers=self._ws_headers(), heartbeat=30
                ) as ws:
                    self._ws = ws
                    self._backoff.reset()
                    logger.debug("client1322: connected to %s", _redact(url))
                    async for message in ws:
                        if message.type == aiohttp.WSMsgType.TEXT:
                            try:
                                payload = json.loads(message.data)
                            except json.JSONDecodeError:
                                logger.warning(
                                    "client1322: dropped non-JSON frame: %.200s",
                                    message.data,
                                )
                                continue
                            try:
                                yield self._parse(payload)
                            except Exception:
                                logger.exception(
                                    "client1322: failed to parse event: %.200s",
                                    message.data,
                                )
                        elif message.type in _TERMINAL_WS_TYPES:
                            break
                        # BINARY/PING/PONG frames: nothing to surface to callers.
            except (aiohttp.ClientError, OSError) as exc:
                logger.warning("client1322: websocket connection lost: %s", _redact(exc))
            finally:
                self._ws = None

            if self._closed or not self.auto_reconnect:
                return

            delay = self._backoff.next()
            logger.info("client1322: reconnecting in %.1fs", delay)
            await asyncio.sleep(delay)

    # -- REST ------------------------------------------------------------

    async def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        session = self._require_session()
        url = f"{self.rest_base}{path}"
        extra_headers = kwargs.pop("headers", None) or {}
        headers = {**self._rest_headers(), **extra_headers}
        async with session.request(method, url, headers=headers, **kwargs) as resp:
            text = await resp.text()
            data: Any = None
            if text:
                try:
                    data = json.loads(text)
                except json.JSONDecodeError:
                    data = text
            if resp.status >= 400:
                raise APIError(
                    f"{method} {path} failed with HTTP {resp.status}",
                    status=resp.status,
                    payload=data,
                )
            return data


class KeyedWsAdapter(BaseAdapter):
    """Base for the sources whose stream takes a separate WS key as ``?key=``.

    Truth Social, Instagram, Binance Square and News. Each account has its own
    WebSocket path and a WS key that is not the API key; the API key is
    refused on the stream.

    :param ws_url: full WebSocket URL. Used as is, plus ``ws_key`` when one is
        given and the URL has no ``key`` parameter yet.
    :param ws_path: WebSocket path, joined to the source's host.
    :param ws_key: the WS key.

    Whatever is missing is read from the account over REST, once, before
    :meth:`stream` connects.
    """

    #: Source name for error messages, e.g. "Instagram".
    source: str
    #: Host that a WebSocket path is joined to, e.g. "truth.1322.io".
    ws_host: str

    def __init__(
        self,
        api_key: str,
        *,
        ws_path: str | None = None,
        ws_key: str | None = None,
        ws_url: str | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(api_key, **kwargs)
        self.ws_path = ws_path
        self.ws_key = ws_key
        self._ws_url_override = ws_url
        self._issued_url: str | None = None

    @abstractmethod
    async def _fetch_ws(self) -> tuple[str | None, str | None]:
        """Read this account's WebSocket URL and WS key over REST."""

    def _join_path(self, path: str | None) -> str | None:
        return f"wss://{self.ws_host}/{path.lstrip('/')}" if path else None

    async def _resolve_ws(self) -> None:
        if self._ws_url_override or (self.ws_path and self.ws_key):
            return
        url, key = await self._fetch_ws()
        self._issued_url = url
        self.ws_key = self.ws_key or key
        if not (self.ws_path or self._issued_url) or not self.ws_key:
            raise ConfigurationError(
                f"{self.source}: this account has no WebSocket URL or WS key. "
                "Check that your plan includes WebSocket delivery "
                "(https://1322.io/pricing)."
            )

    def _ws_url(self) -> str:
        if self._ws_url_override:
            if self.ws_key:
                return with_ws_key(self._ws_url_override, self.ws_key)
            return self._ws_url_override
        url = self._join_path(self.ws_path) or self._issued_url
        if not (url and self.ws_key):
            raise RuntimeError(
                "WebSocket URL not resolved yet; call 'await adapter._resolve_ws()' "
                "(done automatically by stream()), or pass ws_url, or ws_path and "
                "ws_key, explicitly."
            )
        return with_ws_key(url, self.ws_key)

    def _ws_headers(self) -> dict[str, str]:
        return {}

    async def stream(self) -> AsyncIterator[Any]:
        await self._resolve_ws()
        async for event in super().stream():
            yield event

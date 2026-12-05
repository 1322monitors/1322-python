"""Parsing of FOMO WebSocket frames: the status frame and the {v, t, op, id, ts, d} envelope.

Shapes match the documented FomoEvent envelope and the thesis / trade /
token_verified / new_account / multi_user / profile_update examples at
https://1322.io/docs. All traders and coins are fictional.
"""

from __future__ import annotations

import pytest

from client1322.exceptions import UnknownEventError
from client1322.platforms.fomo import (
    FomoLiveModeActivated,
    FomoNewAccountEvent,
    FomoProfileUpdateEvent,
    FomoSignalEvent,
    FomoThesisEvent,
    FomoTokenVerifiedEvent,
    FomoTradeEvent,
    parse_fomo_event,
)

COIN = {
    "networkId": 1399811149,
    "network": "solana",
    "address": "Exmp1eCoinMint4Fake9aBcDeFgHjKmNpQrStUvWxYz",
    "symbol": "EXMPL",
}
USER = {"id": "8b3f1d2e-4a6c-4e9b-a1d7-2f5c9e0b3a48", "username": "exampletrader", "displayName": "Example Trader"}


def envelope(op: str, event_id: str, **d):
    return {"v": 1, "t": "account", "op": op, "id": event_id, "ts": 1760537001412, "d": {"platform": "fomo", **d}}


def test_parse_live_mode_status_frame():
    event = parse_fomo_event({"status": "LIVE_MODE_ACTIVATED", "platform": "fomo"})
    assert isinstance(event, FomoLiveModeActivated)
    assert event.platform == "fomo"


def test_parse_thesis():
    raw = envelope(
        "thesis",
        "fomo:thesis:5c0e2a91",
        author=USER,
        coin=COIN,
        thesis={"id": "5c0e2a91", "text": "Volume is building into the weekly level.", "createdAt": 1760537000981, "likes": 12},
        position={"usdValue": "1250.5", "unrealizedPnlUsd": "84.2"},
    )
    event = parse_fomo_event(raw)
    assert isinstance(event, FomoThesisEvent)
    assert event.id == "fomo:thesis:5c0e2a91"
    assert event.ts == 1760537001412
    assert event.author["username"] == "exampletrader"
    assert event.coin["symbol"] == "EXMPL"
    assert event.thesis["likes"] == 12
    assert event.position == {"usdValue": "1250.5", "unrealizedPnlUsd": "84.2"}


def test_parse_trade_amounts_are_decimal_strings():
    raw = envelope(
        "trade",
        "fomo:trade:9d2c41f0",
        side="buy",
        kind="swap",
        user=USER,
        coin=COIN,
        trade={"usdAmount": "2500", "tokenAmount": "606796.11", "priceUsd": "0.00412", "isFirstBuy": True},
    )
    event = parse_fomo_event(raw)
    assert isinstance(event, FomoTradeEvent)
    assert event.side == "buy"
    assert event.kind == "swap"
    assert event.trade["usdAmount"] == "2500"
    assert event.trade["isFirstBuy"] is True


def test_parse_token_verified_and_new_account():
    verified = parse_fomo_event(envelope("token_verified", "fomo:verified:1", coin=COIN, verifiedAt=1760537190000))
    assert isinstance(verified, FomoTokenVerifiedEvent)
    assert verified.verified_at == 1760537190000

    joined = parse_fomo_event(
        envelope(
            "new_account",
            "fomo:join:2e7f9a10",
            user={"username": "newtrader", "twitter": "newtrader"},
            wallets={"solana": "NewWa11etFake8bCdEfGhJkMnPqRsTuVwXyZ2345678"},
            smartFollowerCount=12,
            createdAt=1760537280000,
        )
    )
    assert isinstance(joined, FomoNewAccountEvent)
    assert joined.smart_follower_count == 12
    assert "solana" in joined.wallets


@pytest.mark.parametrize(
    ("op", "kind"),
    [("multi_user", "multi_user_buy"), ("listing", "new_token_listing"), ("milestone", "user_trade_profit_milestone")],
)
def test_parse_signal_ops(op, kind):
    event = parse_fomo_event(envelope(op, f"fomo:feed:{op}", kind=kind, coin=COIN, body={}, createdAt=1760537400000))
    assert isinstance(event, FomoSignalEvent)
    assert event.op == op
    assert event.kind == kind
    assert event.user is None  # present only when the signal names a trader


def test_parse_profile_update():
    raw = envelope(
        "profile_update",
        "fomo:profile:8b3f1d2e:1760537501225:a1b2c3d4",
        user={**USER, "username": "newhandle"},
        changes={"username": "newhandle"},
        previous={"username": "oldhandle"},
        observedAt=1760537501225,
    )
    event = parse_fomo_event(raw)
    assert isinstance(event, FomoProfileUpdateEvent)
    assert event.changes == {"username": "newhandle"}
    assert event.previous == {"username": "oldhandle"}
    assert event.observed_at == 1760537501225


def test_unknown_fomo_op_raises():
    with pytest.raises(UnknownEventError):
        parse_fomo_event(envelope("something_else", "fomo:x:1"))

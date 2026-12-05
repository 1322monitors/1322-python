"""Parsing of TikTok WebSocket frames: 1322.tiktok.event.v1 and 1322.tiktok.media.v1.

Shapes match the documented TiktokEvent / TiktokEventObject /
TiktokMediaReadyEvent types at https://1322.io/docs and the example frame at
https://1322.io/docs/tiktok. All accounts are fictional.
"""

from __future__ import annotations

import pytest

from client1322.exceptions import UnknownEventError
from client1322.platforms.tiktok import (
    TikTokContentEvent,
    TikTokMediaReadyEvent,
    parse_tiktok_event,
)

UPLOAD = {
    "schema": "1322.tiktok.event.v1",
    "event_id": "01J9Z8QX4T7C2V1M0K3R5B6N7P",
    "sequence": 4821,
    "type": "tiktok.upload.created",
    "platform": "tiktok",
    "account": {"username": "examplecreator", "display_name": "Example Creator", "sec_uid": "MS4wLjABAAAA-example"},
    "object": {
        "video_id": "7300000000000000000",
        "url": "https://www.tiktok.com/@examplecreator/video/7300000000000000000",
        "kind": "video",
        "description": "studio day @friendcreator #launch",
        "hashtags": ["launch"],
        "mentions": ["friendcreator"],
        "duration": 27,
        "music": {"title": "original sound - examplecreator", "original": True, "duration": 27},
    },
    "occurred_at": "2026-10-15T14:03:11Z",
    "observed_at": "2026-10-15T14:03:12Z",
    "delivery": {"mode": "live_only"},
}


def test_parse_upload_event():
    event = parse_tiktok_event(UPLOAD)
    assert isinstance(event, TikTokContentEvent)
    assert event.type == "tiktok.upload.created"
    assert event.event_id == "01J9Z8QX4T7C2V1M0K3R5B6N7P"
    assert event.sequence == 4821
    assert event.account["username"] == "examplecreator"
    assert "verified" not in event.account  # absent unless verified
    assert event.object["kind"] == "video"
    assert event.object["hashtags"] == ["launch"]
    assert event.object["music"]["original"] is True
    assert event.occurred_at == "2026-10-15T14:03:11Z"
    assert event.raw is UPLOAD


def test_parse_repost_event_original_author_is_an_object():
    raw = {
        **UPLOAD,
        "event_id": "01J9Z8QX4T7C2V1M0K3R5B6N7Q",
        "type": "tiktok.repost.created",
        "object": {
            "video_id": "7300000000000000001",
            "url": "https://www.tiktok.com/@othercreator/video/7300000000000000001",
            "original_author": {"username": "othercreator", "sec_uid": "MS4wLjABAAAB-example", "verified": True},
        },
        "occurred_at": None,
    }
    event = parse_tiktok_event(raw)
    assert isinstance(event, TikTokContentEvent)
    assert event.object["original_author"]["username"] == "othercreator"
    assert event.object["original_author"]["verified"] is True
    assert event.occurred_at is None


def test_live_start_and_end_share_room_id():
    start = {
        **UPLOAD,
        "event_id": "01J9Z8QX4T7C2V1M0K3R5B6N7R",
        "type": "tiktok.live.started",
        "object": {"room_id": "7400000000000000000"},
        "occurred_at": None,
    }
    end = {**start, "event_id": "01J9Z8QX4T7C2V1M0K3R5B6N7S", "type": "tiktok.live.ended"}
    started = parse_tiktok_event(start)
    ended = parse_tiktok_event(end)
    assert started.type == "tiktok.live.started"
    assert ended.type == "tiktok.live.ended"
    assert started.object["room_id"] == ended.object["room_id"]


def test_parse_media_ready_frame():
    raw = {
        "schema": "1322.tiktok.media.v1",
        "event_id": UPLOAD["event_id"],
        "type": "tiktok.media.ready",
        "platform": "tiktok",
        "observed_at": "2026-10-15T14:03:20Z",
        "object": {
            "video_id": "7300000000000000000",
            "media_url": "https://tiktok.1322.io/v1/media/7300000000000000000.mp4?exp=1&sig=example",
        },
    }
    event = parse_tiktok_event(raw)
    assert isinstance(event, TikTokMediaReadyEvent)
    assert event.event_id == UPLOAD["event_id"]  # same event as the upload, not a new post
    assert event.object["media_url"].startswith("https://tiktok.1322.io/v1/media/")


def test_unknown_tiktok_event_type_raises():
    with pytest.raises(UnknownEventError):
        parse_tiktok_event({"type": "tiktok.something.else"})

"""TikTok: stream uploads, reposts, LIVE starts and ends, and media-ready frames.

TikTok uses two separate keys, both on the API access page in your 1322
dashboard: the API key (REST) and the WebSocket key (the stream, sent as the
X-WS-Key header). The stream path is read from GET /v1/ws/status.
The stream needs the TikTok WebSocket add-on (+$100/month on a TikTok
plan, included in a Pack): https://1322.io/pricing

    export TIKTOK_API_KEY=YOUR_API_KEY_HERE
    export TIKTOK_WS_KEY=YOUR_WS_KEY_HERE
    python tiktok_example.py
"""

from __future__ import annotations

import asyncio
import os

from client1322 import Client
from client1322.platforms.tiktok import TikTokContentEvent, TikTokMediaReadyEvent

API_KEY = os.environ.get("TIKTOK_API_KEY", "YOUR_API_KEY_HERE")
WS_KEY = os.environ.get("TIKTOK_WS_KEY", "YOUR_WS_KEY_HERE")


async def main() -> None:
    async with Client(platform="tiktok", api_key=API_KEY, ws_key=WS_KEY) as client:
        tracked = await client.list_tracked()
        print(f"Tracking {tracked.get('count', 0)} creators")

        async for event in client.stream():
            if isinstance(event, TikTokMediaReadyEvent):
                # Same event_id as an earlier upload: attach the file, do not post again.
                print(f"[media ready] {event.event_id}: {event.object.get('media_url')}")
                continue
            if not isinstance(event, TikTokContentEvent):
                continue
            user = event.account.get("username")
            obj = event.object
            if event.type == "tiktok.upload.created":
                print(f"[{obj.get('kind', 'video')}] @{user}: {obj.get('description', '')} {obj.get('url')}")
            elif event.type == "tiktok.repost.created":
                original = (obj.get("original_author") or {}).get("username")
                print(f"[repost] @{user} of @{original}: {obj.get('url')}")
            elif event.type == "tiktok.live.started":
                print(f"[LIVE] @{user} went live, room {obj.get('room_id')}")
            elif event.type == "tiktok.live.ended":
                # Sent once the end is confirmed; same room_id as the start.
                print(f"[LIVE ended] @{user}, room {obj.get('room_id')}")


if __name__ == "__main__":
    asyncio.run(main())

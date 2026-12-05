"""FOMO: stream theses and trades for the traders and coins you track.

FOMO uses one key for REST and the WebSocket. The stream URL and key are
read from GET /v1/dashboard. FOMO is an independent social trading app;
1322 is not affiliated with or endorsed by FOMO.

    export FOMO_API_KEY=YOUR_API_KEY_HERE
    python fomo_example.py
"""

from __future__ import annotations

import asyncio
import os

from client1322 import Client
from client1322.platforms.fomo import (
    FomoLiveModeActivated,
    FomoThesisEvent,
    FomoTokenVerifiedEvent,
    FomoTradeEvent,
)

API_KEY = os.environ.get("FOMO_API_KEY", "YOUR_API_KEY_HERE")


async def main() -> None:
    async with Client(platform="fomo", api_key=API_KEY) as client:
        tracked = await client.list_tracked()
        print(f"Tracking {len(tracked.get('users', []))} users and {len(tracked.get('coins', []))} coins")

        async for event in client.stream():
            if isinstance(event, FomoLiveModeActivated):
                print("connected")
            elif isinstance(event, FomoThesisEvent):
                print(f"[thesis] {event.author.get('username')} on {event.coin.get('symbol')}: {event.thesis.get('text')}")
            elif isinstance(event, FomoTradeEvent):
                print(f"[trade] {event.user.get('username')} {event.side} {event.coin.get('symbol')} ${event.trade.get('usdAmount')}")
            elif isinstance(event, FomoTokenVerifiedEvent):
                print(f"[verified] {event.coin.get('symbol')}")


if __name__ == "__main__":
    asyncio.run(main())

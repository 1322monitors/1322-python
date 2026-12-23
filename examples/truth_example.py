"""Truth Social: stream posts for your tracked accounts.

Requires a Truth Social API key from https://1322.io. The WebSocket URL and
its separate WS key are read from GET /v1/dashboard before connecting.

    export TRUTH_API_KEY=YOUR_API_KEY_HERE
    python truth_example.py
"""

from __future__ import annotations

import asyncio
import os

from client1322 import Client

API_KEY = os.environ.get("TRUTH_API_KEY", "YOUR_API_KEY_HERE")


async def main() -> None:
    async with Client(platform="truth", api_key=API_KEY) as client:
        limits = await client.limits()
        print(f"Tracking {limits['current_tracked']}/{limits['max_tracked']} accounts.")

        async for post in client.stream():
            label = "retruth" if post.is_retruth else ("quote" if post.is_quote else "post")
            print(f"[{label}] @{post.username}: {post.text[:120]}")
            if post.media:
                print(f"  media: {[m.get('url') for m in post.media]}")


if __name__ == "__main__":
    asyncio.run(main())

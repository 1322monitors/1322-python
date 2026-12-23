# Changelog

All notable changes to `1322-python` (import name `client1322`).

## 0.2.1 - 2026-12-23

Fixes the WebSocket URL and key of four sources. Please update if you stream
Instagram, Binance Square, News or Truth Social with this package.

- **Instagram**: the client connected to a shared path with the API key,
  which the stream refuses. It now reads your own `ws_url` and `ws_key` from
  `GET /v1/dashboard`. New options: `ws_url`, `ws_path`, `ws_key`.
- **Binance Square**: the WebSocket path and key are now read from
  `GET /v1/ws/status` (new `client.ws_status()`), not from
  `GET /v1/dashboard`, which does not return them.
- **News**: the stream URL is now built from `ws_url` and `ws_key` of
  `GET /v1/dashboard`; the `ws_path` field used before does not exist.
- **Truth Social**: `ws_path` and `ws_key` are now optional. If omitted, they
  are read from `GET /v1/dashboard`.
- **YouTube**: the client no longer sends the API key as a header on the
  WebSocket handshake. The stream takes the WS key in the URL.
- New `client.dashboard()` for Instagram and Truth Social.
- When an account has no WebSocket URL or key, `stream()` raises
  `ConfigurationError` with a clear message.
- The key of a WebSocket URL no longer appears in log lines.
- README: Copy URL is on the Workspace page of the dashboard.

## 0.2.0 - 2026-12-05

The client now covers all eight 1322 sources. No changes to the six
existing adapters.

- TikTok (`platform="tiktok"`): `TikTokContentEvent` (upload, repost, LIVE
  start, LIVE end; schema `1322.tiktok.event.v1`) and
  `TikTokMediaReadyEvent` (schema `1322.tiktok.media.v1`), with TypedDicts
  for the account, object, music and original author. `ws_key` (the
  separate WebSocket key) is required and sent as the `X-WS-Key` header; a
  `ws_key` equal to `api_key` is refused. The stream path is read from
  `GET /v1/ws/status` unless `ws_path` or `ws_url` is passed. REST helpers:
  `track`, `untrack` (username, `sec_uid` or `track_id`), `list_tracked`,
  `dashboard`, `status`, `limits`, `ws_status`, `health`.
- FOMO (`platform="fomo"`): `FomoLiveModeActivated` for the first frame,
  then `FomoThesisEvent`, `FomoTradeEvent`, `FomoTokenVerifiedEvent`,
  `FomoNewAccountEvent`, `FomoSignalEvent` (`multi_user`, `listing`,
  `milestone`) and `FomoProfileUpdateEvent`. `ws_url` and `ws_key` are
  read from `GET /v1/dashboard` unless `ws_url` is passed. REST helpers:
  `track_user`, `untrack_user`, `track_coin`, `untrack_coin`, `set_feeds`,
  `set_filters`, `list_tracked` (`GET /v1/tracked`), `dashboard`,
  `ws_status`.
- Examples: `examples/tiktok_example.py`, `examples/fomo_example.py`.
  `.env.example` adds the TikTok and FOMO keys.
- README: all eight sources. It says which plans include WebSocket
  delivery (X, Instagram, FOMO) and which need the paid add-on (Truth
  Social, YouTube, TikTok, Binance Square, News), with a link to
  https://1322.io/pricing. News delivery is described as sub-second from
  the moment the article is publicly available; an outlet's own publish
  time can be earlier than that moment, so 1322 clocks News from public
  availability.

## 0.1.2 - 2026-11-22

No API changes. One merge fix; the rest is metadata, docs, type hints and
examples.

- Fixed: `TweetMerger` / `merge_tweet` no longer let a later stage's empty
  value (`[]`, `{}`, `""`) overwrite a filled one, for example `body.urls`,
  `body.mentions` or `card`. This is the documented "never overwrite a
  populated field with null/empty" rule; before, only `null` was skipped.
- Type hints corrected to the documented frames (no runtime effect):
  YouTube channel fields are all `str | None` and include `avatar`; video
  adds `description`, `published_at`, `updated_at` and the optional
  `view_count`, `duration_display` and open `metadata`; images add
  `thumbnail_small`. Binance Square `MediaItem` uses `kind` (not `type`)
  plus `preview`, `mime_type`, `duration_s` and `scope`; `PostQuote` uses
  `link` (not `url`) with the documented author, sentiment, media and
  `nested` fields; `PostPoll`, `PostTranslation`, `SpaceLiveReplay` and
  `PostResolvedLink` match the docs, and `PostLink` is added.
- X example and README: the merge loop also handles
  `tweet.update.expanded`, the stage that carries the full text.
- Package metadata: author and maintainer are "1322 Monitors"
  <support@1322.io>; the homepage is https://1322.io/docs; repository,
  source, issue and changelog links point at
  https://github.com/1322monitors/1322-python (README links moved to the
  1322monitors organization too). New summary and keywords.
- `client1322.__version__` now matches the package version (0.1.1 still
  reported `0.1.0`).
- README: the client covers six of 1322's eight sources (X, Truth Social,
  Instagram, YouTube, Binance Square, News); TikTok and FOMO are not in this
  client yet. Each source has its own WebSocket feed and key. Added the
  plan price line and the evaluation note, per-source docs links and the
  documented dedupe field per source. Examples and test fixtures use
  fictional accounts. Links to repo files are absolute, so they also work
  on the PyPI page.
- YouTube: docs corrected. YouTube REST (track, untrack, list, dashboard)
  is documented at https://1322.io/docs/youtube but not wrapped by this
  client yet; the stream URL is the dashboard `ws_url` with `?key=<ws_key>`
  appended. Docstrings, the missing-`ws_url` error message,
  `examples/youtube_example.py` and `.env.example` updated to match.

## 0.1.1 - 2026-09-15

Tagged on GitHub; not published to PyPI.

- README: PyPI is the install path, related repositories added.

## 0.1.0 - 2026-07-28

- First release: async client for X, Truth Social, Instagram, YouTube,
  Binance Square and News with typed events, auto-reconnect with capped
  exponential backoff, additive X tweet merge and per-source REST helpers.

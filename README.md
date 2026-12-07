# clipcast

**Turn long videos and live streams into captioned vertical shorts, then auto-post them to YouTube Shorts, TikTok and Instagram Reels on your schedule.**

Send one link from **YouTube, Twitch or Kick** and walk away. clipcast checks if it's a live stream or a finished video, clips it (live streams get clipped while they're still going), picks moments that match the **angle** you choose, adds a hook title and word-by-word captions, and posts one clip every N minutes or hours.

**100% free to run.** No paid APIs needed: transcription runs on your machine, moment picking works without an AI key, and only platforms with free posting APIs are switched on.

```bash
clipcast go "https://youtube.com/watch?v=..." -n 5 --every 1h --angle funny --layout zoom --to youtube,tiktok
```

```
YouTube / Twitch / Kick link or live channel
        │
        ▼
  download / record ──► transcribe (Whisper, local) ──► pick best moments (AI or heuristics)
                                                                │
        ┌───────────────────────────────────────────────────────┘
        ▼
  render 9:16 + animated captions (FFmpeg) ──► per-platform captions ──► post queue
                                                                            │
                                              YouTube · TikTok · Instagram · X
```

## Features

- **One command, hands-off**: `clipcast go <link>` works for live streams and finished videos
- **You set the schedule**: how many clips, and one post every 1 minute, 30 minutes, 2 hours...
- **Angles**: tell it what kind of moments you want: `funny`, `hype`, `insight`, `drama`, `motivational`, `story`
- **Layouts**: `blur` (full frame), `crop` (fills the screen), `zoom` (fills + slow push-in), plus a hook title bar on top
- **Live auto-clipping** on **YouTube, Twitch and Kick**: clips every few minutes while the stream is live, stops when it ends
- **Any YouTube video, VOD or local file** in, ready-to-post shorts out
- **Local transcription** with [faster-whisper](https://github.com/SYSTRAN/faster-whisper), no paid speech API needed
- **Smart moment picking** with any OpenAI-compatible model (OpenAI, Groq, OpenRouter, local Ollama), plus a free built-in fallback
- **Animated captions** with word highlighting, in bold or minimal style
- **Blur or crop** vertical layouts
- **Per-platform captions** sized to each platform's limits
- **Post queue** with spacing, retries and status, stored in SQLite
- **Plugin posters**: add a new platform in one file
- **X captions included**: X auto-posting is off (its API is paid), but every clip gets an X caption you can post by hand

## Telegram control

`clipcast bot` lets you drive everything from a Telegram chat: send a link, tap buttons to choose clips, angle, layout, platforms and posting gap, approve each clip or let it auto-post. See [docs/GETTING_STARTED.md](docs/GETTING_STARTED.md#control-it-from-telegram).

## Quick start

**New to this? Follow the [step-by-step guide for Windows](docs/GETTING_STARTED.md).** It needs no coding.

You need Python 3.10+ and [FFmpeg](https://ffmpeg.org/download.html) on your PATH.

```bash
git clone https://github.com/cloverjat/clipcast.git
cd clipcast
pip install -e ".[all]"
cp config.example.yaml config.yaml
cp .env.example .env

clipcast doctor                                   # check your setup
clipcast clip "https://youtube.com/watch?v=..." -n 3
```

Clips land in `clipcast_data/clips/<video-id>/`, each with a `.json` file that holds its captions.

### Hands-off mode

```bash
# Finished video: make 5 funny clips, post one every hour to YouTube and TikTok
clipcast go "https://youtube.com/watch?v=..." -n 5 --every 1h --angle funny --to youtube,tiktok

# Live stream: clips 2 moments from every 10 minutes of stream until it ends, posts every 30 min
clipcast go "https://youtube.com/watch?v=LIVE_ID" -n 2 --every 30m --angle hype --layout zoom
```

`go` keeps running until every clip is posted, then exits. Add `--dry-run` to try it without posting.

| Option | What it does | Example |
|---|---|---|
| `-n` | Number of clips (live streams: per 10-minute chunk) | `-n 5` |
| `--every` | Time between posts on each platform | `1m`, `30m`, `2h`, `1h30m` |
| `--angle` | Kind of moments to pick | `any` `funny` `hype` `insight` `drama` `motivational` `story` |
| `--layout` | How the video fills the vertical frame | `blur` `crop` `zoom` |
| `--no-title` | Hide the hook title at the top | |
| `--to` | Where to post | `youtube,tiktok,instagram` |

### Auto-posting

1. Turn on platforms in `config.yaml`, for example `post.platforms: [youtube, tiktok]`
2. Add credentials to `.env` (see [Platform setup](#platform-setup))
3. Run:

```bash
clipcast clip "https://youtube.com/watch?v=..."   # makes clips and queues posts
clipcast post --loop                              # posts on schedule
clipcast status                                   # see what's queued, posted or failed
```

Use `--dry-run` on `post` or `watch` to see what would be posted without posting.

### Live streams

```bash
clipcast watch https://youtube.com/@channelname
```

clipcast checks whether the channel is live every couple of minutes. While it is, clipcast records 10-minute chunks, clips each one, and posts on schedule. Your machine needs to stay on for this.

### Docker

```bash
docker compose run --rm clipcast clip "https://youtube.com/watch?v=..."
docker compose up -d   # runs `clipcast post --loop` in the background
```

## Platform setup

| Platform | What you need | Notes |
|---|---|---|
| **YouTube Shorts** | Google Cloud project with YouTube Data API v3, OAuth client (Desktop) saved as `client_secret.json`, then `clipcast auth youtube` | The default quota allows only a few uploads per day. Unverified apps may have uploads locked to private. |
| **TikTok** | App on [developers.tiktok.com](https://developers.tiktok.com) with Content Posting API, plus a user access token | Until TikTok audits your app, direct posts are private only. Use `mode: draft` to send clips to your TikTok inbox. |
| **Instagram Reels** | Business or Creator account linked to a Facebook Page, a Meta app with `instagram_content_publish`, and a long-lived token | Uploads directly, no public hosting needed. |
| **X** | Off for now | X's API charges for video posting, so it's blocked to keep clipcast free. Every clip's `.json` has an X caption so you can post it yourself. The poster code is kept in `posters/x.py` for later. |

## AI providers

Leave the key empty and clipcast uses a built-in scorer that follows your chosen angle. It's free and works offline. For smarter picks without paying, use a free-tier provider like Groq or run a model locally with Ollama:

```bash
# Groq (fast, has a free tier)
CLIPCAST_AI_BASE_URL=https://api.groq.com/openai/v1
CLIPCAST_AI_MODEL=llama-3.3-70b-versatile
CLIPCAST_AI_API_KEY=...

# Fully local with Ollama
CLIPCAST_AI_BASE_URL=http://localhost:11434/v1
CLIPCAST_AI_MODEL=llama3.1
```

## Use it responsibly

Only clip and post content you own or have permission to use. Reposting other creators' streams without permission can get your accounts struck or banned. Follow each platform's terms and API policies, and don't use clipcast for spam.

## Roadmap

- [ ] Face tracking for smarter vertical crops
- [ ] Web dashboard to review clips before they post
- [ ] Facebook Reels, Threads and Bluesky posters
- [ ] Emoji and sound-effect auto-placement on key words
- [ ] Telegram bot: send a link from your phone to start a run
- [ ] Caption translation

See [open issues](https://github.com/cloverjat/clipcast/issues). Anything tagged `good first issue` is a great place to start.

## Contributing

PRs are welcome, especially new posters and sources. Read [CONTRIBUTING.md](CONTRIBUTING.md) to get set up in a few minutes.

## License

MIT © Clover

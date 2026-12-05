# clipcast

**Turn long videos and live streams into captioned vertical shorts, then auto-post them to YouTube Shorts, TikTok, Instagram Reels and X.**

Paste a YouTube link, or point clipcast at a channel and it clips the stream while it's live. It finds the best moments, reframes them to 9:16, burns in word-by-word captions, writes a caption for each platform, and posts on a schedule you control.

Self-hosted, open source, and free to run. Bring your own API keys.

```
YouTube link / live channel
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

- **Any YouTube video, VOD or local file** in, ready-to-post shorts out
- **Live auto-clipping**: watches a channel and clips every few minutes while it's live
- **Local transcription** with [faster-whisper](https://github.com/SYSTRAN/faster-whisper), no paid speech API needed
- **Smart moment picking** with any OpenAI-compatible model (OpenAI, Groq, OpenRouter, local Ollama), plus a free built-in fallback
- **Animated captions** with word highlighting, in bold or minimal style
- **Blur or crop** vertical layouts
- **Per-platform captions** sized to each platform's limits
- **Post queue** with spacing, retries and status, stored in SQLite
- **Plugin posters**: add a new platform in one file

## Quick start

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
| **X** | Developer app with read/write access and user access token and secret | Video upload may need a paid API tier. |

## AI providers

Leave the key empty and clipcast uses a built-in scorer. It's free and works offline. For better picks, set any OpenAI-compatible endpoint:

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
- [ ] Twitch and Kick live sources
- [ ] Web dashboard to review clips before they post
- [ ] Facebook Reels, Threads and Bluesky posters
- [ ] Emoji and sound-effect auto-placement on key words
- [ ] Caption translation

See [open issues](https://github.com/cloverjat/clipcast/issues). Anything tagged `good first issue` is a great place to start.

## Contributing

PRs are welcome, especially new posters and sources. Read [CONTRIBUTING.md](CONTRIBUTING.md) to get set up in a few minutes.

## License

MIT © Clover

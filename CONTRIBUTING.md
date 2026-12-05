# Contributing to clipcast

Thanks for helping. Small PRs are great.

## Setup

```bash
git clone https://github.com/<you>/clipcast.git
cd clipcast
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[all,dev]"
pytest
ruff check .
```

You need FFmpeg installed for the render tests.

## Project layout

```
clipcast/
  sources/     where videos come from (YouTube, live streams)
  transcribe.py  speech-to-text with word timings
  highlights.py  picks the best moments
  subtitles.py   animated caption file (.ass)
  render.py      FFmpeg cut, vertical reframe and captions
  social.py      per-platform caption text
  posters/       one file per platform
  queue.py       SQLite post queue
  pipeline.py    ties it all together
  cli.py         commands
```

## Adding a platform

1. Create `clipcast/posters/<name>.py` with a class that subclasses `Poster`. Set `name` and `required_env`, then implement `post(video, caption) -> PostResult`. Raise `PosterError` on failure.
2. Add it to `REGISTRY` in `clipcast/posters/__init__.py`.
3. Add a caption length limit and style in `social.py`.
4. Document the env vars in `.env.example` and the README table.
5. Add a test that mocks the HTTP calls.

## Adding a source

Sources return a `SourceVideo` (path, title, url, id). Look at `sources/youtube.py` and add yours next to it.

## Guidelines

- Keep new dependencies optional where you can, as extras in `pyproject.toml`.
- Never commit keys, tokens or downloaded videos.
- Describe what you tested in the PR.
- Be kind in reviews and issues.

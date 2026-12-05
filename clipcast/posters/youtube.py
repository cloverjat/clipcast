"""YouTube Shorts via the YouTube Data API v3.

Setup: create an OAuth client (Desktop app) in Google Cloud, enable "YouTube Data API v3",
download the JSON, then run `clipcast auth youtube`.
Note: the default API quota allows only a handful of uploads per day per project, and
uploads from unverified projects may be locked to private until Google audits the app.
"""
from __future__ import annotations

import os
from pathlib import Path

from .base import Poster, PosterError, PostResult

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]


def _token_path() -> Path:
    return Path(os.getenv("YOUTUBE_TOKEN_FILE", "youtube_token.json"))


def authorize() -> None:
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError as exc:
        raise SystemExit("Run: pip install 'clipcast[youtube]'") from exc
    secrets = os.getenv("YOUTUBE_CLIENT_SECRETS", "client_secret.json")
    if not Path(secrets).exists():
        raise SystemExit(f"OAuth client file not found: {secrets}")
    flow = InstalledAppFlow.from_client_secrets_file(secrets, SCOPES)
    creds = flow.run_local_server(port=0)
    _token_path().write_text(creds.to_json())
    print(f"Saved YouTube token to {_token_path()}")


class YouTubePoster(Poster):
    name = "youtube"

    def check(self) -> None:
        if not _token_path().exists():
            raise PosterError("youtube: no token yet, run `clipcast auth youtube`")

    def _service(self):
        try:
            from google.auth.transport.requests import Request
            from google.oauth2.credentials import Credentials
            from googleapiclient.discovery import build
        except ImportError as exc:
            raise PosterError("Run: pip install 'clipcast[youtube]'") from exc
        creds = Credentials.from_authorized_user_file(str(_token_path()), SCOPES)
        if creds.expired and creds.refresh_token:
            creds.refresh(Request())
            _token_path().write_text(creds.to_json())
        return build("youtube", "v3", credentials=creds, cache_discovery=False)

    def post(self, video: Path, caption: str) -> PostResult:
        self.check()
        from googleapiclient.http import MediaFileUpload

        title = caption if "#shorts" in caption.lower() else f"{caption} #shorts"
        body = {
            "snippet": {
                "title": title[:100],
                "description": self.options.get("description", caption),
                "categoryId": str(self.options.get("category_id", 22)),
            },
            "status": {
                "privacyStatus": self.options.get("privacy", "public"),
                "selfDeclaredMadeForKids": False,
            },
        }
        try:
            req = self._service().videos().insert(
                part="snippet,status",
                body=body,
                media_body=MediaFileUpload(str(video), chunksize=-1, resumable=True, mimetype="video/mp4"),
            )
            resp = None
            while resp is None:
                _status, resp = req.next_chunk()
        except Exception as exc:
            raise PosterError(f"youtube: {exc}") from exc
        vid = resp.get("id", "")
        return PostResult(self.name, True, f"https://youtube.com/shorts/{vid}", vid)

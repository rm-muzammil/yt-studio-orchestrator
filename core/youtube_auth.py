from pathlib import Path
from typing import Any

from core.config import STUDIO_ROOT, load_channel

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.force-ssl",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]


def _import_google_libs() -> tuple[Any, Any, Any, Any]:
    try:
        from google.auth.transport.requests import Request  # type: ignore
        from google.oauth2.credentials import Credentials  # type: ignore
        from google_auth_oauthlib.flow import InstalledAppFlow  # type: ignore
        from googleapiclient.discovery import build  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "Google API libraries not installed. Install with:\n"
            "  PIP_CACHE_DIR=/mnt/d/media-jobs/_cache/pip "
            "pip install google-api-python-client google-auth-oauthlib google-auth-httplib2"
        ) from exc
    return Request, Credentials, InstalledAppFlow, build


def _resolve_path(raw: str) -> Path:
    p = Path(raw)
    return p if p.is_absolute() else (STUDIO_ROOT / p)


def find_client_secret(channel_slug: str) -> Path:
    candidates = [
        STUDIO_ROOT / "channels" / channel_slug / "client_secret.json",
        STUDIO_ROOT / "config" / "google_client_secret.json",
    ]
    for p in candidates:
        if p.is_file():
            return p
    raise FileNotFoundError(
        "OAuth client secret JSON not found. Place your Google Cloud Desktop OAuth JSON at:\n"
        f"  {candidates[1]}\n"
        f"  (or per-channel at {candidates[0]})"
    )


def get_token_path(ch: dict[str, Any]) -> Path:
    raw = (ch.get("paths") or {}).get("oauth_token") or f"channels/{ch['slug']}/oauth_token.json"
    return _resolve_path(str(raw))


def authorize_channel(channel_slug: str, *, force_reauth: bool = False) -> Path:
    Request, Credentials, InstalledAppFlow, _build = _import_google_libs()
    ch = load_channel(channel_slug)
    token_path = get_token_path(ch)
    creds = None

    if token_path.is_file() and not force_reauth:
        creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)

    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    elif not creds or not creds.valid:
        secret = find_client_secret(channel_slug)
        flow = InstalledAppFlow.from_client_secrets_file(str(secret), SCOPES)
        print(f"Authorizing channel '{channel_slug}' — open the printed URL in your browser and select the matching brand account.")
        creds = flow.run_local_server(port=0, open_browser=False)

    token_path.parent.mkdir(parents=True, exist_ok=True)
    token_path.write_text(creds.to_json(), encoding="utf-8")
    return token_path


def build_clients(channel_slug: str) -> tuple[Any, Any]:
    Request, Credentials, _Flow, build = _import_google_libs()
    ch = load_channel(channel_slug)
    token_path = get_token_path(ch)
    if not token_path.is_file():
        raise FileNotFoundError(
            f"No OAuth token for '{channel_slug}' at {token_path}. "
            f"Run: python3 scripts/studio_cli.py auth --channel {channel_slug}"
        )
    creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        token_path.write_text(creds.to_json(), encoding="utf-8")
    if not creds.valid:
        raise RuntimeError(f"Token invalid for '{channel_slug}'. Re-run `studio_cli.py auth --channel {channel_slug} --force`.")

    yt = build("youtube", "v3", credentials=creds)
    yta = build("youtubeAnalytics", "v2", credentials=creds)
    return yt, yta

import json
from pathlib import Path
from typing import Any

from core.config import load_channel
from core.critic import resolve_job_dir
from core.state_db import init_db, upsert_channel, upsert_episode
from core.youtube_auth import build_clients


def _trim_tags(raw_tags: list[Any], budget: int = 480) -> list[str]:
    clean: list[str] = []
    used = 0
    for item in raw_tags:
        t = str(item).strip()
        if not t or t.lower() in {x.lower() for x in clean}:
            continue
        cost = len(t) + (1 if clean else 0)
        if used + cost > budget:
            break
        clean.append(t)
        used += cost
    return clean


def _find_master_video(job_dir: Path, explicit: str) -> Path:
    if explicit:
        p = Path(explicit)
        if not p.is_absolute():
            p = job_dir / p
        if not p.is_file():
            raise FileNotFoundError(f"Video file not found: {p}")
        return p
    masters = sorted(
        job_dir.glob("episode_master*.mp4"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if masters:
        return masters[0]
    raise FileNotFoundError(f"No episode_master*.mp4 found in {job_dir}. Pass --video explicitly.")


def _find_captions(job_dir: Path) -> Path | None:
    srts = sorted(job_dir.glob("captions*.srt"), key=lambda p: p.stat().st_mtime, reverse=True)
    return srts[0] if srts else None


def upload_episode(
    channel_slug: str,
    episode_slug: str,
    *,
    video_path: str = "",
    title_index: int = 1,
    thumb_index: int = 1,
    privacy: str = "private",
    confirm_public: bool = False,
    publish_at: str = "",
    upload_captions: bool = False,
    dry_run: bool = False,
    db_path: Path | None = None,
) -> dict[str, Any]:
    if privacy not in ("private", "unlisted", "public"):
        raise ValueError("privacy must be private, unlisted, or public")
    if privacy == "public" and not confirm_public:
        raise ValueError("Refusing to upload directly as public without --confirm-public (default is private).")
    if publish_at and privacy != "private":
        raise ValueError("Scheduled publish_at requires privacy='private'.")

    db = init_db(db_path)
    ch = load_channel(channel_slug)
    upsert_channel(ch, db_path=db)

    job_dir, cur_stage = resolve_job_dir(ch, channel_slug, episode_slug, db_path=db)
    pkg_dir = job_dir / "package"
    meta_path = pkg_dir / "metadata.json"
    desc_path = pkg_dir / "description.txt"
    if not meta_path.is_file() or not desc_path.is_file():
        raise FileNotFoundError(f"Missing package files in {pkg_dir}. Run `package` first.")

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    titles = meta.get("titles") or []
    if not titles:
        raise ValueError("metadata.json contains no titles.")
    t_idx = max(1, min(len(titles), title_index)) - 1
    title = str(titles[t_idx]).strip()[:100]

    description = desc_path.read_text(encoding="utf-8").strip()
    if len(description.encode("utf-8")) > 5000:
        raise ValueError("description.txt exceeds YouTube's 5000-byte limit.")

    tags = _trim_tags(meta.get("tags") or [])
    mp4 = _find_master_video(job_dir, video_path)
    thumb = pkg_dir / f"thumb_v{thumb_index}.png"
    thumb_ok = thumb.is_file()
    if thumb_ok and thumb.stat().st_size > 2 * 1024 * 1024:
        raise ValueError(f"Thumbnail {thumb.name} exceeds YouTube's 2 MB limit ({thumb.stat().st_size} bytes).")

    srt = _find_captions(job_dir) if upload_captions else None
    made_for_kids = bool(ch.get("made_for_kids", False))
    category_id = str(ch.get("youtube_category_id", "27"))

    body: dict[str, Any] = {
        "snippet": {
            "title": title,
            "description": description,
            "tags": tags,
            "categoryId": category_id,
            "defaultLanguage": str(ch.get("language", "en")),
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": made_for_kids,
        },
    }
    if publish_at:
        body["status"]["publishAt"] = publish_at

    summary = {
        "channel": channel_slug,
        "episode": episode_slug,
        "dry_run": dry_run,
        "video_file": str(mp4),
        "video_mb": round(mp4.stat().st_size / (1024 * 1024), 2),
        "thumbnail": str(thumb) if thumb_ok else "",
        "thumbnail_kb": round(thumb.stat().st_size / 1024, 1) if thumb_ok else 0,
        "captions_srt": str(srt) if srt else "",
        "payload": body,
    }
    if dry_run:
        return summary

    from googleapiclient.http import MediaFileUpload  # type: ignore

    yt, _yta = build_clients(channel_slug)
    media = MediaFileUpload(str(mp4), mimetype="video/mp4", resumable=True, chunksize=4 * 1024 * 1024)
    resp = yt.videos().insert(part="snippet,status", body=body, media_body=media).execute()
    video_id = str(resp["id"])

    thumb_uploaded = False
    if thumb_ok:
        yt.thumbnails().set(
            videoId=video_id,
            media_body=MediaFileUpload(str(thumb), mimetype="image/png"),
        ).execute()
        thumb_uploaded = True

    captions_uploaded = False
    if srt:
        cap_body = {
            "snippet": {
                "videoId": video_id,
                "language": str(ch.get("language", "en")),
                "name": "Captions",
                "isDraft": False,
            }
        }
        yt.captions().insert(
            part="snippet",
            body=cap_body,
            media_body=MediaFileUpload(str(srt), mimetype="application/x-subrip"),
        ).execute()
        captions_uploaded = True

    upsert_episode(
        channel_slug,
        episode_slug,
        title=title,
        stage="uploaded",
        job_dir=str(job_dir),
        youtube_video_id=video_id,
        artifacts={
            "uploaded_video_file": mp4.name,
            "uploaded_privacy": privacy,
            "uploaded_thumb": thumb.name if thumb_uploaded else "",
            "captions_uploaded": captions_uploaded,
        },
        db_path=db,
    )

    summary.update({
        "youtube_video_id": video_id,
        "youtube_url": f"https://youtu.be/{video_id}",
        "thumb_uploaded": thumb_uploaded,
        "captions_uploaded": captions_uploaded,
        "prev_stage": cur_stage,
    })
    return summary

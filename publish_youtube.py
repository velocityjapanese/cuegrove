"""YouTube upload + custom thumbnail for CueGrove."""
import json
import os
import sys
import time
from pathlib import Path

from dotenv import load_dotenv
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

load_dotenv()
PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))


def _read_yt_triplet():
    client_id = (os.getenv("YOUTUBE_CLIENT_ID") or os.getenv("YT_CLIENT_ID", "")).strip()
    client_secret = (os.getenv("YOUTUBE_CLIENT_SECRET") or os.getenv("YT_CLIENT_SECRET", "")).strip()
    refresh_token = (os.getenv("YOUTUBE_REFRESH_TOKEN") or os.getenv("YT_REFRESH_TOKEN", "")).strip()
    token_uri = os.getenv("YOUTUBE_TOKEN_URI", "https://oauth2.googleapis.com/token").strip()
    return client_id, client_secret, refresh_token, token_uri


def _token_file():
    for name in ("token_CueGrove.json", "token_cuegrove.json"):
        p = Path(PROJECT_DIR) / name
        if p.exists():
            return p
    return None


def get_authenticated_service():
    client_id, client_secret, refresh_token, token_uri = _read_yt_triplet()
    if not all([client_id, client_secret, refresh_token]):
        p = _token_file()
        if p:
            try:
                data = json.load(open(p, encoding="utf-8"))
                client_id = data.get("client_id", "")
                client_secret = data.get("client_secret", "")
                refresh_token = data.get("refresh_token", "")
                token_uri = data.get("token_uri", token_uri)
                print(f"[youtube] loaded credentials from {p.name}")
            except Exception as e:
                print(f"[youtube] token file error: {e}")
    if not all([client_id, client_secret, refresh_token]):
        raise ValueError("Missing YouTube credentials: YT_CLIENT_ID / YT_CLIENT_SECRET / YT_REFRESH_TOKEN")

    creds = Credentials(
        None, refresh_token=refresh_token, token_uri=token_uri,
        client_id=client_id, client_secret=client_secret,
        scopes=["https://www.googleapis.com/auth/youtube"],
    )
    try:
        creds.refresh(Request())
    except Exception as e:
        if "invalid_grant" in str(e).lower():
            print("[youtube] AUTH ERROR: refresh token expired or revoked.")
        raise
    return build("youtube", "v3", credentials=creds)


def validate_youtube_credentials(timeout_sec=30):
    client_id, client_secret, refresh_token, token_uri = _read_yt_triplet()
    if not all([client_id, client_secret, refresh_token]):
        p = _token_file()
        if p:
            try:
                data = json.load(open(p, encoding="utf-8"))
                client_id = client_id or data.get("client_id", "")
                client_secret = client_secret or data.get("client_secret", "")
                refresh_token = refresh_token or data.get("refresh_token", "")
                token_uri = token_uri or data.get("token_uri", token_uri)
            except Exception:
                pass
    if not all([client_id, client_secret, refresh_token]):
        return False, "missing YT_CLIENT_ID / YT_CLIENT_SECRET / YT_REFRESH_TOKEN"
    creds = Credentials(
        None, refresh_token=refresh_token, token_uri=token_uri,
        client_id=client_id, client_secret=client_secret,
        scopes=["https://www.googleapis.com/auth/youtube"],
    )
    try:
        import socket
        old = socket.getdefaulttimeout()
        socket.setdefaulttimeout(timeout_sec)
        try:
            creds.refresh(Request())
        finally:
            socket.setdefaulttimeout(old)
    except Exception as e:
        msg = str(e).lower()
        if "invalid_grant" in msg:
            return False, "refresh token EXPIRED or REVOKED (invalid_grant)"
        return False, f"token refresh failed: {e}"[:300]
    return True, "token refresh OK"


def _clean_tags(tags, limit=15, max_total=500):
    banned = ("432hz", "432 hz", "binaural", "subliminal", "8d audio")
    clean, seen, total = [], set(), 0
    for tag in tags or ():
        if not isinstance(tag, str):
            continue
        tag = tag.strip().strip(",").lstrip("#").strip()
        if not tag or len(tag) > 60 or tag.lower() in seen:
            continue
        if any(w in tag.lower() for w in banned):
            continue
        if total + len(tag) > max_total:
            break
        seen.add(tag.lower())
        clean.append(tag)
        total += len(tag)
    return clean[:limit] or ["melodic house", "dj mix", "electronic music"]


def upload_to_youtube(video_path, title, description, tags=None, category_id="10",
                      privacy_status="public"):
    if os.getenv("UPLOAD_YOUTUBE", "true").lower() in ("false", "0", "no"):
        print("[youtube] skipping upload (UPLOAD_YOUTUBE=false)")
        return None
    if tags is None:
        tags = ["melodic house", "dj mix", "deep house", "electronic music",
                "live dj set", "dj console", "study music", "focus music",
                "house music", "instrumental", "original music", "cuegrove"]
    tags = _clean_tags(tags)
    youtube = get_authenticated_service()
    body = {
        "snippet": {
            "title": title[:100],
            "description": description[:5000],
            "tags": tags,
            "categoryId": category_id,
        },
        "status": {
            "privacyStatus": privacy_status,
            "selfDeclaredMadeForKids": False,
        },
    }
    media = MediaFileUpload(str(video_path), chunksize=10 * 1024 * 1024,
                            resumable=True, mimetype="video/mp4")
    print(f"[youtube] uploading: {title}")
    request = youtube.videos().insert(part=",".join(body.keys()), body=body,
                                      media_body=media)
    try:
        max_attempts = int(os.getenv("PIA_YT_MAX_CHUNKS", "2000"))
    except Exception:
        max_attempts = 2000
    try:
        deadline = float(os.getenv("PIA_YT_UPLOAD_TIMEOUT_SEC", "5400"))
    except Exception:
        deadline = 5400.0
    start = time.time()
    response = None
    attempts = 0
    while response is None:
        attempts += 1
        if attempts > max_attempts or (time.time() - start) > deadline:
            raise RuntimeError(f"YouTube upload stalled after {attempts} chunks")
        status, response = request.next_chunk(num_retries=5)
        if status:
            print(f"  --> {int(status.progress() * 100)}%")
    video_id = response.get("id")
    print(f"[youtube] done: https://youtu.be/{video_id}")
    return video_id


def add_short_link(video_id, short_id):
    """Append the Short URL to a long-form video's description once."""
    if not video_id or not short_id:
        return False
    youtube = get_authenticated_service()
    try:
        items = youtube.videos().list(part="snippet", id=video_id).execute().get("items", [])
        if not items:
            return False
        snippet = items[0]["snippet"]
        stem = f"45-second Short: https://youtu.be/{short_id}"
        desc = snippet.get("description", "")
        if stem not in desc:
            desc = (desc.rstrip() + "\n\n" + stem)[:5000]
            snippet["description"] = desc
            youtube.videos().update(
                part="snippet", body={"id": video_id, "snippet": snippet}).execute()
        print("[youtube] Short link added to the full set")
        return True
    except Exception as e:
        print(f"[youtube] Short link update failed: {e}")
        return False


def set_video_thumbnail(video_id, thumbnail_path):
    if not os.path.exists(thumbnail_path):
        print(f"[youtube] thumbnail missing: {thumbnail_path}")
        return False
    youtube = get_authenticated_service()
    try:
        media = MediaFileUpload(str(thumbnail_path), mimetype="image/jpeg")
        youtube.thumbnails().set(videoId=video_id, media_body=media).execute()
        print("[youtube] thumbnail set")
        return True
    except Exception as e:
        print(f"[youtube] thumbnail failed: {e}")
        return False


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--validate":
        ok, reason = validate_youtube_credentials()
        print(f"[youtube] validate: ok={ok} ({reason})")
        sys.exit(0 if ok else 2)
    if len(sys.argv) > 3:
        upload_to_youtube(sys.argv[1], sys.argv[2], sys.argv[3])
    else:
        print("Usage: python publish_youtube.py <video> <title> <description> | --validate")

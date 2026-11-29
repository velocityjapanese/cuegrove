"""Facebook Page upload for CueGrove (chunked resumable Graph API)."""
import os
import sys
import time

import requests
from dotenv import load_dotenv

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

load_dotenv()
GRAPH_API_VERSION = "v21.0"
CHUNK_SIZE = 80 * 1024 * 1024


def get_facebook_credentials():
    page_id = (os.getenv("FB_PAGE_ID") or os.getenv("FACEBOOK_PAGE_ID") or "").strip()
    token = (os.getenv("FB_PAGE_ACCESS_TOKEN") or os.getenv("FACEBOOK_PAGE_ACCESS_TOKEN") or "").strip()
    if not page_id or not token:
        return None, None
    return page_id, token


def upload_video_resumable(video_path, title, description, page_id, access_token):
    size = os.path.getsize(video_path)
    print(f"[facebook] uploading '{title}' ({size / (1024 * 1024):.1f} MB)")
    start_url = f"https://graph.facebook.com/{GRAPH_API_VERSION}/{page_id}/videos"
    start_resp = None
    for attempt in range(1, 4):
        try:
            resp = requests.post(start_url, data={
                "upload_phase": "start", "file_size": size,
                "access_token": access_token,
            }, timeout=60)
            if resp.status_code == 200:
                start_resp = resp.json()
                break
        except Exception as e:
            print(f"[facebook] start attempt {attempt}: {e}")
        time.sleep(3 * attempt)
    if not start_resp or "upload_session_id" not in start_resp:
        raise RuntimeError(f"Facebook start failed: {start_resp}")

    session = start_resp["upload_session_id"]
    video_id = start_resp.get("video_id")
    offset = int(start_resp.get("start_offset", 0))
    with open(video_path, "rb") as f:
        while offset < size:
            print(f"[facebook] {int(offset / size * 100)}%")
            f.seek(offset)
            chunk = f.read(CHUNK_SIZE)
            resp = requests.post(start_url, data={
                "upload_phase": "transfer", "upload_session_id": session,
                "start_offset": offset, "access_token": access_token,
            }, files={"video_file_chunk": ("chunk.bin", chunk, "application/octet-stream")},
                timeout=120)
            if resp.status_code != 200:
                raise RuntimeError(f"Facebook transfer failed: {resp.text}")
            offset = int(resp.json().get("start_offset", offset + len(chunk)))

    resp = requests.post(start_url, data={
        "upload_phase": "finish", "upload_session_id": session,
        "title": title, "description": description, "access_token": access_token,
    }, timeout=90)
    if resp.status_code != 200:
        raise RuntimeError(f"Facebook finish failed: {resp.text}")
    final_id = resp.json().get("id") or video_id
    print(f"[facebook] done: {final_id}")
    return {"id": final_id, "success": True}


def upload_to_facebook(video_path, title, description):
    page_id, token = get_facebook_credentials()
    if not page_id or not token:
        print("[facebook] credentials not configured; skipping")
        return None
    return upload_video_resumable(video_path, title, description, page_id, token)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python publish_facebook.py <video> [title] [description]")
        sys.exit(1)
    upload_to_facebook(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "CueGrove",
                       sys.argv[3] if len(sys.argv) > 3 else "")

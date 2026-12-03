#!/usr/bin/env python3
"""Upload video ke YouTube pakai YouTube Data API v3 (resumable upload).

Cara pakai:
    python3 upload.py video.mp4 --title "Judul" --description "Deskripsi" \
        --tags gaming,shorts --privacy public

Auth pertama kali membuka browser untuk login Google dan menyimpan
token ke token.json. Jalankan berikutnya tidak perlu login lagi selama
token masih valid (refresh otomatis).

Butuh file client_secret.json dari Google Cloud Console (OAuth client
tipe Desktop app). Jangan pernah commit file itu ke git.
"""
import argparse
import json
import os
import random
import sys
import time

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]
API_SERVICE_NAME = "youtube"
API_VERSION = "v3"

CLIENT_SECRET_FILE = os.environ.get("YOUTUBE_CLIENT_SECRET", "client_secret.json")
TOKEN_FILE = os.environ.get("YOUTUBE_TOKEN_FILE", "token.json")

# Retry untuk upload resumable (berdasarkan contoh resmi Google).
MAX_RETRIES = 10
RETRIABLE_EXCEPTIONS = (OSError, IOError)
RETRIABLE_STATUS_CODES = [500, 502, 503, 504]


def get_authenticated_service():
    """Bangun service YouTube yang sudah ter-autentikasi."""
    creds = None
    if os.path.exists(TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not os.path.exists(CLIENT_SECRET_FILE):
                sys.exit(
                    f"client_secret.json tidak ditemukan ({CLIENT_SECRET_FILE}). "
                    "Buat OAuth client di Google Cloud Console dulu, "
                    "lihat README bagian Setup."
                )
            flow = InstalledAppFlow.from_client_secrets_file(
                CLIENT_SECRET_FILE, SCOPES
            )
            creds = flow.run_local_server(port=0)
        with open(TOKEN_FILE, "w") as f:
            f.write(creds.to_json())
    return build(API_SERVICE_NAME, API_VERSION, credentials=creds)


def upload_video(youtube, args):
    """Upload satu video dengan resumable upload + retry."""
    if not os.path.exists(args.file):
        sys.exit(f"File tidak ditemukan: {args.file}")

    body = {
        "snippet": {
            "title": args.title,
            "description": args.description or "",
            "tags": [t.strip() for t in args.tags.split(",")] if args.tags else [],
            "categoryId": args.category,
        },
        "status": {
            "privacyStatus": args.privacy,
            "selfDeclaredMadeForKids": False,
        },
    }
    if args.publish_at:
        body["status"]["publishAt"] = args.publish_at

    media = MediaFileUpload(args.file, chunksize=1024 * 1024 * 8, resumable=True)
    request = youtube.videos().insert(
        part="snippet,status", body=body, media_body=media
    )

    response = None
    error = None
    retry = 0
    while response is None:
        try:
            status, response = request.next_chunk()
            if status:
                print(f"Upload {int(status.progress() * 100)}% ...")
        except HttpError as e:
            if e.resp.status in RETRIABLE_STATUS_CODES:
                error = f"HTTP {e.resp.status}, retry..."
            else:
                raise
        except RETRIABLE_EXCEPTIONS as e:
            error = f"Error jaringan: {e}, retry..."
        if error:
            print(error)
            retry += 1
            if retry > MAX_RETRIES:
                sys.exit("Upload gagal setelah 10x retry.")
            sleep_s = random.random() * 2 ** retry
            print(f"Tunggu {sleep_s:.1f} detik sebelum retry...")
            time.sleep(sleep_s)
            error = None

    return response


def set_thumbnail(youtube, video_id, thumbnail_path):
    """Set thumbnail custom (opsional)."""
    if not thumbnail_path or not os.path.exists(thumbnail_path):
        return
    youtube.thumbnails().set(
        videoId=video_id,
        media_body=MediaFileUpload(thumbnail_path),
    ).execute()
    print(f"Thumbnail dipasang: {thumbnail_path}")


def add_to_playlist(youtube, video_id, playlist_id):
    """Masukkan video ke playlist (opsional)."""
    if not playlist_id:
        return
    youtube.playlistItems().insert(
        part="snippet",
        body={
            "snippet": {
                "playlistId": playlist_id,
                "resourceId": {"kind": "youtube#video", "videoId": video_id},
            }
        },
    ).execute()
    print(f"Masuk playlist: {playlist_id}")


def main():
    parser = argparse.ArgumentParser(
        description="Upload video ke YouTube (YouTube Data API v3)."
    )
    parser.add_argument("file", help="Path file video (.mp4, .mov, ...)")
    parser.add_argument("--title", required=True, help="Judul video (maks 100 karakter)")
    parser.add_argument("--description", default="", help="Deskripsi video")
    parser.add_argument("--tags", default="", help="Tag, pisahkan dengan koma")
    parser.add_argument(
        "--category",
        default="22",
        help="Category ID (22 = People & Blogs, 20 = Gaming, 24 = Entertainment, 28 = Science & Technology)",
    )
    parser.add_argument(
        "--privacy",
        default="private",
        choices=["public", "unlisted", "private"],
        help="Visibilitas video (default: private, aman untuk dicek dulu)",
    )
    parser.add_argument(
        "--publish-at",
        default=None,
        help="Jadwalkan publish, format ISO 8601 UTC, contoh: 2026-12-10T10:00:00Z",
    )
    parser.add_argument("--thumbnail", default=None, help="Path gambar thumbnail custom")
    parser.add_argument("--playlist", default=None, help="ID playlist tujuan")
    parser.add_argument("--json", action="store_true", help="Cetak hasil sebagai JSON")
    args = parser.parse_args()

    youtube = get_authenticated_service()
    response = upload_video(youtube, args)
    video_id = response["id"]
    url = f"https://www.youtube.com/watch?v={video_id}"

    set_thumbnail(youtube, video_id, args.thumbnail)
    add_to_playlist(youtube, video_id, args.playlist)

    if args.json:
        print(json.dumps({"video_id": video_id, "url": url}))
    else:
        print(f"\nBerhasil upload!\nVideo ID : {video_id}\nURL      : {url}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

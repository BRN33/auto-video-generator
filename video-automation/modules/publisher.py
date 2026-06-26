"""
publisher.py
────────────
Görevi: Üretilen videoyu YouTube (Shorts) ve/veya Instagram (Reels) üzerinde paylaşır.

YouTube: OAuth 2.0 + YouTube Data API v3
         İlk çalıştırmada tarayıcı üzerinden yetkilendirme istenir;
         token `assets/youtube_token.json` dosyasına kaydedilir.

Instagram: instagrapi (private API wrapper)
           Credentials .env dosyasından okunur.

Giriş : video_path (Path), başlık, açıklama, hashtag listesi
Çıkış : Dict[str, str] — platform → paylaşım URL'i
"""

from __future__ import annotations
from pathlib import Path
from typing import List, Optional, Dict

from loguru import logger

from config import (
    ASSETS_DIR,
    YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET,
    INSTAGRAM_USERNAME, INSTAGRAM_PASSWORD,
)

_YT_SCOPES   = ["https://www.googleapis.com/auth/youtube.upload"]
_YT_TOKEN    = ASSETS_DIR / "youtube_token.json"
_YT_SECRETS  = ASSETS_DIR / "youtube_client_secrets.json"


# ── YouTube ─────────────────────────────────────────────────────────────────

def upload_to_youtube(
    video_path: Path,
    title: str,
    description: str = "",
    tags: Optional[List[str]] = None,
    category_id: str = "22",        # "22" = People & Blogs
    privacy: str = "public",        # "public" | "unlisted" | "private"
) -> str:
    """
    YouTube'a video yükler ve video URL'ini döndürür.

    OAuth token mevcut değilse tarayıcı açılır.
    """
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from google.auth.transport.requests import Request
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    import json

    creds: Optional[Credentials] = None

    if _YT_TOKEN.exists():
        creds = Credentials.from_authorized_user_file(str(_YT_TOKEN), _YT_SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not _YT_SECRETS.exists():
                raise FileNotFoundError(
                    f"YouTube OAuth sırrı bulunamadı: {_YT_SECRETS}\n"
                    "Google Cloud Console'dan indirip bu konuma kaydedin."
                )
            flow = InstalledAppFlow.from_client_secrets_file(str(_YT_SECRETS), _YT_SCOPES)
            creds = flow.run_local_server(port=0)

        _YT_TOKEN.write_text(creds.to_json())

    youtube = build("youtube", "v3", credentials=creds)

    body = {
        "snippet": {
            "title": title[:100],
            "description": description,
            "tags": tags or [],
            "categoryId": category_id,
        },
        "status": {"privacyStatus": privacy},
    }

    media = MediaFileUpload(str(video_path), chunksize=-1, resumable=True)

    logger.info(f"[YT] Video yükleniyor: {title}")
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            logger.debug(f"[YT] Yükleme: %{int(status.progress() * 100)}")

    video_id  = response["id"]
    video_url = f"https://youtube.com/shorts/{video_id}"
    logger.success(f"[YT] Yüklendi → {video_url}")
    return video_url


# ── Instagram ───────────────────────────────────────────────────────────────

def upload_to_instagram(
    video_path: Path,
    caption: str,
) -> str:
    """
    Instagram Reels olarak video paylaşır ve medya URL'ini döndürür.

    instagrapi private API kullanır; 2FA varsa ek yapılandırma gerekir.
    """
    from instagrapi import Client

    logger.info("[IG] Instagram'a bağlanılıyor...")
    cl = Client()
    cl.login(INSTAGRAM_USERNAME, INSTAGRAM_PASSWORD)

    logger.info(f"[IG] Reel yükleniyor: {video_path.name}")
    media = cl.clip_upload(str(video_path), caption=caption)

    url = f"https://www.instagram.com/reel/{media.code}/"
    logger.success(f"[IG] Yüklendi → {url}")
    return url


# ── Çok Platform ────────────────────────────────────────────────────────────

def publish(
    video_path: Path,
    title: str,
    description: str = "",
    hashtags: Optional[List[str]] = None,
    youtube: bool = True,
    instagram: bool = False,
) -> Dict[str, str]:
    """
    Seçilen platformlara yükleme yapar.

    Returns
    -------
    Dict[str, str]
        {"youtube": "<url>", "instagram": "<url>"}
    """
    results: Dict[str, str] = {}
    caption = f"{description}\n" + " ".join(f"#{t}" for t in (hashtags or []))

    if youtube:
        results["youtube"] = upload_to_youtube(
            video_path=video_path,
            title=title,
            description=caption,
            tags=hashtags,
        )

    if instagram:
        results["instagram"] = upload_to_instagram(
            video_path=video_path,
            caption=caption,
        )

    return results

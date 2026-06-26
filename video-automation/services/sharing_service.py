"""
services/sharing_service.py
────────────────────────────
Görevi: final_video.mp4 dosyasını YouTube Shorts ve/veya Instagram Reels
        olarak otomatik paylaşır.

─── YouTube ────────────────────────────────────────────────────────────────
  google-api-python-client + OAuth 2.0
  İlk çalıştırmada tarayıcı açılır, token assets/youtube_token.json'a kaydedilir.
  Sonraki çalıştırmalarda tarayıcı açılmaz (refresh token otomatik kullanılır).
  Gerekli dosya: assets/youtube_client_secrets.json (Google Cloud Console'dan indir)

─── Instagram Reels ─────────────────────────────────────────────────────────
  Meta Graph API v19.0 — iki aşamalı yükleme:
    1. Container oluştur  → POST /{ig_user_id}/media
    2. Container yayınla  → POST /{ig_user_id}/media_publish

  ÖNEMLİ: Meta Graph API video URL'ini kendin barındırmalısın.
  Video önce _host_video_temporarily() ile geçici olarak internete açılır:
    - Cloudinary (önerilen) : CLOUDINARY_URL .env değişkeni mevcutsa
    - 0x0.st             : CLOUDINARY_URL yoksa ücretsiz geçici host kullanılır

  .env değişkenleri:
    IG_USER_ID, IG_ACCESS_TOKEN
    CLOUDINARY_URL (opsiyonel, önerilir)

─── Kullanım ────────────────────────────────────────────────────────────────
  from services.sharing_service import share_video
  result = share_video(
      video_path=Path("output/final_video.mp4"),
      title="Başlık",
      description="Açıklama",
      hashtags=["shorts", "keşfet"],
      youtube=True,
      instagram=True,
  )
  # result → {"youtube": "https://youtu.be/...", "instagram": "https://..."}
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Optional

import requests
from pathlib import Path as _Path
from dotenv import load_dotenv
from loguru import logger

load_dotenv(_Path(__file__).parent.parent / ".env", override=True)

ASSETS_DIR   = Path("assets")
YT_TOKEN     = ASSETS_DIR / "youtube_token.json"
YT_SECRETS   = ASSETS_DIR / "youtube_client_secrets.json"
YT_SCOPES    = ["https://www.googleapis.com/auth/youtube.upload"]

IG_API_BASE  = "https://graph.facebook.com/v19.0"
POLL_INTERVAL = 8    # saniye — Instagram işleme durumu kontrol aralığı
POLL_TIMEOUT  = 300  # saniye — maksimum bekleme süresi


# ══════════════════════════════════════════════════════════════════════════════
# YouTube Shorts
# ══════════════════════════════════════════════════════════════════════════════

def upload_to_youtube(
    video_path: Path,
    title: str,
    description: str = "",
    tags: Optional[list[str]] = None,
    category_id: str = "22",     # 22 = People & Blogs
    privacy: str = "public",     # "public" | "unlisted" | "private"
) -> str:
    """
    Videoyu YouTube'a Shorts olarak yükler.

    Shorts için kurallar (otomatik uygulanır):
      - Başlık sonuna #Shorts eklenir
      - Açıklama içinde #Shorts geçmesi gerekmez, etiket olarak eklenir

    Parameters
    ----------
    video_path : Path
        Yüklenecek .mp4 dosyasının yerel yolu.
    title : str
        Video başlığı (max 100 karakter).
    description : str
        Video açıklaması.
    tags : list[str] | None
        Etiket listesi. None ise boş liste kullanılır.
    category_id : str
        YouTube kategori ID (varsayılan: 22 = People & Blogs).
    privacy : str
        "public" | "unlisted" | "private"

    Returns
    -------
    str
        Yüklenen video URL'i (https://youtube.com/shorts/{video_id})

    Raises
    ------
    FileNotFoundError
        youtube_client_secrets.json bulunamazsa.
    RuntimeError
        OAuth veya yükleme hatası.
    """
    if not video_path.exists():
        raise FileNotFoundError(f"Video dosyası bulunamadı: {video_path}")
    if not YT_SECRETS.exists():
        raise FileNotFoundError(
            f"YouTube OAuth sırrı bulunamadı: {YT_SECRETS}\n"
            "Google Cloud Console → APIs & Services → Credentials → "
            "Download JSON → assets/youtube_client_secrets.json olarak kaydet."
        )

    try:
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from google.auth.transport.requests import Request
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaFileUpload
        from googleapiclient.errors import HttpError
    except ImportError as e:
        raise RuntimeError(
            "Google API kütüphaneleri eksik.\n"
            "pip install google-api-python-client google-auth-oauthlib google-auth-httplib2"
        ) from e

    creds: Optional[Credentials] = None

    # Kayıtlı token varsa yükle
    if YT_TOKEN.exists():
        try:
            creds = Credentials.from_authorized_user_file(str(YT_TOKEN), YT_SCOPES)
        except Exception:
            creds = None

    # Token yoksa veya geçersizse yenile / yeniden al
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            logger.info("[YouTube] Token yenileniyor...")
            try:
                creds.refresh(Request())
            except Exception:
                creds = None

        if not creds:
            logger.info("[YouTube] OAuth akışı başlatılıyor (tarayıcı açılacak)...")
            flow = InstalledAppFlow.from_client_secrets_file(str(YT_SECRETS), YT_SCOPES)
            creds = flow.run_local_server(port=0, open_browser=True)

        YT_TOKEN.write_text(creds.to_json(), encoding="utf-8")
        logger.info(f"[YouTube] Token kaydedildi → {YT_TOKEN}")

    youtube = build("youtube", "v3", credentials=creds, cache_discovery=False)

    # Shorts etiketleri
    shorts_tags = list(set((tags or []) + ["Shorts", "shorts"]))

    # Başlık: #Shorts ekle (YouTube algoritması için gerekli)
    shorts_title = title[:97] + " #Shorts" if "#shorts" not in title.lower() else title[:100]

    body = {
        "snippet": {
            "title":       shorts_title,
            "description": description,
            "tags":        shorts_tags,
            "categoryId":  category_id,
        },
        "status": {
            "privacyStatus":          privacy,
            "selfDeclaredMadeForKids": False,
        },
    }

    media = MediaFileUpload(
        str(video_path),
        mimetype="video/mp4",
        chunksize=10 * 1024 * 1024,   # 10 MB chunk
        resumable=True,
    )

    logger.info(f"[YouTube] Yükleniyor: '{shorts_title}' ({video_path.stat().st_size / 1_048_576:.1f} MB)...")

    try:
        insert_request = youtube.videos().insert(
            part="snippet,status",
            body=body,
            media_body=media,
        )

        response = None
        while response is None:
            status, response = insert_request.next_chunk()
            if status:
                pct = int(status.progress() * 100)
                logger.info(f"[YouTube] Yükleme: %{pct}")

    except HttpError as e:
        raise RuntimeError(
            f"YouTube API HTTP hatası {e.status_code}: {e.reason}\n"
            f"Detay: {e.content[:300]}"
        ) from e

    video_id  = response["id"]
    video_url = f"https://youtube.com/shorts/{video_id}"

    logger.success(f"[YouTube] ✓ Başarıyla yüklendi: {video_url}")
    return video_url


# ══════════════════════════════════════════════════════════════════════════════
# Instagram Reels — Meta Graph API
# ══════════════════════════════════════════════════════════════════════════════

def upload_to_instagram(
    video_path: Path,
    caption: str,
    share_to_feed: bool = True,
) -> str:
    """
    Videoyu Instagram Reels olarak Meta Graph API üzerinden paylaşır.

    Gerekli .env değişkenleri:
        IG_USER_ID      — Instagram İşletme/Creator hesabı kullanıcı ID'si
        IG_ACCESS_TOKEN — Uzun ömürlü Page Access Token (60 gün geçerli)
        CLOUDINARY_URL  — (opsiyonel) Video hosting için Cloudinary URL

    Parameters
    ----------
    video_path : Path
        Paylaşılacak .mp4 dosyasının yerel yolu.
    caption : str
        Post açıklaması (hashtag dahil).
    share_to_feed : bool
        True ise Reel aynı zamanda profil akışında da görünür.

    Returns
    -------
    str
        Paylaşılan Reel URL'i (https://www.instagram.com/reel/{code}/)

    Raises
    ------
    RuntimeError
        .env değişkenleri eksik veya API hatası.
    """
    if not video_path.exists():
        raise FileNotFoundError(f"Video dosyası bulunamadı: {video_path}")

    ig_user_id   = os.getenv("IG_USER_ID",      "")
    access_token = os.getenv("IG_ACCESS_TOKEN",  "")

    if not ig_user_id:
        raise RuntimeError(
            "IG_USER_ID ortam değişkeni eksik.\n"
            "Meta Business Suite → Ayarlar → İş Hesabı Bilgileri → Kullanıcı ID"
        )
    if not access_token:
        raise RuntimeError(
            "IG_ACCESS_TOKEN ortam değişkeni eksik.\n"
            "Meta Graph API Explorer üzerinden uzun ömürlü token al:\n"
            "https://developers.facebook.com/tools/explorer"
        )

    # ── Adım 0: Videoyu geçici olarak internete sun ───────────────────────
    logger.info("[Instagram] Video geçici URL'e yükleniyor...")
    public_video_url = _host_video_temporarily(video_path)
    logger.info(f"[Instagram] Geçici URL: {public_video_url}")

    # ── Adım 1: Media container oluştur ───────────────────────────────────
    container_id = _create_ig_container(
        ig_user_id, access_token, public_video_url, caption, share_to_feed
    )

    # ── Adım 2: İşleme tamamlanana kadar bekle ────────────────────────────
    _wait_for_ig_processing(ig_user_id, access_token, container_id)

    # ── Adım 3: Yayınla ───────────────────────────────────────────────────
    media_id = _publish_ig_container(ig_user_id, access_token, container_id)

    # ── Adım 4: Reel URL'ini al ───────────────────────────────────────────
    reel_url = _get_ig_permalink(access_token, media_id)

    logger.success(f"[Instagram] ✓ Başarıyla yüklendi: {reel_url}")
    return reel_url


def _create_ig_container(
    ig_user_id: str,
    access_token: str,
    video_url: str,
    caption: str,
    share_to_feed: bool,
) -> str:
    """Adım 1: Instagram Reels media container oluşturur."""
    url = f"{IG_API_BASE}/{ig_user_id}/media"
    payload = {
        "media_type":    "REELS",
        "video_url":     video_url,
        "caption":       caption,
        "share_to_feed": str(share_to_feed).lower(),
        "access_token":  access_token,
    }

    logger.info("[Instagram] Media container oluşturuluyor...")
    resp = _ig_post(url, payload, label="create-container")

    container_id = resp.get("id", "")
    if not container_id:
        raise RuntimeError(f"Instagram container ID alınamadı. Yanıt: {resp}")

    logger.debug(f"[Instagram] Container ID: {container_id}")
    return container_id


def _wait_for_ig_processing(
    ig_user_id: str,
    access_token: str,
    container_id: str,
) -> None:
    """Adım 2: Instagram'ın videoyu işlemesini bekler. Timeout: POLL_TIMEOUT saniye."""
    url = f"{IG_API_BASE}/{container_id}"
    params = {
        "fields":        "status_code,status",
        "access_token":  access_token,
    }

    logger.info(f"[Instagram] Video işleniyor (max {POLL_TIMEOUT}s bekleniyor)...")
    elapsed = 0

    while elapsed < POLL_TIMEOUT:
        try:
            resp = requests.get(url, params=params, timeout=30)
            resp.raise_for_status()
            data = resp.json()
        except requests.RequestException as e:
            raise RuntimeError(f"Instagram durum kontrolü hatası: {e}") from e

        status_code = data.get("status_code", "")
        status_msg  = data.get("status", "")

        if status_code == "FINISHED":
            logger.info(f"[Instagram] Video işleme tamamlandı ✓ ({elapsed}s)")
            return

        if status_code == "ERROR":
            raise RuntimeError(
                f"Instagram video işleme hatası: {status_msg}\n"
                "Olası nedenler: video formatı desteklenmiyor, URL erişilemiyor, "
                "süre veya boyut sınırı aşıldı."
            )

        logger.debug(f"[Instagram] Durum: {status_code} ({elapsed}s)...")
        time.sleep(POLL_INTERVAL)
        elapsed += POLL_INTERVAL

    raise RuntimeError(
        f"Instagram video işleme {POLL_TIMEOUT}s içinde tamamlanamadı. "
        "Video boyutunu küçültmeyi veya daha sonra tekrar denemeyi deneyin."
    )


def _publish_ig_container(
    ig_user_id: str,
    access_token: str,
    container_id: str,
) -> str:
    """Adım 3: Container'ı yayınlar ve media ID'sini döndürür."""
    url = f"{IG_API_BASE}/{ig_user_id}/media_publish"
    payload = {
        "creation_id": container_id,
        "access_token": access_token,
    }

    logger.info("[Instagram] Yayınlanıyor...")
    resp = _ig_post(url, payload, label="publish")

    media_id = resp.get("id", "")
    if not media_id:
        raise RuntimeError(f"Instagram media ID alınamadı. Yanıt: {resp}")

    logger.debug(f"[Instagram] Media ID: {media_id}")
    return media_id


def _get_ig_permalink(access_token: str, media_id: str) -> str:
    """Media ID'den Reel permalink URL'ini alır."""
    url = f"{IG_API_BASE}/{media_id}"
    params = {
        "fields":       "permalink",
        "access_token": access_token,
    }

    try:
        resp = requests.get(url, params=params, timeout=30)
        resp.raise_for_status()
        data = resp.json()
        return data.get("permalink", f"https://www.instagram.com/reel/{media_id}/")
    except requests.RequestException:
        # URL alınamazsa genel format kullan
        return f"https://www.instagram.com/reel/{media_id}/"


def _ig_post(url: str, payload: dict, label: str) -> dict:
    """Instagram Graph API'ye POST isteği gönderir, hataları işler."""
    try:
        resp = requests.post(url, data=payload, timeout=60)
        data = resp.json()
    except requests.RequestException as e:
        raise RuntimeError(f"Instagram API bağlantı hatası [{label}]: {e}") from e

    if not resp.ok or "error" in data:
        error = data.get("error", {})
        code    = error.get("code", resp.status_code)
        message = error.get("message", str(data))
        raise RuntimeError(
            f"Instagram Graph API hatası [{label}] (kod {code}): {message}\n"
            f"Kontrol et: IG_ACCESS_TOKEN geçerli mi? Token süresi dolmuş olabilir.\n"
            "Token yenile: https://developers.facebook.com/tools/debug/accesstoken"
        )

    return data


# ══════════════════════════════════════════════════════════════════════════════
# Video Geçici Hosting
# ══════════════════════════════════════════════════════════════════════════════

def _host_video_temporarily(video_path: Path) -> str:
    """
    Videoyu herkese açık bir URL'de geçici olarak barındırır.

    Öncelik sırası:
      1. Cloudinary (CLOUDINARY_URL .env'de mevcutsa) — kalıcı, önerilir
      2. 0x0.st — ücretsiz geçici host (30 gün, max 512 MB)

    Returns
    -------
    str
        Herkese açık video URL'i.
    """
    cloudinary_url = os.getenv("CLOUDINARY_URL", "")

    if cloudinary_url:
        return _upload_to_cloudinary(video_path, cloudinary_url)
    else:
        logger.warning(
            "[Host] CLOUDINARY_URL bulunamadı. "
            "Ücretsiz geçici host (0x0.st) kullanılıyor. "
            "Kalıcı çözüm için .env'e CLOUDINARY_URL ekle."
        )
        return _upload_to_0x0(video_path)


def _upload_to_cloudinary(video_path: Path, cloudinary_url: str) -> str:
    """Cloudinary üzerine video yükler ve güvenli URL döndürür."""
    try:
        import cloudinary
        import cloudinary.uploader
    except ImportError as e:
        raise RuntimeError("cloudinary paketi yüklü değil: pip install cloudinary") from e

    cloudinary.config(cloudinary_url=cloudinary_url)

    logger.info(f"[Cloudinary] Yükleniyor: {video_path.name}...")
    result = cloudinary.uploader.upload_large(
        str(video_path),
        resource_type="video",
        folder="shorts_automation",
        chunk_size=6 * 1024 * 1024,   # 6 MB chunk
    )

    secure_url: str = result.get("secure_url", "")
    if not secure_url:
        raise RuntimeError(f"Cloudinary URL alınamadı. Yanıt: {result}")

    logger.success(f"[Cloudinary] Yüklendi → {secure_url}")
    return secure_url


def _upload_to_0x0(video_path: Path) -> str:
    """0x0.st geçici dosya hosting servisine yükler (max 512 MB, 30 gün)."""
    file_size_mb = video_path.stat().st_size / 1_048_576
    if file_size_mb > 512:
        raise RuntimeError(
            f"Video boyutu ({file_size_mb:.1f} MB) 0x0.st limitini aşıyor (512 MB). "
            "Cloudinary veya başka bir hosting servisi kullan."
        )

    logger.info(f"[0x0.st] Yükleniyor ({file_size_mb:.1f} MB)...")
    try:
        with open(video_path, "rb") as f:
            resp = requests.post(
                "https://0x0.st",
                files={"file": (video_path.name, f, "video/mp4")},
                timeout=180,
            )
        resp.raise_for_status()
        url = resp.text.strip()
        if not url.startswith("http"):
            raise RuntimeError(f"0x0.st geçersiz yanıt döndürdü: {url}")
        logger.success(f"[0x0.st] Yüklendi → {url}")
        return url
    except requests.RequestException as e:
        raise RuntimeError(f"0x0.st yükleme hatası: {e}") from e


# ══════════════════════════════════════════════════════════════════════════════
# Birleşik Paylaşım Fonksiyonu
# ══════════════════════════════════════════════════════════════════════════════

def share_video(
    video_path: Path,
    title: str,
    description: str = "",
    hashtags: Optional[list[str]] = None,
    youtube: bool = True,
    instagram: bool = False,
    youtube_privacy: str = "public",
) -> dict[str, str]:
    """
    Videoyu seçilen platformlara paylaşır.

    Parameters
    ----------
    video_path : Path
        Paylaşılacak .mp4 dosyasının yerel yolu.
    title : str
        Video başlığı.
    description : str
        Video açıklaması.
    hashtags : list[str] | None
        Hashtag listesi (#'siz, örn. ["shorts", "keşfet"]).
    youtube : bool
        True ise YouTube Shorts'a yükle.
    instagram : bool
        True ise Instagram Reels'a yükle.
    youtube_privacy : str
        "public" | "unlisted" | "private"

    Returns
    -------
    dict[str, str]
        Başarılı paylaşımların URL'leri:
        {"youtube": "https://...", "instagram": "https://..."}
    """
    if not youtube and not instagram:
        logger.warning("[Share] Hiçbir platform seçilmedi. youtube=True veya instagram=True yap.")
        return {}

    tag_str = " ".join(f"#{t.lstrip('#')}" for t in (hashtags or []))
    caption = f"{description}\n\n{tag_str}".strip() if tag_str else description

    results: dict[str, str] = {}
    errors:  dict[str, str] = {}

    # ── YouTube ──────────────────────────────────────────────────────────
    if youtube:
        try:
            url = upload_to_youtube(
                video_path=video_path,
                title=title,
                description=caption,
                tags=hashtags,
                privacy=youtube_privacy,
            )
            results["youtube"] = url
            logger.info(f"[Share] YouTube  ✓ {url}")
        except Exception as e:
            errors["youtube"] = str(e)
            logger.error(f"[Share] YouTube  ✗ {e}")

    # ── Instagram ─────────────────────────────────────────────────────────
    if instagram:
        try:
            url = upload_to_instagram(
                video_path=video_path,
                caption=f"{title}\n\n{caption}",
            )
            results["instagram"] = url
            logger.info(f"[Share] Instagram ✓ {url}")
        except Exception as e:
            errors["instagram"] = str(e)
            logger.error(f"[Share] Instagram ✗ {e}")

    # ── Özet rapor ────────────────────────────────────────────────────────
    _print_share_summary(results, errors)

    if errors and not results:
        # Her iki platform da başarısız
        raise RuntimeError(
            "Tüm platformlara yükleme başarısız oldu:\n"
            + "\n".join(f"  {p}: {msg}" for p, msg in errors.items())
        )

    return results


def _print_share_summary(results: dict[str, str], errors: dict[str, str]) -> None:
    """Paylaşım sonuçlarını log dosyasına ve konsola yazar."""
    logger.info("─" * 55)
    logger.info("📤 Paylaşım Sonuçları")
    logger.info("─" * 55)

    for platform, url in results.items():
        logger.success(f"  ✅ Başarıyla yüklendi [{platform.upper()}]: {url}")

    for platform, msg in errors.items():
        logger.error(f"  ❌ Yükleme başarısız [{platform.upper()}]: {msg}")

    if results:
        logger.info(f"  Toplam: {len(results)} başarılı, {len(errors)} başarısız")
    logger.info("─" * 55)


# ══════════════════════════════════════════════════════════════════════════════
# CLI
# ══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Video paylaşım servisi — YouTube Shorts & Instagram Reels"
    )
    parser.add_argument("--video",     "-v", required=True,
                        help="Yüklenecek video dosyasının yolu")
    parser.add_argument("--title",     "-t", default="Kısa Video",
                        help="Video başlığı")
    parser.add_argument("--desc",      "-d", default="",
                        help="Video açıklaması")
    parser.add_argument("--tags",      "-g", nargs="*", default=["shorts", "keşfet"],
                        help="Hashtag listesi (#'siz)")
    parser.add_argument("--youtube",   "-y", action="store_true",
                        help="YouTube Shorts'a yükle")
    parser.add_argument("--instagram", "-i", action="store_true",
                        help="Instagram Reels'a yükle")
    parser.add_argument("--privacy",   choices=["public", "unlisted", "private"],
                        default="public", help="YouTube gizlilik ayarı")

    args = parser.parse_args()
    video_p = Path(args.video)

    if not args.youtube and not args.instagram:
        parser.error("En az bir platform belirtmelisin: --youtube ve/veya --instagram")

    result = share_video(
        video_path=video_p,
        title=args.title,
        description=args.desc,
        hashtags=args.tags,
        youtube=args.youtube,
        instagram=args.instagram,
        youtube_privacy=args.privacy,
    )

    print("\n🎉 Paylaşım tamamlandı!")
    for platform, url in result.items():
        print(f"  {platform.upper()}: {url}")

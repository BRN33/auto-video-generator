"""
config.py
─────────
Tüm proje genelinde kullanılan ayarlar ve sabitler.
API anahtarları .env dosyasından okunur; asla koda gömülmez.
"""

import os
from pathlib import Path
from dotenv import load_dotenv
from pydantic import BaseModel, Field

# ── Klasör Yolları ─────────────────────────────────────────────────────────
BASE_DIR   = Path(__file__).parent.resolve()

load_dotenv(BASE_DIR / ".env", override=True)
ASSETS_DIR = BASE_DIR / "assets"
FONTS_DIR  = ASSETS_DIR / "fonts"
MUSIC_DIR  = ASSETS_DIR / "music"
TEMP_DIR   = ASSETS_DIR / "temp"
OUTPUT_DIR = BASE_DIR / "output" / "videos"

for _d in (TEMP_DIR, OUTPUT_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# ── API Anahtarları ────────────────────────────────────────────────────────
OPENAI_API_KEY       = os.getenv("OPENAI_API_KEY", "")
STABILITY_API_KEY    = os.getenv("STABILITY_API_KEY", "")
HUGGINGFACE_TOKEN    = os.getenv("HUGGINGFACE_TOKEN", "")
YOUTUBE_CLIENT_ID    = os.getenv("YOUTUBE_CLIENT_ID", "")
YOUTUBE_CLIENT_SECRET= os.getenv("YOUTUBE_CLIENT_SECRET", "")
INSTAGRAM_USERNAME   = os.getenv("INSTAGRAM_USERNAME", "")
INSTAGRAM_PASSWORD   = os.getenv("INSTAGRAM_PASSWORD", "")


# ── Video Ayarları ─────────────────────────────────────────────────────────
class VideoConfig(BaseModel):
    width: int  = Field(default=1080, description="Video genişliği (piksel)")
    height: int = Field(default=1920, description="Video yüksekliği (piksel)")
    fps: int    = Field(default=30,   description="Kare/saniye")
    codec: str  = Field(default="libx264")
    audio_codec: str = Field(default="aac")
    bitrate: str     = Field(default="4000k")


# ── TTS (Ses Üretimi) Ayarları ─────────────────────────────────────────────
class TTSConfig(BaseModel):
    model: str  = Field(default="tts-1-hd")
    voice: str  = Field(default="onyx")     # alloy | echo | fable | onyx | nova | shimmer
    speed: float= Field(default=1.0, ge=0.25, le=4.0)
    output_format: str = Field(default="mp3")


# ── Görsel Üretim Ayarları ─────────────────────────────────────────────────
class ImageConfig(BaseModel):
    provider: str  = Field(default="stability",  description="'stability' veya 'huggingface'")
    model: str     = Field(default="stable-diffusion-xl-1024-v1-0")
    width: int     = Field(default=1024)
    height: int    = Field(default=1792)   # 9:16 oranına yakın dikey
    steps: int     = Field(default=30)
    cfg_scale: float = Field(default=7.0)
    style_preset: str = Field(default="cinematic")


# ── Altyazı Ayarları ───────────────────────────────────────────────────────
class SubtitleConfig(BaseModel):
    whisper_model: str = Field(default="base", description="tiny|base|small|medium|large")
    font_name: str     = Field(default="Montserrat-Bold.ttf")
    font_size: int     = Field(default=60)
    font_color: str    = Field(default="white")
    stroke_color: str  = Field(default="black")
    stroke_width: int  = Field(default=3)
    position_y_ratio: float = Field(default=0.80, description="Ekranda dikey konum (0-1)")
    max_chars_per_line: int = Field(default=30)


# ── Global Config Nesneleri ────────────────────────────────────────────────
video_cfg    = VideoConfig()
tts_cfg      = TTSConfig()
image_cfg    = ImageConfig()
subtitle_cfg = SubtitleConfig()

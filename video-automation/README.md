# 🎬 Metinden Otomatik Kısa Video Üreticisi

Bir metin veya hikaye gir → GPT-4o sahnelere böler → AI ses ve görsel üretir
→ FFmpeg 1080×1920 video derler → Whisper altyazı ekler → YouTube/Instagram'a yükler.

---

## Hızlı Başlangıç

### 1. Klonla ve bağımlılıkları kur

```bash
cd video-automation
pip install -r requirements.txt
```

> **FFmpeg gerekli:**
> ```bash
> # Ubuntu/Debian
> sudo apt install ffmpeg
> # macOS
> brew install ffmpeg
> ```

### 2. `.env` dosyasını oluştur

```bash
cp .env.example .env
```

`.env` dosyasını aç ve en az şunları doldur:

```env
OPENAI_API_KEY=sk-...          # GPT-4o + TTS + Whisper
STABILITY_API_KEY=sk-...       # Görsel üretim (DALL-E 3 için gerekmez)
```

Tam açıklama için → [`.env.example`](.env.example)

### 3. Çalıştır

```bash
# ── İnteraktif CLI (soru sorar) ──────────────────────────
python main.py

# ── Doğrudan argümanlarla ────────────────────────────────
python main.py --text "Bir varmış bir yokmuş..." --title "Orman Masalı"

# ── .txt dosyasından ─────────────────────────────────────
python main.py --text hikaye.txt --title "Masalım"

# ── Streamlit web arayüzü ─────────────────────────────────
streamlit run main.py
```

---

## Pipeline Adımları

```
1/6  Metin → GPT-4o Structured Outputs → sahneler + visual prompt'lar
2/6  OpenAI TTS / ElevenLabs → her sahne için .mp3
3/6  Stability AI / DALL-E 3 → her sahne için 1024×1792 görsel
4/6  FFmpeg → görsel + ses → sahne klibi → sahneleri birleştir
5/6  Whisper API → kelime bazlı zaman damgaları → ASS altyazı yak
6/6  YouTube Shorts + Instagram Reels'a yükle  [opsiyonel]
```

Çıktı: `output/final_video.mp4` (1080×1920, altyazılı)

---

## CLI Seçenekleri

```
python main.py [SEÇENEKLER]

  -t, --text        Metin veya .txt dosya yolu
  -T, --title       Video başlığı (varsayılan: "Kısa Video")
  -s, --scenes      Maks. sahne sayısı, 3-10 (varsayılan: 6)
  -o, --output      Çıktı dosya adı  (varsayılan: final_video.mp4)
      --no-subs     Altyazı adımını atla (hızlı test)
      --youtube     YouTube Shorts'a yükle
      --instagram   Instagram Reels'a yükle
      --no-share    Yükleme adımını tamamen atla
```

---

## Proje Yapısı

```
video-automation/
│
├── main.py                          # Giriş noktası (CLI + Streamlit)
├── config.py                        # Tüm ayarlar ve Pydantic config modelleri
├── requirements.txt                 # Python bağımlılıkları
├── .env.example                     # API key şablonu
│
├── services/                        # Çekirdek servisler
│   ├── script_processor.py          # GPT-4o → sahneler (Structured Outputs)
│   ├── audio_generator.py           # OpenAI TTS / ElevenLabs → .mp3
│   ├── image_generator.py           # Stability AI / DALL-E 3 → .png
│   ├── video_editor.py              # FFmpeg + Whisper → final video
│   ├── sharing_service.py           # YouTube Data API v3 + Meta Graph API
│   └── pipeline.py                  # Servis orkestratörü (adım 1-3)
│
├── modules/                         # Alt seviye yardımcılar
│   ├── subtitle_generator.py        # Whisper transkripsiyon
│   ├── video_composer.py            # MoviePy yedek compositor
│   └── publisher.py                 # Yayın yardımcıları
│
├── utils/
│   ├── logger.py                    # Loguru yapılandırması
│   └── file_utils.py                # Dosya/temp yönetimi
│
├── assets/
│   ├── fonts/                       # Altyazı fontları (.ttf)
│   ├── music/                       # Arka plan müziği (ileride)
│   ├── audio/                       # Üretilen .mp3 dosyaları (geçici)
│   ├── images/                      # Üretilen .png dosyaları (geçici)
│   └── temp/                        # FFmpeg geçici klipleri
│
└── output/
    └── videos/                      # Final .mp4 dosyaları
```

---

## Provider Seçimi

Her servis için `.env` ile provider seçilir:

| Servis   | Değişken        | Seçenekler                            |
|----------|-----------------|---------------------------------------|
| TTS      | `TTS_PROVIDER`  | `openai` (varsayılan) · `elevenlabs`  |
| Görsel   | `IMAGE_PROVIDER`| `stability` (varsayılan) · `openai` · `huggingface` |
| Video hosting (Instagram için) | `CLOUDINARY_URL` | Cloudinary URL · yoksa 0x0.st |

---

## YouTube Kurulumu

1. [Google Cloud Console](https://console.cloud.google.com) → Proje oluştur
2. **APIs & Services** → **YouTube Data API v3** → Etkinleştir
3. **Credentials** → **OAuth 2.0 Client ID** → **Desktop App** → JSON indir
4. İndirilen dosyayı şuraya kaydet:
   ```
   assets/youtube_client_secrets.json
   ```
5. İlk çalıştırmada tarayıcı açılır, izin ver → token otomatik kaydedilir.
   Sonraki çalışmalarda tarayıcı **açılmaz**.

---

## Instagram Kurulumu

Instagram Graph API, videoyu herkese açık URL üzerinden alır (yerel dosya kabul etmez).

1. [Meta for Developers](https://developers.facebook.com) → Uygulama oluştur
2. **Instagram Graph API** ekle → gerekli izinleri ver:
   `instagram_basic` · `instagram_content_publish` · `pages_read_engagement`
3. [Graph API Explorer](https://developers.facebook.com/tools/explorer) ile token al
4. `.env` dosyasına ekle:
   ```env
   IG_USER_ID=123456789
   IG_ACCESS_TOKEN=EAAxxxxxxxxxx
   ```
5. Token **60 günde bir** yenilenmeli. Yenileme komutu `.env.example` içinde açıklanmıştır.

**Video hosting (opsiyonel ama önerilir):**
```env
CLOUDINARY_URL=cloudinary://API_KEY:API_SECRET@CLOUD_NAME
```
`CLOUDINARY_URL` yoksa ücretsiz [0x0.st](https://0x0.st) kullanılır (30 gün, maks. 512 MB).

---

## Örnekler

```bash
# Kısa test (altyazısız, paylaşımsız)
python main.py \
  --text "Yapay zeka artık müzik bestiyor, resim çiziyor, video üretiyor." \
  --title "AI Devrimi" \
  --scenes 3 \
  --no-subs \
  --no-share

# Tam pipeline + YouTube
python main.py \
  --text hikaye.txt \
  --title "Orman Masalı" \
  --scenes 8 \
  --youtube

# Sadece paylaşım (video zaten hazırsa)
python -m services.sharing_service \
  --video output/final_video.mp4 \
  --title "Başlık" \
  --youtube --instagram

# Streamlit arayüzü
streamlit run main.py
# Tarayıcı: http://localhost:8501
```

---

## Gereksinimler

| Araç | Sürüm | Kaynak |
|------|-------|--------|
| Python | 3.10+ | python.org |
| FFmpeg | 6.x+ | ffmpeg.org |
| pip paketleri | — | `requirements.txt` |

---

## Sorun Giderme

| Hata | Çözüm |
|------|-------|
| `FFmpeg bulunamadı` | `sudo apt install ffmpeg` veya `brew install ffmpeg` |
| `OPENAI_API_KEY eksik` | `.env` dosyasına `OPENAI_API_KEY=sk-...` ekle |
| `youtube_client_secrets.json bulunamadı` | Google Cloud'dan OAuth JSON'u indir, `assets/` altına koy |
| `IG_ACCESS_TOKEN süresi dolmuş` | Graph API Explorer'dan token'ı yenile (60 gün geçerli) |
| Instagram `status_code: ERROR` | Video formatını kontrol et: H.264, max 60s, maks. 1 GB |
| `STABILITY_API_KEY eksik` | `.env`'e `IMAGE_PROVIDER=openai` yazarak DALL-E 3'e geç |

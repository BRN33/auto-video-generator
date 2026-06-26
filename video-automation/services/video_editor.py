"""
services/video_editor.py
─────────────────────────
Görevi: Her sahne için (görsel + ses) video klibi üretir, sahneleri birleştirir
        ve Whisper API kelime bazlı zaman damgalarını kullanarak dinamik altyazı basar.

Pipeline:
  PipelineResult (SceneAssets listesi)
    → Whisper API: her ses dosyasından word-level transcript
    → FFmpeg: görsel + ses → sahne klibi (libx264, aac)
    → FFmpeg: sahneleri concat
    → ASS dosyası üret → FFmpeg subtitles filtresiyle video'ya yak
    → output/final_video.mp4

Performans notları:
  - Tüm FFmpeg işlemleri doğrudan subprocess üzerinden yürütülür.
  - Sahne klipleri TEMP_DIR'e yazılır; concat tek bir read/write passı ile yapılır.
  - Whisper transkripsiyonları paralel Thread ile aynı anda çalışır.

Kullanım:
    from services.video_editor import render_video
    output_path = render_video(pipeline_result)
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from textwrap import wrap
from typing import Optional

from pathlib import Path as _Path
from dotenv import load_dotenv
from loguru import logger

from services.pipeline import PipelineResult, SceneAssets

load_dotenv(_Path(__file__).parent.parent / ".env", override=True)

# ── Sabitler ───────────────────────────────────────────────────────────────
VIDEO_W   = 1080
VIDEO_H   = 1920
FPS       = 30
VIDEO_CRF = "18"        # 0-51; düşük = yüksek kalite (18 neredeyse kayıpsız)
VIDEO_PRESET = "fast"   # ultrafast|fast|medium|slow

TEMP_DIR  = Path("assets/temp")
OUTPUT_DIR = Path("output")
TEMP_DIR.mkdir(parents=True, exist_ok=True)
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# ── Altyazı Görsel Ayarları (ASS formatı) ─────────────────────────────────
SUB_FONT_NAME   = "Arial"
SUB_FONT_SIZE   = 72          # piksel (dikey 1080p için büyük)
SUB_PRIMARY_CLR = "&H00FFFFFF"  # beyaz dolgu (ASS BGR hex)
SUB_OUTLINE_CLR = "&H00000000"  # siyah kenarlık
SUB_SHADOW_CLR  = "&H80000000"  # yarı saydam gölge
SUB_OUTLINE_W   = 4
SUB_SHADOW_DST  = 2
SUB_MARGIN_V    = 160         # altta boşluk (piksel)
SUB_MAX_CHARS   = 28          # satır başına maksimum karakter


# ── Whisper Transkripsiyon ─────────────────────────────────────────────────

@dataclass
class WordToken:
    word: str
    start: float   # saniye
    end: float     # saniye


def transcribe_scene(scene: SceneAssets) -> list[WordToken]:
    """
    OpenAI Whisper API ile ses dosyasını word-level timestamp'larla transkrip eder.

    Returns
    -------
    list[WordToken]
    """
    from openai import OpenAI, APIError

    api_key = os.getenv("OPENAI_API_KEY", "")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY eksik — Whisper API için gerekli.")

    client = OpenAI(api_key=api_key)
    audio_path = scene.audio_path

    logger.info(f"[Whisper] Sahne {scene.scene_id} transkrip ediliyor → {audio_path.name}")

    try:
        with open(audio_path, "rb") as f:
            response = client.audio.transcriptions.create(
                model="whisper-1",
                file=f,
                language="tr",
                response_format="verbose_json",
                timestamp_granularities=["word"],
            )
    except APIError as e:
        raise RuntimeError(f"Whisper API hatası (sahne {scene.scene_id}): {e}") from e

    words: list[WordToken] = []

    # verbose_json dönen obje; kelime listesi response.words içinde
    raw_words = getattr(response, "words", None) or []
    for w in raw_words:
        text = getattr(w, "word", "").strip()
        if text:
            words.append(WordToken(
                word=text,
                start=float(getattr(w, "start", 0.0)),
                end=float(getattr(w, "end", 0.0)),
            ))

    # Boş dönerse segment düzeyine düş
    if not words:
        segments = getattr(response, "segments", []) or []
        for seg in segments:
            words.append(WordToken(
                word=getattr(seg, "text", "").strip(),
                start=float(getattr(seg, "start", 0.0)),
                end=float(getattr(seg, "end", 0.0)),
            ))

    logger.success(f"[Whisper] Sahne {scene.scene_id} → {len(words)} kelime")
    return words


def transcribe_all_parallel(scenes: list[SceneAssets], max_workers: int = 4) -> dict[int, list[WordToken]]:
    """
    Tüm sahneleri paralel thread ile transkrip eder.

    Returns
    -------
    dict[scene_id, list[WordToken]]
    """
    logger.info(f"[Whisper] {len(scenes)} sahne paralel transkrip ediliyor (workers={max_workers})...")
    results: dict[int, list[WordToken]] = {}

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {executor.submit(transcribe_scene, s): s for s in scenes}
        for future in as_completed(futures):
            scene = futures[future]
            try:
                results[scene.scene_id] = future.result()
            except Exception as e:
                logger.error(f"[Whisper] Sahne {scene.scene_id} transkripsiyon hatası: {e}")
                raise

    logger.success(f"[Whisper] Tüm sahneler transkrip edildi ✓")
    return results


# ── ASS Altyazı Dosyası Oluşturma ──────────────────────────────────────────

def _ass_time(seconds: float) -> str:
    """Saniyeyi ASS zaman formatına çevirir: H:MM:SS.cc"""
    h  = int(seconds // 3600)
    m  = int((seconds % 3600) // 60)
    s  = int(seconds % 60)
    cs = int(round((seconds % 1) * 100))
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _group_words_into_lines(
    words: list[WordToken],
    max_chars: int = SUB_MAX_CHARS,
) -> list[tuple[float, float, str]]:
    """
    Kelimeleri satır gruplarına böler.

    Returns
    -------
    list[(start, end, text)]
    """
    if not words:
        return []

    groups: list[tuple[float, float, str]] = []
    current: list[WordToken] = []
    current_len = 0

    for w in words:
        wlen = len(w.word) + 1
        if current_len + wlen > max_chars and current:
            text = " ".join(t.word for t in current)
            groups.append((current[0].start, current[-1].end, text))
            current = []
            current_len = 0
        current.append(w)
        current_len += wlen

    if current:
        text = " ".join(t.word for t in current)
        groups.append((current[0].start, current[-1].end, text))

    return groups


def build_ass(
    all_words: dict[int, list[WordToken]],
    scenes: list[SceneAssets],
    ass_path: Path,
) -> None:
    """
    Tüm sahnelerin kelime zaman damgalarını birleştirerek tek bir ASS dosyası üretir.
    Zaman ofsetleri her sahnenin toplam ses süresine göre kaydırılır.

    Parameters
    ----------
    all_words : dict[scene_id, list[WordToken]]
    scenes : list[SceneAssets]  — süre bilgisi için sıralı liste
    ass_path : Path             — yazılacak .ass dosya yolu
    """
    header = f"""\
[Script Info]
ScriptType: v4.00+
PlayResX: {VIDEO_W}
PlayResY: {VIDEO_H}
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{SUB_FONT_NAME},{SUB_FONT_SIZE},{SUB_PRIMARY_CLR},&H000000FF,{SUB_OUTLINE_CLR},{SUB_SHADOW_CLR},-1,0,0,0,100,100,0,0,1,{SUB_OUTLINE_W},{SUB_SHADOW_DST},2,20,20,{SUB_MARGIN_V},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    events: list[str] = []
    offset = 0.0   # her sahnenin toplam süre ofseti

    for scene in sorted(scenes, key=lambda s: s.scene_id):
        words = all_words.get(scene.scene_id, [])
        groups = _group_words_into_lines(words)

        for start, end, text in groups:
            abs_start = offset + start
            abs_end   = offset + end
            # Metni ASS için özel karakterlerden temizle
            safe_text = text.replace("{", "\\{").replace("}", "\\}")
            events.append(
                f"Dialogue: 0,{_ass_time(abs_start)},{_ass_time(abs_end)},"
                f"Default,,0,0,0,,{safe_text}"
            )

        offset += scene.audio_duration

    ass_path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    logger.info(f"[ASS] {len(events)} altyazı satırı → {ass_path.name}")


# ── FFmpeg Yardımcıları ────────────────────────────────────────────────────

def _ffmpeg(*args: str, label: str = "ffmpeg") -> None:
    """FFmpeg'i çalıştırır; hata olursa stderr'i içeren RuntimeError fırlatır."""
    cmd = ["ffmpeg", "-y", "-loglevel", "error", *args]
    logger.debug(f"[{label}] $ {' '.join(cmd)}")

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(
            f"FFmpeg hatası [{label}]:\n"
            f"  Komut : {' '.join(cmd)}\n"
            f"  Stderr: {result.stderr.strip()}"
        )


def _ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


# ── Sahne Klibi Üretimi ───────────────────────────────────────────────────

def build_scene_clip(scene: SceneAssets) -> Path:
    """
    Tek bir sahne için görsel + sesi birleştirerek video klibi üretir.

    Görsel: duration kadar loop ile ekranda tutulur.
    Ses   : audio_path'teki mp3 olduğu gibi kopyalanır.
    Çözünürlük: 1080×1920 (siyah padding ile)

    Returns
    -------
    Path — üretilen sahne klibi (.mp4)
    """
    out_path = TEMP_DIR / f"clip_{scene.scene_id:02d}.mp4"

    if out_path.exists():
        logger.debug(f"[Clip] Sahne {scene.scene_id} klibi zaten var, atlanıyor.")
        return out_path

    duration = scene.audio_duration
    if duration <= 0:
        duration = 5.0
        logger.warning(f"[Clip] Sahne {scene.scene_id} için ses süresi 0, 5s varsayıldı.")

    logger.info(f"[Clip] Sahne {scene.scene_id} klibi üretiliyor ({duration:.1f}s)...")

    # Görsel: 1080×1920'ye sığdır, boşlukları siyahla doldur
    scale_pad = (
        f"scale={VIDEO_W}:{VIDEO_H}:force_original_aspect_ratio=decrease,"
        f"pad={VIDEO_W}:{VIDEO_H}:(ow-iw)/2:(oh-ih)/2:black"
    )

    _ffmpeg(
        "-loop", "1",
        "-framerate", str(FPS),
        "-i", str(scene.image_path),
        "-i", str(scene.audio_path),
        "-vf", scale_pad,
        "-c:v", "libx264",
        "-preset", VIDEO_PRESET,
        "-crf", VIDEO_CRF,
        "-c:a", "aac",
        "-b:a", "192k",
        "-t", str(duration),
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        "-shortest",
        str(out_path),
        label=f"clip-{scene.scene_id}",
    )

    logger.success(f"[Clip] Sahne {scene.scene_id} → {out_path.name}")
    return out_path


def build_all_clips_parallel(scenes: list[SceneAssets], max_workers: int = 3) -> list[Path]:
    """
    Tüm sahne kliplerini paralel thread ile üretir.

    Returns
    -------
    list[Path] — scene_id sırasına göre sıralı klip yolları
    """
    logger.info(f"[Clip] {len(scenes)} sahne klibi paralel üretiliyor...")

    clip_map: dict[int, Path] = {}

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {executor.submit(build_scene_clip, s): s for s in scenes}
        for future in as_completed(futures):
            scene = futures[future]
            try:
                clip_map[scene.scene_id] = future.result()
            except Exception as e:
                logger.error(f"[Clip] Sahne {scene.scene_id} klip hatası: {e}")
                raise

    return [clip_map[s.scene_id] for s in sorted(scenes, key=lambda x: x.scene_id)]


# ── Concat ────────────────────────────────────────────────────────────────

def concatenate_clips(clip_paths: list[Path], out_path: Path) -> Path:
    """
    FFmpeg concat demux ile klipleri tek bir videoda birleştirir.
    Bu yöntem yeniden encode gerektirmez → hızlı ve kayıpsız.

    Returns
    -------
    Path — birleştirilmiş video yolu
    """
    if not clip_paths:
        raise ValueError("Birleştirilecek klip bulunamadı.")

    # concat liste dosyası oluştur
    list_file = TEMP_DIR / "concat_list.txt"
    lines = [f"file '{p.resolve()}'" for p in clip_paths]
    list_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    logger.info(f"[Concat] {len(clip_paths)} klip birleştiriliyor → {out_path.name}...")

    _ffmpeg(
        "-f", "concat",
        "-safe", "0",
        "-i", str(list_file),
        "-c", "copy",
        str(out_path),
        label="concat",
    )

    logger.success(f"[Concat] Birleştirildi → {out_path}")
    return out_path


# ── Altyazı Yakma (Burn) ───────────────────────────────────────────────────

def burn_subtitles(video_path: Path, ass_path: Path, out_path: Path) -> Path:
    """
    FFmpeg'in 'subtitles' filtresi ile ASS altyazıyı video'ya yak.

    ASS formatı FFmpeg tarafından doğrudan render edilir;
    ayrı bir yazı tipi veya harici araç gerekmez.

    Returns
    -------
    Path — altyazılı video yolu
    """
    logger.info(f"[Subtitles] Altyazı yakılıyor → {out_path.name}...")

    # Windows path'lerindeki backslash'ları escape et
    ass_escaped = str(ass_path.resolve()).replace("\\", "/").replace(":", "\\:")

    _ffmpeg(
        "-i", str(video_path),
        "-vf", f"subtitles='{ass_escaped}'",
        "-c:v", "libx264",
        "-preset", VIDEO_PRESET,
        "-crf", VIDEO_CRF,
        "-c:a", "copy",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        str(out_path),
        label="burn-subs",
    )

    logger.success(f"[Subtitles] Altyazı tamamlandı → {out_path}")
    return out_path


# ── Ana Render Fonksiyonu ──────────────────────────────────────────────────

def render_video(
    pipeline_result: PipelineResult,
    output_name: str = "final_video.mp4",
    skip_subtitles: bool = False,
    clip_workers: int = 3,
    whisper_workers: int = 4,
) -> Path:
    """
    PipelineResult → output/final_video.mp4

    Adımlar:
      1. Sahne kliplerini paralel üret
      2. Klipleri birleştir
      3. Whisper API ile paralel transkrip al
      4. ASS altyazı dosyası oluştur
      5. Altyazıyı videoya yak

    Parameters
    ----------
    pipeline_result : PipelineResult
        services.pipeline.run_core_pipeline() çıktısı.
    output_name : str
        Çıktı dosya adı (varsayılan: "final_video.mp4").
    skip_subtitles : bool
        True ise Whisper + altyazı adımları atlanır (hızlı test için).
    clip_workers : int
        Paralel klip üretimi için thread sayısı.
    whisper_workers : int
        Paralel Whisper transkripsiyon thread sayısı.

    Returns
    -------
    Path
        Kaydedilen final video yolu.
    """
    if not _ffmpeg_available():
        raise RuntimeError(
            "FFmpeg bulunamadı. Kurmak için:\n"
            "  Ubuntu/Debian: sudo apt install ffmpeg\n"
            "  macOS:         brew install ffmpeg\n"
            "  Windows:       https://ffmpeg.org/download.html"
        )

    scenes = sorted(pipeline_result.scenes, key=lambda s: s.scene_id)
    if not scenes:
        raise ValueError("PipelineResult içinde sahne bulunamadı.")

    final_output = OUTPUT_DIR / output_name
    merged_path  = TEMP_DIR / "merged_raw.mp4"
    ass_path     = TEMP_DIR / "subtitles.ass"

    logger.info(
        f"[VideoEditor] ▶ Render başlıyor — "
        f"'{pipeline_result.title}' | {len(scenes)} sahne | "
        f"toplam ≈{pipeline_result.total_duration:.1f}s"
    )

    # ── 1. Sahne klipleri ──────────────────────────────────────────────────
    clip_paths = build_all_clips_parallel(scenes, max_workers=clip_workers)

    # ── 2. Klipleri birleştir ──────────────────────────────────────────────
    concatenate_clips(clip_paths, merged_path)

    if skip_subtitles:
        shutil.copy(merged_path, final_output)
        logger.info("[VideoEditor] Altyazı adımı atlandı (skip_subtitles=True).")
        logger.success(f"[VideoEditor] ✓ Final video → {final_output}")
        return final_output

    # ── 3. Whisper transkripsiyon ──────────────────────────────────────────
    all_words = transcribe_all_parallel(scenes, max_workers=whisper_workers)

    # ── 4. ASS altyazı dosyası ────────────────────────────────────────────
    build_ass(all_words, scenes, ass_path)

    # ── 5. Altyazıyı videoya yak ──────────────────────────────────────────
    burn_subtitles(merged_path, ass_path, final_output)

    # Temp kliplerini temizle (büyük dosyalar)
    _cleanup_clips(clip_paths + [merged_path])

    logger.success(
        f"[VideoEditor] ✓ Render tamamlandı → {final_output}\n"
        f"            Boyut: {final_output.stat().st_size / 1_048_576:.1f} MB"
    )
    return final_output


def _cleanup_clips(paths: list[Path]) -> None:
    """Geçici klip dosyalarını siler."""
    for p in paths:
        try:
            if p.exists():
                p.unlink()
        except OSError as e:
            logger.warning(f"[Cleanup] {p.name} silinemedi: {e}")

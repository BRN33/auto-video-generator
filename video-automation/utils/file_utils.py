"""
file_utils.py
─────────────
Geçici dosya yönetimi, klasör temizliği ve yol yardımcıları.
"""

from __future__ import annotations
import shutil
from pathlib import Path

from loguru import logger
from config import TEMP_DIR


def clear_temp(confirm: bool = True) -> None:
    """
    TEMP_DIR içindeki tüm geçici dosyaları siler.

    Parameters
    ----------
    confirm : bool
        True ise silmeden önce log kaydı atar.
    """
    files = list(TEMP_DIR.glob("*"))
    if not files:
        logger.debug("[FILE] Temizlenecek geçici dosya yok.")
        return

    if confirm:
        logger.info(f"[FILE] {len(files)} geçici dosya siliniyor...")

    for f in files:
        if f.is_file():
            f.unlink()
        elif f.is_dir():
            shutil.rmtree(f)

    logger.debug("[FILE] Geçici klasör temizlendi.")


def ensure_dirs(*paths: Path) -> None:
    """Verilen tüm dizinlerin var olmasını sağlar."""
    for p in paths:
        p.mkdir(parents=True, exist_ok=True)


def unique_output_name(base: str = "video", ext: str = "mp4") -> str:
    """
    Var olan dosyalarla çakışmayan sıralı dosya adı üretir.
    Örnek: video_001.mp4, video_002.mp4 …
    """
    from config import OUTPUT_DIR
    i = 1
    while True:
        name = f"{base}_{i:03d}.{ext}"
        if not (OUTPUT_DIR / name).exists():
            return name
        i += 1

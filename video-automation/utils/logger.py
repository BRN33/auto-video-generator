"""
logger.py
─────────
Loguru'yu proje genelinde standart şekilde yapılandırır.
Hem terminal hem de dosya çıktısı üretir.

Kullanım:
    from utils.logger import setup_logger
    setup_logger()
"""

from __future__ import annotations
import sys
from pathlib import Path
from loguru import logger


def setup_logger(log_dir: Path | None = None, level: str = "INFO") -> None:
    """
    Loguru'yu yapılandırır.

    Parameters
    ----------
    log_dir : Path | None
        Log dosyasının yazılacağı klasör. None ise yalnızca terminale yazar.
    level : str
        Minimum log seviyesi ("DEBUG", "INFO", "WARNING", "ERROR").
    """
    logger.remove()  # varsayılan handler'ı temizle

    # Renkli terminal çıktısı
    logger.add(
        sys.stderr,
        level=level,
        format=(
            "<green>{time:HH:mm:ss}</green> | "
            "<level>{level: <8}</level> | "
            "<cyan>{name}</cyan>:<cyan>{function}</cyan> — "
            "<level>{message}</level>"
        ),
        colorize=True,
    )

    # Dosyaya yazma (opsiyonel)
    if log_dir is not None:
        log_dir.mkdir(parents=True, exist_ok=True)
        logger.add(
            log_dir / "run_{time:YYYY-MM-DD}.log",
            level="DEBUG",
            rotation="1 day",
            retention="7 days",
            encoding="utf-8",
            format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function} — {message}",
        )

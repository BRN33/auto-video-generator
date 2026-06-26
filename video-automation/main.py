"""
main.py — Uçtan Uca Video Üretim Orkestratorü
══════════════════════════════════════════════
İki çalışma modu:

  CLI      : python main.py                    → interaktif sorular sorar
             python main.py --text "metin..."  → doğrudan çalışır
  Streamlit: streamlit run main.py             → web arayüzü açılır

Pipeline adımları:
  1/6  Metin → GPT-4o Structured Outputs → sahneler + visual prompt'lar
  2/6  OpenAI TTS / ElevenLabs → her sahne için ayrı .mp3
  3/6  Stability AI / DALL-E 3 → her sahne için dikey görsel
  4/6  FFmpeg → görsel + ses → sahne klibi → hepsini birleştir
  5/6  Whisper API → kelime bazlı zaman damgaları → ASS altyazı yak
  6/6  YouTube Shorts + Instagram Reels yükle (opsiyonel)
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

# ── Streamlit ortam tespiti ────────────────────────────────────────────────
_IS_STREAMLIT = "streamlit" in sys.modules or any("streamlit" in a for a in sys.argv)


# ══════════════════════════════════════════════════════════════════════════════
# Pipeline Çekirdeği
# ══════════════════════════════════════════════════════════════════════════════

class PipelineStep:
    """Adım numarası, başlık ve durum bilgisini taşır."""
    TOTAL = 6

    def __init__(self, n: int, label: str):
        self.n     = n
        self.label = label

    def __str__(self) -> str:
        return f"Adım {self.n}/{self.TOTAL}: {self.label}"


STEPS = [
    PipelineStep(1, "Metin sahnelere bölünüyor       (GPT-4o)"),
    PipelineStep(2, "Sesler üretiliyor                (TTS)"),
    PipelineStep(3, "Görseller üretiliyor             (AI)"),
    PipelineStep(4, "Video klipleri birleştiriliyor   (FFmpeg)"),
    PipelineStep(5, "Altyazı ekleniyor                (Whisper)"),
    PipelineStep(6, "Platformlara yükleniyor          (Paylaşım)"),
]


def run_full_pipeline(
    text: str,
    title: str = "Kısa Video",
    max_scenes: int = 8,
    output_name: str = "final_video.mp4",
    skip_subtitles: bool = False,
    publish_youtube: bool = False,
    publish_instagram: bool = False,
    on_step: "Callable[[PipelineStep], None] | None" = None,
) -> Path:
    """
    Uçtan uca pipeline: ham metin → yayına hazır video dosyası.

    Parameters
    ----------
    text : str
        İşlenecek ham metin veya hikaye.
    title : str
        Video başlığı (metadata ve yükleme için).
    max_scenes : int
        GPT-4o'nun üretmesini istediğin maksimum sahne sayısı.
    output_name : str
        output/ klasörüne kaydedilecek dosya adı.
    skip_subtitles : bool
        True ise Whisper + altyazı adımı atlanır (hızlı test).
    publish_youtube : bool
        True ise YouTube Shorts'a yükle.
    publish_instagram : bool
        True ise Instagram Reels'a yükle.
    on_step : callable | None
        Her adım başlangıcında çağrılacak callback (Streamlit için).

    Returns
    -------
    Path
        Kaydedilen final video dosyasının tam yolu.
    """
    from typing import Callable

    from utils.logger import setup_logger
    from services.pipeline import run_core_pipeline
    from services.video_editor import render_video
    from services.sharing_service import share_video

    setup_logger(log_dir=Path("logs"))

    def _step(idx: int) -> None:
        """Adım bildirimini hem loguru hem callback'e gönderir."""
        from loguru import logger
        step = STEPS[idx]
        logger.info(f"▶  {step}")
        if on_step:
            on_step(step)

    start = time.perf_counter()

    # ── 1/6: GPT-4o sahne bölme ───────────────────────────────────────────
    _step(0)
    pipeline_result = run_core_pipeline(
        text=text,
        title=title,
        max_scenes=max_scenes,
    )

    # ── 4/6 ve 5/6: FFmpeg + Whisper altyazı ─────────────────────────────
    # (Adım 2 ve 3 run_core_pipeline içinde loglaniyor; burada 4'ü bildiriyoruz)
    _step(3)
    video_path = render_video(
        pipeline_result=pipeline_result,
        output_name=output_name,
        skip_subtitles=skip_subtitles,
    )

    # ── 6/6: Paylaşım ─────────────────────────────────────────────────────
    share_results: dict[str, str] = {}
    if publish_youtube or publish_instagram:
        _step(5)
        share_results = share_video(
            video_path=video_path,
            title=title,
            hashtags=["shorts", "keşfet", "viral"],
            youtube=publish_youtube,
            instagram=publish_instagram,
        )

    elapsed = time.perf_counter() - start

    from loguru import logger
    logger.success(
        f"\n{'═'*55}\n"
        f"  ✅  Pipeline tamamlandı ({elapsed:.0f}s)\n"
        f"  📁  {video_path}\n"
        f"  📦  {video_path.stat().st_size / 1_048_576:.1f} MB\n"
        + (
            "".join(f"  🔗  {p.upper()}: {u}\n" for p, u in share_results.items())
            if share_results else ""
        )
        + f"{'═'*55}"
    )

    return video_path


# ══════════════════════════════════════════════════════════════════════════════
# CLI Modu — Rich terminal çıktısı
# ══════════════════════════════════════════════════════════════════════════════

def _cli() -> None:
    """
    İnteraktif CLI modu.
    Argüman verilmezse kullanıcıya sorular sorar;
    --text gibi flag'ler verilirse doğrudan çalışır.
    """
    import argparse
    from loguru import logger

    try:
        from rich.console import Console
        from rich.panel import Panel
        from rich.progress import Progress, SpinnerColumn, TextColumn, TimeElapsedColumn
        from rich.prompt import Prompt, Confirm
        from rich.table import Table
        from rich import box
        _rich = True
    except ImportError:
        _rich = False

    console = Console() if _rich else None

    # ── Banner ─────────────────────────────────────────────────────────────
    if _rich:
        console.print(Panel.fit(
            "[bold cyan]🎬 Metinden Kısa Video Üretici[/bold cyan]\n"
            "[dim]GPT-4o · TTS · Stability AI · FFmpeg · Whisper[/dim]",
            border_style="cyan",
        ))
    else:
        print("\n" + "="*55)
        print("  🎬  Metinden Kısa Video Üretici")
        print("="*55 + "\n")

    # ── Argümanları parse et ───────────────────────────────────────────────
    parser = argparse.ArgumentParser(
        prog="python main.py",
        description="Metinden otomatik Shorts/Reels video üretir",
        add_help=True,
    )
    parser.add_argument("--text",      "-t", default=None,
                        help="İşlenecek metin veya .txt dosya yolu")
    parser.add_argument("--title",     "-T", default=None,
                        help="Video başlığı")
    parser.add_argument("--scenes",    "-s", type=int, default=None,
                        help="Maks. sahne sayısı (3-10, varsayılan: 6)")
    parser.add_argument("--output",    "-o", default="final_video.mp4",
                        help="Çıktı dosya adı")
    parser.add_argument("--no-subs",   action="store_true",
                        help="Altyazı adımını atla (hızlı test)")
    parser.add_argument("--youtube",   action="store_true",
                        help="YouTube Shorts'a yükle")
    parser.add_argument("--instagram", action="store_true",
                        help="Instagram Reels'a yükle")
    parser.add_argument("--no-share",  action="store_true",
                        help="Yükleme adımını tamamen atla")

    args = parser.parse_args()

    # ── İnteraktif giriş (argüman verilmemişse) ───────────────────────────
    def _ask(prompt: str, default: str = "") -> str:
        if _rich:
            return Prompt.ask(f"[bold yellow]{prompt}[/bold yellow]", default=default)
        val = input(f"  {prompt} [{default}]: ").strip()
        return val or default

    def _confirm(prompt: str, default: bool = False) -> bool:
        if _rich:
            return Confirm.ask(f"[bold yellow]{prompt}[/bold yellow]", default=default)
        val = input(f"  {prompt} ({'E/h' if default else 'e/H'}): ").strip().lower()
        return (val in ("e", "evet", "y", "yes")) if val else default

    # Metin
    raw_text: str = args.text or ""
    if not raw_text:
        if _rich:
            console.print("\n[bold]📝 Metin veya Hikaye[/bold] [dim](boş satır + Enter ile bitir)[/dim]")
        else:
            print("\n📝 Metin veya hikayeni gir (boş satır + Enter ile bitir):")
        lines = []
        while True:
            try:
                line = input("  " if not _rich else "  > ")
            except EOFError:
                break
            if line == "" and lines:
                break
            lines.append(line)
        raw_text = "\n".join(lines).strip()

    # .txt dosya yolu verilmişse oku
    p = Path(raw_text)
    if p.exists() and p.suffix in (".txt", ".md"):
        raw_text = p.read_text(encoding="utf-8").strip()
        _print(console, f"📄 Dosya okundu: {p} ({len(raw_text)} karakter)")

    if not raw_text:
        _print(console, "[red]Metin boş olamaz. Çıkılıyor.[/red]" if _rich else "Metin boş. Çıkılıyor.")
        sys.exit(1)

    # Başlık
    title = args.title or _ask("Video başlığı", "Kısa Video")

    # Sahne sayısı
    if args.scenes is not None:
        max_scenes = max(3, min(10, args.scenes))
    else:
        raw = _ask("Maks. sahne sayısı (3-10)", "6")
        try:
            max_scenes = max(3, min(10, int(raw)))
        except ValueError:
            max_scenes = 6

    # Altyazı
    skip_subs = args.no_subs

    # Paylaşım
    pub_yt = args.youtube
    pub_ig = args.instagram
    if not args.no_share and not args.youtube and not args.instagram:
        pub_yt = _confirm("YouTube Shorts'a yükle?", default=False)
        pub_ig = _confirm("Instagram Reels'a yükle?", default=False)

    # ── Özet Tablo ─────────────────────────────────────────────────────────
    if _rich:
        tbl = Table(box=box.SIMPLE, show_header=False, padding=(0, 1))
        tbl.add_column(style="dim")
        tbl.add_column(style="bold white")
        tbl.add_row("Başlık",        title)
        tbl.add_row("Sahne sayısı",  str(max_scenes))
        tbl.add_row("Altyazı",       "Hayır (hızlı)" if skip_subs else "Evet (Whisper)")
        tbl.add_row("YouTube",       "✅ Evet" if pub_yt else "⬜ Hayır")
        tbl.add_row("Instagram",     "✅ Evet" if pub_ig else "⬜ Hayır")
        tbl.add_row("Metin (önizleme)", raw_text[:80] + ("…" if len(raw_text) > 80 else ""))
        console.print(Panel(tbl, title="[bold]Pipeline Ayarları[/bold]", border_style="dim"))
    else:
        print(f"\n  Başlık      : {title}")
        print(f"  Sahne       : {max_scenes}")
        print(f"  Altyazı     : {'Hayır' if skip_subs else 'Evet'}")
        print(f"  YouTube     : {'Evet' if pub_yt else 'Hayır'}")
        print(f"  Instagram   : {'Evet' if pub_ig else 'Hayır'}\n")

    # ── Pipeline'ı çalıştır ────────────────────────────────────────────────
    if _rich:
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            TimeElapsedColumn(),
            console=console,
            transient=False,
        ) as progress:
            task = progress.add_task("[cyan]Başlatılıyor...[/cyan]", total=None)

            def _on_step(step: PipelineStep) -> None:
                progress.update(task, description=f"[cyan]{step}[/cyan]")

            try:
                video_path = run_full_pipeline(
                    text=raw_text,
                    title=title,
                    max_scenes=max_scenes,
                    output_name=args.output,
                    skip_subtitles=skip_subs,
                    publish_youtube=pub_yt,
                    publish_instagram=pub_ig,
                    on_step=_on_step,
                )
                progress.update(task, description="[green]✅ Tamamlandı![/green]")
            except Exception as exc:
                progress.update(task, description=f"[red]❌ Hata: {exc}[/red]")
                raise

        console.print(Panel.fit(
            f"[bold green]✅ Video hazır![/bold green]\n"
            f"📁 [link=file://{video_path.resolve()}]{video_path}[/link]\n"
            f"📦 {video_path.stat().st_size / 1_048_576:.1f} MB",
            border_style="green",
        ))
    else:
        print("\n" + "-"*55)
        step_statuses: list[str] = []

        def _on_step_plain(step: PipelineStep) -> None:
            print(f"\n  ▶  {step}")
            step_statuses.append(str(step))

        video_path = run_full_pipeline(
            text=raw_text,
            title=title,
            max_scenes=max_scenes,
            output_name=args.output,
            skip_subtitles=skip_subs,
            publish_youtube=pub_yt,
            publish_instagram=pub_ig,
            on_step=_on_step_plain,
        )
        print(f"\n{'='*55}")
        print(f"  ✅  Video hazır!")
        print(f"  📁  {video_path}")
        print(f"  📦  {video_path.stat().st_size / 1_048_576:.1f} MB")
        print(f"{'='*55}\n")


def _print(console, msg: str) -> None:
    """Rich veya plain print."""
    if console:
        console.print(msg)
    else:
        import re
        print("  " + re.sub(r"\[.*?\]", "", msg))


# ══════════════════════════════════════════════════════════════════════════════
# Streamlit Modu — Web arayüzü
# ══════════════════════════════════════════════════════════════════════════════

def _streamlit_app() -> None:
    import queue
    import threading

    import streamlit as st

    st.set_page_config(
        page_title="Kısa Video Üretici",
        page_icon="🎬",
        layout="centered",
    )

    # ── Başlık ─────────────────────────────────────────────────────────────
    st.title("🎬 Metinden Kısa Video Üretici")
    st.caption(
        "Metin yaz → GPT-4o sahnelere böler → AI ses ve görsel üretir "
        "→ FFmpeg video derler → Whisper altyazı ekler → paylaş."
    )
    st.divider()

    # ── Giriş Formu ────────────────────────────────────────────────────────
    with st.form("pipeline_form", border=True):
        text = st.text_area(
            "📝 Metin veya Hikaye",
            height=200,
            placeholder=(
                "Buraya hikayeni veya metnini yaz…\n\n"
                "Örnek: Ormanın derinliklerinde, kimsenin bilmediği bir köyde "
                "yaşlı bir demirci ustası vardı. Her sabah güneş doğmadan önce…"
            ),
        )
        title = st.text_input("🏷️ Video Başlığı", value="Kısa Video", max_chars=97)

        col_a, col_b = st.columns(2)
        with col_a:
            max_scenes = st.slider("🎬 Maks. Sahne Sayısı", min_value=3, max_value=10, value=6)
            skip_subs  = st.toggle("⚡ Altyazısız (hızlı test)", value=False)
        with col_b:
            pub_yt = st.toggle("▶️ YouTube Shorts'a Yükle", value=False)
            pub_ig = st.toggle("📸 Instagram Reels'a Yükle", value=False)

        submitted = st.form_submit_button(
            "🚀 Videoyu Oluştur",
            use_container_width=True,
            type="primary",
        )

    # ── Pipeline çalıştır ──────────────────────────────────────────────────
    if not submitted:
        return

    if not text.strip():
        st.error("⚠️ Lütfen bir metin girin.")
        return

    st.divider()

    # Adım durumu için kuyruk: (adım_no, etiket)
    step_queue: queue.Queue = queue.Queue()
    result_box: dict        = {}
    error_box:  dict        = {}

    def _on_step(step: PipelineStep) -> None:
        step_queue.put(step)

    def _worker() -> None:
        try:
            path = run_full_pipeline(
                text=text,
                title=title,
                max_scenes=max_scenes,
                skip_subtitles=skip_subs,
                publish_youtube=pub_yt,
                publish_instagram=pub_ig,
                on_step=_on_step,
            )
            result_box["path"] = path
        except Exception as exc:
            error_box["err"] = exc
        finally:
            step_queue.put(None)   # sentinel → bitti sinyali

    thread = threading.Thread(target=_worker, daemon=True)
    thread.start()

    # ── Canlı adım durumu ──────────────────────────────────────────────────
    status_placeholder = st.empty()
    bar = st.progress(0)

    step_pct = {
        1: 10, 2: 30, 3: 50, 4: 70, 5: 88, 6: 98,
    }

    current_step = 0
    while True:
        try:
            item = step_queue.get(timeout=1)
        except queue.Empty:
            continue

        if item is None:          # sentinel — pipeline bitti
            break

        step: PipelineStep = item
        current_step = step.n
        pct = step_pct.get(step.n, 50)

        bar.progress(pct)
        with status_placeholder.container():
            cols = st.columns(PipelineStep.TOTAL)
            icons = {
                1: "🧠", 2: "🎙️", 3: "🖼️",
                4: "🎞️", 5: "📝", 6: "📤",
            }
            labels = {
                1: "Senaryo",  2: "Ses",     3: "Görsel",
                4: "Video",    5: "Altyazı", 6: "Paylaşım",
            }
            for i, col in enumerate(cols, start=1):
                with col:
                    if i < step.n:
                        st.markdown(f"**{icons[i]}** ~~{labels[i]}~~")
                    elif i == step.n:
                        st.markdown(f"**{icons[i]} {labels[i]}** ⏳")
                    else:
                        st.markdown(f"{icons[i]} {labels[i]}")

    thread.join()
    bar.progress(100)

    # ── Hata ───────────────────────────────────────────────────────────────
    if "err" in error_box:
        st.error(f"❌ Pipeline hatası: {error_box['err']}")
        with st.expander("Teknik detay"):
            import traceback
            st.code(traceback.format_exc())
        return

    # ── Başarı ─────────────────────────────────────────────────────────────
    video_path: Path = result_box["path"]
    status_placeholder.empty()

    st.success("✅ Video başarıyla oluşturuldu!")

    video_bytes = video_path.read_bytes()
    st.video(video_bytes)

    c1, c2 = st.columns(2)
    with c1:
        st.download_button(
            "⬇️ Videoyu İndir",
            data=video_bytes,
            file_name=video_path.name,
            mime="video/mp4",
            use_container_width=True,
        )
    with c2:
        size_mb = video_path.stat().st_size / 1_048_576
        st.metric("Dosya Boyutu", f"{size_mb:.1f} MB")

    st.caption(f"📁 Sunucu yolu: `{video_path.resolve()}`")


# ══════════════════════════════════════════════════════════════════════════════
# Giriş Noktası
# ══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    if _IS_STREAMLIT:
        _streamlit_app()
    else:
        _cli()

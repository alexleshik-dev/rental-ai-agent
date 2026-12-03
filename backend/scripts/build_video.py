"""Готовит демонстрационный ролик: webm в mp4 плюс поясняющие подписи.

Подписи берутся из demo/timeline.json, который пишет record_demo.py: там время
начала каждого раздела от старта записи. Поэтому подписи не разъезжаются при
перезаписи ролика, даже если модель отвечает быстрее или медленнее.

Запуск: .venv/bin/python scripts/build_video.py
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

OUT = Path("/root/rental-agent/demo")
RAW = OUT / "demo_raw.webm"
TIMELINE = OUT / "timeline.json"
MP4 = OUT / "rental-agent-demo.mp4"

# Задание требует ролик на 3-5 минут, а живой диалог идёт столько, сколько
# отвечает модель. Если запись получилась короче, дотягиваем её последним кадром.
MIN_DURATION = 200.0

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_SIZE = 30
BOX_COLOR = "0x101828@0.82"
TEXT_COLOR = "ffffff"
BOX_BORDER = 16
BOTTOM_MARGIN = 44


def duration(path: Path) -> float:
    """Длительность файла в секундах, спрашиваем у ffprobe."""
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(path)],
        capture_output=True, text=True, check=True,
    )
    return float(result.stdout.strip())


def load_marks() -> list[dict[str, object]]:
    marks = json.loads(TIMELINE.read_text(encoding="utf-8"))
    return [m for m in marks if m.get("text")]


def build_filter(marks: list[dict[str, object]], total: float, work: Path) -> str:
    """Собирает цепочку drawtext: каждая подпись живёт до начала следующей."""
    parts: list[str] = []
    for index, mark in enumerate(marks):
        start = float(mark["at"])  # type: ignore[arg-type]
        end = float(marks[index + 1]["at"]) if index + 1 < len(marks) else total  # type: ignore[arg-type]
        if end - start < 1.0:
            continue
        # текст кладём в файл: в подписях есть двоеточия и запятые, экранировать их
        # в строке фильтра неудобно и легко ошибиться
        caption_file = work / f"caption_{index:02d}.txt"
        caption_file.write_text(str(mark["text"]), encoding="utf-8")
        parts.append(
            "drawtext="
            f"fontfile={FONT}:"
            f"textfile={caption_file}:"
            f"fontcolor={TEXT_COLOR}:fontsize={FONT_SIZE}:"
            f"box=1:boxcolor={BOX_COLOR}:boxborderw={BOX_BORDER}:"
            "x=(w-text_w)/2:"
            f"y=h-text_h-{BOTTOM_MARGIN}:"
            f"enable='between(t,{start:.2f},{end:.2f})'"
        )
    return ",".join(parts)


def main() -> None:
    if not RAW.exists():
        sys.exit(f"нет записи {RAW}: сначала scripts/record_demo.py")
    if not TIMELINE.exists():
        sys.exit(f"нет разметки {TIMELINE}: сначала scripts/record_demo.py")

    recorded = duration(RAW)
    pad = max(0.0, MIN_DURATION - recorded)
    total = recorded + pad
    marks = load_marks()
    print(f"запись {recorded:.1f} с, разделов с подписями: {len(marks)}"
          + (f", дотягиваю до {total:.0f} с" if pad else ""))

    work = Path(tempfile.mkdtemp(prefix="captions_"))
    try:
        chain = build_filter(marks, total, work)
        if pad:
            chain = f"tpad=stop_mode=clone:stop_duration={pad:.2f}," + chain
        command = [
            "ffmpeg", "-y", "-loglevel", "error",
            "-i", str(RAW),
            "-vf", chain,
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            "-an", str(MP4),
        ]
        subprocess.run(command, check=True)
    finally:
        shutil.rmtree(work, ignore_errors=True)

    print(f"ролик: {MP4} ({duration(MP4):.1f} с, {MP4.stat().st_size / 1_000_000:.1f} МБ)")


if __name__ == "__main__":
    main()

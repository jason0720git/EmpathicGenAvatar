"""Two-up Korean articulation review. Reuses the same track & video clock in every mode."""

from speech import p
from pathlib import Path
from export import video
import sys, json, subprocess, shutil
from imageio_ffmpeg import get_ffmpeg_exe

dest = Path("apps/web/public/face05/media/j")
dest.mkdir(parents=True, exist_ok=True)
labels = {
    "baseline": "⑥-G 방식",
    "front": "정면 · 기존 조음",
    "art": "모음 제어 1차",
    "tuned": "⑥-H 재보정",
}
modes = {
    "compare": ["baseline", "tuned"],
    "final": ["tuned"],
    "lip": ["front", "tuned"],
    "pass": ["art", "tuned"],
    "base": ["baseline"],
}
shots = [
    (47, "기본 경청"),
    (129, "바다 보러"),
    (356, "물 두 병"),
    (620, "무리하지 말고"),
    (1072, "아메리카노 · ㅁ"),
    (1308, "아"),
    (1315, "이"),
    (1322, "우"),
    (1327, "에"),
    (1333, "오"),
    (1564, "하나 둘 셋"),
    (2020, "빠른 안내"),
    (2390, "별도 검증 · 경청"),
    (2498, "국물이랑 밥"),
    (2718, "발표 축하"),
    (2970, "예약 안내"),
    (3430, "인사"),
]


def mobile():
    for key, start, duration in [
        ("final", 0, 140.4),
        ("compare", 49, 8),
        ("lip", 49, 8),
    ]:
        subprocess.run(
            [
                get_ffmpeg_exe(),
                "-v",
                "error",
                "-y",
                "-ss",
                str(start),
                "-i",
                str(dest / f"{key}.mp4"),
                "-t",
                str(duration),
                "-c:v",
                "libx264",
                "-crf",
                "25",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-ac",
                "1",
                "-b:a",
                "64k",
                "-movflags",
                "+faststart",
                str(dest / f"{key}-mobile.mp4"),
            ],
            check=True,
        )


if __name__ == "__main__":
    (dest / "timing.js").write_text(
        "window.timeline=" + json.dumps(shots, ensure_ascii=False), encoding="utf8"
    )
    for name in sys.argv[1:]:
        if name == "mobile":
            mobile()
        else:
            video(
                name,
                modes[name],
                directory=dest,
                shots=shots,
                source_dir=p,
                extra_labels=labels,
                crf=10,
            )

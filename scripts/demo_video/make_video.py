"""Z timeline.json (record.py) buduje plan stałych 30 kl./s i wywołuje encode.swift.

    python scripts/demo_video/make_video.py <katalog_klatek> <katalog_audio> <wyjście.mp4>
"""
from __future__ import annotations

import bisect
import json
import subprocess
import sys
from pathlib import Path

FPS = 30
PRE = 0.25   # zapas przed pierwszą sceną [s]
POST = 0.6   # wybrzmienie po ostatniej scenie [s]


def main(frames_dir: Path, audio_dir: Path, out: Path) -> None:
    tl = json.loads((frames_dir / "timeline.json").read_text())
    fr = tl["frames"]
    ts = [f["t"] for f in fr]
    # znaczniki CDP i time.time() są w sekundach epoki; korekta, gdyby się rozjechały
    skew = 0.0 if abs(ts[0] - tl["start"]) < 30 else ts[0] - tl["start"]
    t0, t1 = tl["start"] - PRE, tl["end"] + POST
    n = int((t1 - t0) * FPS)
    seq = []
    for k in range(n):
        t = t0 + k / FPS + skew
        j = max(0, bisect.bisect_right(ts, t) - 1)
        seq.append(str(frames_dir / fr[j]["file"]))
    audio = [{"file": str(audio_dir / f"{m['scene']}.mp3"), "at": round(m["audio_at"] - t0, 3)} for m in tl["marks"]]
    plan = {"fps": FPS, "width": 1920, "height": 1080, "frames": seq, "audio": audio}
    pf = frames_dir / "plan.json"
    pf.write_text(json.dumps(plan))
    print(f"{n} klatek ({n / FPS:.1f} s), skew {skew:.3f} s, lektor: {[a['at'] for a in audio]}")
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["swift", str(Path(__file__).with_name("encode.swift")), str(pf), str(out)], check=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))

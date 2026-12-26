"""Create a smooth HD (1440x900) MP4 demo walkthrough video from real captured UI screenshots."""
import subprocess
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

BASE_DIR = Path(__file__).resolve().parent.parent
SHOTS_DIR = BASE_DIR / "docs" / "screenshots"
DEMO_DIR = BASE_DIR / "docs" / "demo"
FRAMES_DIR = DEMO_DIR / "_frames"
DEMO_DIR.mkdir(parents=True, exist_ok=True)
FRAMES_DIR.mkdir(parents=True, exist_ok=True)

OUT_MP4 = DEMO_DIR / "demo_walkthrough.mp4"

SLIDES = [
    (BASE_DIR / "docs" / "architecture_diagram.png",
     "1 / 9  —  7-Layer System Architecture",
     "NorthStar Retail Analytics · Autonomous Data Pipeline Reliability & Recovery Platform",
     5.0),
    (SHOTS_DIR / "01_incident_overview.png",
     "2 / 9  —  Operational Incident Overview & A2 DAG",
     "6 deterministic rules detected · A6 weighted priority ranking · blocked downstream stages",
     5.5),
    (SHOTS_DIR / "02_observability_logs.png",
     "3 / 9  —  Pipeline Observability & Log Stream (Mission A)",
     "Consolidated run health, source-to-loaded ratio bars, mismatch flags & searchable logs",
     5.0),
    (SHOTS_DIR / "03_incident_deep_dive_inc03.png",
     "4 / 9  —  INC-03 Deep-Dive: Payment Reconciliation & AI Diagnosis",
     "Exact Python/SQL variance: missing, mismatched, duplicate & orphan payments · structured AI JSON",
     5.5),
    (SHOTS_DIR / "04_schema_drift_inc04.png",
     "5 / 9  —  INC-04: Schema Contract Drift Detection (A7)",
     "Detected renamed (unit_price→item_unit_price), removed, added & type-changed fields",
     5.0),
    (SHOTS_DIR / "05_watermark_late_data_inc05.png",
     "6 / 9  —  INC-05: Watermark & Late-Arriving Data (A3)",
     "24 POS_RETAIL rows before 2026-12-25 watermark isolated for controlled backfill",
     4.5),
    (SHOTS_DIR / "06_ai_disabled_degraded_mode.png",
     "7 / 9  —  Degraded Mode: AI Service Disabled (AT-07)",
     "Yellow banner active · deterministic rules, SQL impact & console stay 100% operational",
     5.0),
    (SHOTS_DIR / "07_recovery_scorecard_and_gate.png",
     "8 / 9  —  Recovery Scorecard (A8), Replay (A1) & Approval Gate (A5)",
     "All 6 safe local simulations run · 5 RESOLVED, 1 PARTIAL (Finance hold) · idempotent replay proven",
     6.0),
    (SHOTS_DIR / "08_audit_trail_and_integrity.png",
     "9 / 9  —  Audit Trail, Batch Registry & SHA-256 Raw Integrity",
     "All approvals & rejected unsafe AI proposals logged · 11/11 raw source files 100% untouched",
     5.5),
]

TARGET_W, TARGET_H = 1440, 900


def get_font(size: int, bold: bool = False):
    candidates = [
        r"C:\Windows\Fonts\segoeuib.ttf" if bold else r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\arialbd.ttf" if bold else r"C:\Windows\Fonts\arial.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def build_frame(img_path: Path, title: str, subtitle: str, idx: int) -> Path:
    canvas = Image.new("RGB", (TARGET_W, TARGET_H), (11, 15, 25))
    src = Image.open(img_path).convert("RGB")

    # Fit into area above caption bar (height 820)
    avail_h = TARGET_H - 80
    scale = min(TARGET_W / src.width, avail_h / src.height)
    new_w = int(src.width * scale)
    new_h = int(src.height * scale)
    resized = src.resize((new_w, new_h), Image.Resampling.LANCZOS)
    ox = (TARGET_W - new_w) // 2
    oy = (avail_h - new_h) // 2
    canvas.paste(resized, (ox, oy))

    # Crisp dark caption bar at bottom
    draw = ImageDraw.Draw(canvas)
    draw.rectangle([(0, avail_h), (TARGET_W, TARGET_H)], fill=(15, 23, 42))
    draw.rectangle([(0, avail_h), (TARGET_W, avail_h + 2)], fill=(59, 130, 246))

    f_title = get_font(22, bold=True)
    f_sub = get_font(15, bold=False)
    draw.text((28, avail_h + 14), title, font=f_title, fill=(248, 250, 252))
    draw.text((28, avail_h + 46), subtitle, font=f_sub, fill=(148, 163, 184))

    # Progress badge bottom right
    f_badge = get_font(13, bold=True)
    draw.text((TARGET_W - 220, avail_h + 28), "MODEL HACKATHON DAY 06", font=f_badge, fill=(96, 165, 250))

    out_path = FRAMES_DIR / f"frame_{idx:02d}.png"
    canvas.save(out_path, "PNG")
    return out_path


def main():
    frame_files = []
    durations = []
    for idx, (path, title, sub, dur) in enumerate(SLIDES, start=1):
        if not path.exists():
            raise FileNotFoundError(f"Missing screenshot/image: {path}")
        frame_files.append(build_frame(path, title, sub, idx))
        durations.append(dur)

    # Build ffmpeg command with smooth crossfades (xfade)
    cmd = ["ffmpeg", "-y"]
    for fp, dur in zip(frame_files, durations):
        cmd += ["-loop", "1", "-t", str(dur), "-i", str(fp)]

    fade_dur = 0.6
    filters = []
    prev = "[0:v]"
    offset = durations[0] - fade_dur
    for i in range(1, len(frame_files)):
        out_lbl = f"[v{i}]" if i < len(frame_files) - 1 else "[vout]"
        filters.append(
            f"{prev}[{i}:v]xfade=transition=fade:duration={fade_dur}:offset={offset:.2f}{out_lbl}"
        )
        prev = out_lbl
        if i < len(frame_files) - 1:
            offset += durations[i] - fade_dur

    filter_complex = ";".join(filters)
    cmd += [
        "-filter_complex", filter_complex,
        "-map", "[vout]",
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        "-r", "30",
        "-crf", "23",
        "-preset", "medium",
        "-movflags", "+faststart",
        str(OUT_MP4),
    ]

    subprocess.run(cmd, check=True)
    # Clean temporary frame PNGs
    for fp in frame_files:
        fp.unlink(missing_ok=True)
    FRAMES_DIR.rmdir()

    size_mb = OUT_MP4.stat().st_size / (1024 * 1024)
    print(f"Created demo video: {OUT_MP4} ({size_mb:.2f} MB)")


if __name__ == "__main__":
    main()

"""Generate high-resolution Architecture Diagram PNG matching the PDF 7-layer blueprint."""
from pathlib import Path
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

OUT_PATH = Path(__file__).resolve().parent.parent / "docs" / "architecture_diagram.png"
OUT_PATH.parent.mkdir(parents=True, exist_ok=True)


def draw_box(ax, x, y, w, h, title, body, edge="#3b82f6", face="#151d2e", title_color="#93c5fd"):
    box = FancyBboxPatch(
        (x, y), w, h,
        boxstyle="round,pad=0.0,rounding_size=0.015",
        linewidth=1.8, edgecolor=edge, facecolor=face, zorder=3
    )
    ax.add_patch(box)
    ax.text(x + w / 2, y + h - 0.036, title, ha="center", va="center",
            fontsize=10.5, fontweight="bold", color=title_color, zorder=4)
    ax.text(x + w / 2, y + (h - 0.052) / 2, body, ha="center", va="center",
            fontsize=8.3, color="#cbd5e1", linespacing=1.48, zorder=4)


def arrow(ax, x1, y1, x2, y2, color="#64748b", style="-|>", rad=0.0, lw=2.0, ls="-"):
    arr = FancyArrowPatch(
        (x1, y1), (x2, y2),
        connectionstyle=f"arc3,rad={rad}",
        arrowstyle=f"{style},head_length=7.5,head_width=4.5",
        linewidth=lw, linestyle=ls, color=color, zorder=5
    )
    ax.add_patch(arr)


def main():
    fig, ax = plt.subplots(figsize=(16, 9.5), dpi=180)
    fig.patch.set_facecolor("#0b0f19")
    ax.set_facecolor("#0b0f19")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")

    # Header
    ax.text(0.5, 0.945, "NorthStar Retail Analytics — AI-Powered Autonomous Data Pipeline Recovery & Reliability Platform",
            ha="center", va="center", fontsize=15.5, fontweight="bold", color="#f8fafc")
    ax.text(0.5, 0.912, "7-Layer Architecture  |  Deterministic Detection & SQL Impact  |  AI Fallback Safety  |  Human-Gated Reversible Recovery  |  Model Hackathon Day 06",
            ha="center", va="center", fontsize=9.2, color="#93a4bd")

    # Subtle outer frame for Core Pipeline Layers
    frame = FancyBboxPatch((0.025, 0.24), 0.95, 0.63,
                           boxstyle="round,pad=0.01,rounding_size=0.018",
                           linewidth=1.0, edgecolor="#243047", facecolor="#0f1524", linestyle="--", zorder=1)
    ax.add_patch(frame)
    ax.text(0.04, 0.855, "CORE RELIABILITY & RECOVERY LAYERS", fontsize=8.5, fontweight="bold", color="#64748b", va="center")

    # Row 1: Layers 1 -> 2 -> 3
    draw_box(ax, 0.045, 0.59, 0.275, 0.22,
             "1. INPUT & STAGING LAYER",
             "• data/raw/ (Immutable CSV/JSON)\n• pipeline_runs, tasks, logs, DQ\n• orders (500+), payments (494), inv (200)\n• schema_contract.json (v1.2.0)\n• SHA-256 baseline checksum guard",
             edge="#38bdf8", face="#131f33", title_color="#7dd3fc")

    draw_box(ax, 0.362, 0.59, 0.275, 0.22,
             "2. DETERMINISTIC RULES ENGINE",
             "• Mission A: Observability Engine\n• Mission B: 6 Rules (INC-01..INC-06)\n• Mission D: Python/SQL Impact & Recon\n• A6: Weighted Priority Ranking\n• A7: Schema Drift  |  A3: Watermark",
             edge="#f59e0b", face="#1d1a14", title_color="#fde68a")

    draw_box(ax, 0.680, 0.59, 0.275, 0.22,
             "3. AI DIAGNOSIS LAYER (GUARDED)",
             "• Mission C: Root-Cause Explanation\n• Scoped context (logs + metrics only)\n• Live Gemini/OpenAI (env key only)\n• Labelled Fallback / Demo Mode\n• A4: Strict Pydantic JSON Contract",
             edge="#a78bfa", face="#1c162d", title_color="#c4b5fd")

    # Arrows Row 1
    arrow(ax, 0.320, 0.70, 0.362, 0.70, color="#38bdf8")
    arrow(ax, 0.637, 0.70, 0.680, 0.70, color="#f59e0b")

    # Row 2: Layers 4 -> 5 -> 6
    draw_box(ax, 0.045, 0.30, 0.275, 0.21,
             "4. RECOVERY PLANNER & DAG",
             "• Mission E: Ordered step-by-step plans\n• A2: Pipeline DAG & Restart Point\n• Labels: SAFE_AUTO_CHECK vs\n  REQUIRES_HUMAN_APPROVAL\n• Blocks unsafe/destructive ops",
             edge="#3b82f6", face="#131c30", title_color="#93c5fd")

    draw_box(ax, 0.362, 0.30, 0.275, 0.21,
             "5. HUMAN-GATED SIMULATION",
             "• A5: Explicit Human Approval Gate\n• Mission F: 6 Reversible Simulations\n• A1: processed_batches Idempotency\n• Writes ONLY to data/recovery/\n• Raw source files NEVER modified",
             edge="#fb923c", face="#211814", title_color="#fdba74")

    draw_box(ax, 0.680, 0.30, 0.275, 0.21,
             "6. VERIFICATION & SCORECARD",
             "• Mission F: Post-Recovery Checks\n• Before vs After Metric Comparison\n• A8: Effectiveness Scorecard\n• Status: RESOLVED / PARTIAL / OPEN\n• Honest Finance hold for INC-03",
             edge="#10b981", face="#10211d", title_color="#6ee7b7")

    # Arrows Row 1 -> Row 2 (routed cleanly through gap!)
    ax.plot([0.50, 0.50, 0.182], [0.59, 0.555, 0.555], color="#f59e0b", lw=1.9, zorder=4)
    arrow(ax, 0.182, 0.558, 0.182, 0.512, color="#f59e0b")
    ax.plot([0.817, 0.817, 0.235], [0.59, 0.538, 0.538], color="#a78bfa", lw=1.7, ls="--", zorder=4)
    arrow(ax, 0.235, 0.541, 0.235, 0.512, color="#a78bfa", ls="--")
    arrow(ax, 0.320, 0.405, 0.362, 0.405, color="#3b82f6")
    arrow(ax, 0.637, 0.405, 0.680, 0.405, color="#fb923c")

    # Bottom Bar: Layer 7 (UI + FastAPI + SQLite Control Plane)
    draw_box(ax, 0.045, 0.065, 0.59, 0.14,
             "7. UI & OPERATIONAL INCIDENT CONSOLE  (FastAPI + SPA)",
             "Incident Overview  •  Observability & Log Stream  •  Deep-Dive & AI Toggle  •  Recovery Approval Gate  •  Audit Trail\n100% functional when AI service is disabled (AT-07)  |  Zero CDN dependencies  |  Interactive DAG & SVG Charts",
             edge="#38bdf8", face="#131f33", title_color="#7dd3fc")

    draw_box(ax, 0.680, 0.065, 0.275, 0.14,
             "SQLITE CONTROL & AUDIT DB",
             "processed_batches (A1)  •  watermarks (A3)\naudit_trail (A5)  •  recovery_state (A8)\nraw_checksums (SHA-256)  •  app_settings",
             edge="#10b981", face="#10211d", title_color="#6ee7b7")

    arrow(ax, 0.817, 0.300, 0.817, 0.205, color="#10b981")
    arrow(ax, 0.500, 0.300, 0.340, 0.205, color="#38bdf8")
    arrow(ax, 0.635, 0.135, 0.680, 0.135, color="#38bdf8", style="<->")

    # Safety Guard Callout Badge
    safety = FancyBboxPatch((0.025, 0.012), 0.95, 0.036,
                            boxstyle="round,pad=0.004,rounding_size=0.01",
                            linewidth=1.0, edgecolor="#ef4444", facecolor="#241317", zorder=2)
    ax.add_patch(safety)
    ax.text(0.5, 0.030,
            "SAFETY CONSTRAINTS:  No AI Direct SQL/Shell Execution   |   Deterministic Math Only   |   Local Demo Data Only   |   No Hardcoded Keys   |   Mandatory Human Sign-Off   |   Raw Inputs Immutable",
            ha="center", va="center", fontsize=8.1, fontweight="bold", color="#fca5a5", zorder=3)

    # Small legend note for dashed arrow
    ax.text(0.68, 0.546, "Advisory only (no direct exec)", fontsize=7.6, color="#c4b5fd", style="italic",
            bbox=dict(boxstyle="round,pad=0.18", facecolor="#0f1524", edgecolor="none"), zorder=6)

    plt.tight_layout(pad=0.2)
    fig.savefig(OUT_PATH, dpi=180, facecolor=fig.get_facecolor())
    plt.close(fig)
    print(f"Saved architecture diagram to {OUT_PATH} ({OUT_PATH.stat().st_size} bytes)")


if __name__ == "__main__":
    main()

import json
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

RESULTS_PATH = Path("results") / "benchmark_results.json"
ASSETS_DIR = Path("assets")


def load_benchmark_results(path: Path = RESULTS_PATH) -> dict[str, Any]:
    """Load the saved benchmark results JSON."""
    return json.loads(path.read_text(encoding="utf-8"))


def plot_tokens_by_tier(data: dict[str, Any], out_path: Path) -> None:
    """Generate grouped bar chart of Baseline vs Meko mean tokens by tier and overall."""
    summary = data["summary"]
    scopes = [
        ("Short", summary["by_tier"]["short"]),
        ("Medium", summary["by_tier"]["medium"]),
        ("Long", summary["by_tier"]["long"]),
        ("Overall", summary["overall"]),
    ]

    labels = [name for name, _ in scopes]
    baseline_means = [scope["baseline"]["mean_total_tokens"] for _, scope in scopes]
    meko_means = [scope["meko"]["mean_total_tokens"] for _, scope in scopes]
    deltas = [
        scope["paired_comparison"]["meko_vs_baseline_token_delta_pct"] for _, scope in scopes
    ]

    x = np.arange(len(labels))
    width = 0.35

    fig, ax = plt.subplots(figsize=(9.5, 5.5), dpi=150)
    bars_b = ax.bar(
        x - width / 2, baseline_means, width, label="Baseline", color="#4C78A8", edgecolor="#2F4B6E"
    )
    bars_m = ax.bar(
        x + width / 2, meko_means, width, label="Meko", color="#54A24B", edgecolor="#2E6B27"
    )

    ax.set_ylabel("Mean Total Gemini Tokens per Task")
    ax.set_title("Baseline vs. Meko Mean Token Usage by Tier & Overall (n=12 Tasks)")
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    ax.set_axisbelow(True)
    ax.legend(loc="upper left")

    max_val = max(max(baseline_means), max(meko_means))
    ax.set_ylim(0, max_val * 1.24)

    for bar in bars_b:
        h = bar.get_height()
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            h + max_val * 0.015,
            f"{h:,.0f}",
            ha="center",
            va="bottom",
            fontsize=8.5,
        )
    for bar in bars_m:
        h = bar.get_height()
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            h + max_val * 0.015,
            f"{h:,.0f}",
            ha="center",
            va="bottom",
            fontsize=8.5,
        )

    for idx, delta in enumerate(deltas):
        top = max(baseline_means[idx], meko_means[idx])
        color = "#1B7837" if delta < 0 else "#B2182B"
        sign = "+" if delta > 0 else ""
        ax.text(
            x[idx],
            top + max_val * 0.085,
            f"Delta: {sign}{delta:.2f}%",
            ha="center",
            va="bottom",
            fontsize=9.5,
            fontweight="bold",
            color=color,
        )

    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)


def plot_latency_breakdown(data: dict[str, Any], out_path: Path) -> None:
    """Compare Baseline wall-clock vs Meko stacked components and actual Meko wall-clock."""
    summary = data["summary"]
    scopes = [
        ("Short", summary["by_tier"]["short"]),
        ("Medium", summary["by_tier"]["medium"]),
        ("Long", summary["by_tier"]["long"]),
        ("Overall", summary["overall"]),
    ]

    labels = [name for name, _ in scopes]
    b_wall_s = [s["baseline"]["mean_total_wall_clock_ms"] / 1000.0 for _, s in scopes]
    m_gemini_s = [s["meko"]["mean_gemini_latency_ms"] / 1000.0 for _, s in scopes]
    m_mcp_s = [s["meko"]["mean_meko_latency_ms"] / 1000.0 for _, s in scopes]
    m_wall_s = [s["meko"]["mean_total_wall_clock_ms"] / 1000.0 for _, s in scopes]

    x = np.arange(len(labels))
    width = 0.25

    fig, ax = plt.subplots(figsize=(10.5, 6.0), dpi=150)

    bars_bw = ax.bar(
        x - width, b_wall_s, width, label="Baseline Wall-Clock (actual)", color="#4C78A8"
    )
    bars_mg = ax.bar(
        x, m_gemini_s, width, label="Meko: Gemini Latency (component)", color="#F58518"
    )
    bars_mm = ax.bar(
        x,
        m_mcp_s,
        width,
        bottom=m_gemini_s,
        label="Meko: MCP Latency (component)",
        color="#E45756",
    )
    bars_mw = ax.bar(
        x + width, m_wall_s, width, label="Meko Wall-Clock (actual end-to-end)", color="#54A24B"
    )

    ax.set_ylabel("Mean Latency per Task (seconds)")
    ax.set_title(
        "Latency Comparison: Actual End-to-End Wall-Clock vs. Measured Meko Components\n"
        "(Note: Stacked bars show measured components, not a replacement for actual wall-clock measurements)",
        fontsize=10.5,
    )
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    ax.set_axisbelow(True)
    ax.legend(loc="upper left", fontsize=8.5)

    max_val = max(max(b_wall_s), max(m_wall_s))
    ax.set_ylim(0, max_val * 1.22)

    for bar in bars_bw:
        h = bar.get_height()
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            h + max_val * 0.015,
            f"{h:.1f}s",
            ha="center",
            va="bottom",
            fontsize=8,
        )
    for idx in range(len(labels)):
        comp_sum = m_gemini_s[idx] + m_mcp_s[idx]
        ax.text(
            x[idx],
            comp_sum + max_val * 0.015,
            f"{comp_sum:.1f}s\n({m_gemini_s[idx]:.1f}+{m_mcp_s[idx]:.1f})",
            ha="center",
            va="bottom",
            fontsize=7.2,
        )
    for bar in bars_mw:
        h = bar.get_height()
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            h + max_val * 0.015,
            f"{h:.1f}s",
            ha="center",
            va="bottom",
            fontsize=8,
        )

    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)


def plot_task_token_delta(data: dict[str, Any], out_path: Path) -> None:
    """Generate horizontal diverging bar chart of token delta % for all 12 tasks."""
    results = data["results"]
    task_ids = data["metadata"]["task_ids"]

    deltas: list[float] = []
    for tid in task_ids:
        b_tok = results[tid]["baseline"]["metrics"]["total_tokens"]
        m_tok = results[tid]["meko"]["metrics"]["total_tokens"]
        deltas.append(((m_tok - b_tok) / b_tok) * 100.0)

    y = np.arange(len(task_ids))
    colors = ["#2CA02C" if d < 0 else "#D62728" for d in deltas]

    fig, ax = plt.subplots(figsize=(10.0, 6.2), dpi=150)
    bars = ax.barh(y, deltas, color=colors, edgecolor="#333333", height=0.62)

    ax.axvline(0.0, color="#222222", linewidth=1.1)
    ax.set_yticks(y)
    ax.set_yticklabels(task_ids)
    ax.invert_yaxis()
    ax.set_xlabel(
        "Token Delta (%)   [ <-- Negative: Token Savings (Meko < Baseline)  |  Positive: Token Increase (Meko > Baseline) --> ]"
    )
    ax.set_title("Per-Task Token Delta: Meko vs. Baseline Across All 12 Tasks")
    ax.grid(axis="x", linestyle="--", alpha=0.4)
    ax.set_axisbelow(True)

    min_d = min(deltas)
    max_d = max(deltas)
    ax.set_xlim(min_d - 8, max_d + 8)

    for bar, d in zip(bars, deltas):
        offset = -0.8 if d < 0 else 0.8
        ha = "right" if d < 0 else "left"
        sign = "+" if d > 0 else ""
        ax.text(
            d + offset,
            bar.get_y() + bar.get_height() / 2,
            f"{sign}{d:.2f}%",
            va="center",
            ha=ha,
            fontsize=8.5,
            fontweight="bold",
        )

    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)


def main() -> None:
    data = load_benchmark_results(RESULTS_PATH)
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)

    plot_tokens_by_tier(data, ASSETS_DIR / "tokens_by_tier.png")
    plot_latency_breakdown(data, ASSETS_DIR / "latency_breakdown.png")
    plot_task_token_delta(data, ASSETS_DIR / "task_token_delta.png")
    print("Generated all 3 charts in assets/.")


if __name__ == "__main__":
    main()

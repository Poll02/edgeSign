"""Automated Phase 4 benchmark suite for EdgeSign (3-Tier vs 2-Tier, ML-DSA-44 vs ECDSA).

Measures cold/warmup runs separately from warmed iterations across three image size
tiers (small ~50 KB, medium ~500 KB, high-res ~3-4 MB), exports raw and aggregated
CSV datasets (mean, std, p95), and generates publication-ready charts.

Usage:
    python3 benchmark/run_benchmark.py
    python3 benchmark/run_benchmark.py --runs 15
    python3 benchmark/run_benchmark.py --replot-only
"""

import argparse
import csv
import json
import os
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

os.environ.setdefault("MPLCONFIGDIR", os.path.join(tempfile.gettempdir(), "edgesign_mpl"))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import requests  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ASSETS_DIR = REPO_ROOT / "benchmark" / "assets"
DEFAULT_RESULTS_DIR = REPO_ROOT / "benchmark" / "results"
DEFAULT_EDGE_URL = os.environ.get("EDGE_URL", "http://127.0.0.1:5001").rstrip("/")
DEFAULT_CLOUD_URL = os.environ.get(
    "CLOUD_URL", "https://edgesign-cloud-256095182162.europe-west1.run.app"
).rstrip("/")

TIERS: Tuple[Tuple[str, str, str], ...] = (
    ("small", "Small (~50 KB)", "tier1_small.jpg"),
    ("medium", "Medium (~500 KB)", "tier2_medium.jpg"),
    ("highres", "High-Res (~3.4 MB)", "tier3_highres.jpg"),
)

CONFIGS: Tuple[Tuple[str, str], ...] = (
    ("3-tier", "ML-DSA-44"),
    ("3-tier", "ECDSA"),
    ("2-tier", "ML-DSA-44"),
    ("2-tier", "ECDSA"),
)

RAW_FIELDNAMES: List[str] = [
    "timestamp_utc",
    "tier",
    "tier_label",
    "architecture",
    "algorithm",
    "run_type",
    "iteration",
    "orig_bytes",
    "redacted_bytes",
    "upstream_bytes",
    "bandwidth_saved_pct",
    "signature_bytes",
    "faces_blurred",
    "client_e2e_ms",
    "cv_ms",
    "sign_ms",
    "total_edge_ms",
    "edge_to_cloud_ms",
    "verify_ms",
    "firebase_ms",
    "total_cloud_ms",
    "network_ms",
]

NUMERIC_SUMMARY_METRICS: Tuple[str, ...] = (
    "orig_bytes",
    "redacted_bytes",
    "upstream_bytes",
    "bandwidth_saved_pct",
    "signature_bytes",
    "faces_blurred",
    "client_e2e_ms",
    "cv_ms",
    "sign_ms",
    "total_edge_ms",
    "edge_to_cloud_ms",
    "verify_ms",
    "firebase_ms",
    "total_cloud_ms",
    "network_ms",
)


def load_tier_images(assets_dir: Path) -> List[Dict[str, Any]]:
    """Load all 3 calibrated tier JPEGs into memory."""
    loaded = []
    for tier_key, tier_label, filename in TIERS:
        path = assets_dir / filename
        if not path.is_file():
            raise FileNotFoundError(f"Missing tier image: {path}")
        loaded.append(
            {
                "tier": tier_key,
                "tier_label": tier_label,
                "filename": filename,
                "bytes": path.read_bytes(),
            }
        )
    return loaded


def run_single_3tier(
    session: requests.Session,
    edge_url: str,
    tier_info: Dict[str, Any],
    algorithm: str,
    run_type: str,
    iteration: int,
    uid: str,
    timeout_sec: int,
) -> Dict[str, Any]:
    """Execute one 3-Tier pipeline request (Client -> Edge -> Cloud -> Edge -> Client)."""
    t0 = time.perf_counter()
    resp = session.post(
        f"{edge_url}/process",
        files={"image": (tier_info["filename"], tier_info["bytes"], "image/jpeg")},
        data={
            "uid": uid,
            "algorithm": algorithm,
            "forward_to_cloud": "true",
            "metadata": json.dumps({"pitch": 11.4, "yaw": -2.8}),
        },
        timeout=timeout_sec,
    )
    client_e2e_ms = round((time.perf_counter() - t0) * 1000, 3)
    if resp.status_code != 200:
        raise RuntimeError(
            f"3-Tier {tier_info['tier']} {algorithm} failed ({resp.status_code}): {resp.text}"
        )

    body = resp.json()
    m = body["metrics"]
    cm = m.get("cloud_metrics") or {}
    total_cloud_ms = float(cm.get("total_cloud_ms", 0.0))
    total_edge_ms = float(m.get("total_edge_ms", 0.0))
    cv_ms = float(m.get("cv_ms", 0.0))
    sign_ms = float(m.get("sign_ms", 0.0))
    verify_ms = float(cm.get("verify_ms", 0.0))
    firebase_ms = float(cm.get("firebase_ms", 0.0))
    network_ms = round(max(0.0, client_e2e_ms - (cv_ms + sign_ms + verify_ms + firebase_ms)), 3)

    return {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "tier": tier_info["tier"],
        "tier_label": tier_info["tier_label"],
        "architecture": "3-tier",
        "algorithm": algorithm,
        "run_type": run_type,
        "iteration": iteration,
        "orig_bytes": int(m["orig_bytes"]),
        "redacted_bytes": int(m["redacted_bytes"]),
        "upstream_bytes": int(m["redacted_bytes"]),
        "bandwidth_saved_pct": float(m["bandwidth_saved_pct"]),
        "signature_bytes": int(m["signature_bytes"]),
        "faces_blurred": int(body["manifest"]["redaction"]["faces_blurred"]),
        "client_e2e_ms": client_e2e_ms,
        "cv_ms": cv_ms,
        "sign_ms": sign_ms,
        "total_edge_ms": total_edge_ms,
        "edge_to_cloud_ms": float(m.get("edge_to_cloud_ms", 0.0)),
        "verify_ms": verify_ms,
        "firebase_ms": firebase_ms,
        "total_cloud_ms": total_cloud_ms,
        "network_ms": network_ms,
    }


def run_single_2tier(
    session: requests.Session,
    cloud_url: str,
    tier_info: Dict[str, Any],
    algorithm: str,
    run_type: str,
    iteration: int,
    uid: str,
    timeout_sec: int,
) -> Dict[str, Any]:
    """Execute one 2-Tier baseline request (Client -> Cloud /process-direct -> Client)."""
    t0 = time.perf_counter()
    resp = session.post(
        f"{cloud_url}/process-direct",
        files={"image": (tier_info["filename"], tier_info["bytes"], "image/jpeg")},
        data={
            "uid": uid,
            "algorithm": algorithm,
            "metadata": json.dumps({"pitch": 11.4, "yaw": -2.8}),
        },
        timeout=timeout_sec,
    )
    client_e2e_ms = round((time.perf_counter() - t0) * 1000, 3)
    if resp.status_code != 200:
        raise RuntimeError(
            f"2-Tier {tier_info['tier']} {algorithm} failed ({resp.status_code}): {resp.text}"
        )

    body = resp.json()
    m = body["metrics"]
    cv_ms = float(m.get("cv_ms", 0.0))
    sign_ms = float(m.get("sign_ms", 0.0))
    firebase_ms = float(m.get("firebase_ms", 0.0))
    total_cloud_ms = float(m.get("total_cloud_ms", 0.0))
    network_ms = round(max(0.0, client_e2e_ms - (cv_ms + sign_ms + firebase_ms)), 3)

    return {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "tier": tier_info["tier"],
        "tier_label": tier_info["tier_label"],
        "architecture": "2-tier",
        "algorithm": algorithm,
        "run_type": run_type,
        "iteration": iteration,
        "orig_bytes": int(m["orig_bytes"]),
        "redacted_bytes": int(m["redacted_bytes"]),
        "upstream_bytes": int(m["orig_bytes"]),
        "bandwidth_saved_pct": 0.0,
        "signature_bytes": int(m["signature_bytes"]),
        "faces_blurred": int(body["manifest"]["redaction"]["faces_blurred"]),
        "client_e2e_ms": client_e2e_ms,
        "cv_ms": cv_ms,
        "sign_ms": sign_ms,
        "total_edge_ms": 0.0,
        "edge_to_cloud_ms": 0.0,
        "verify_ms": 0.0,
        "firebase_ms": firebase_ms,
        "total_cloud_ms": total_cloud_ms,
        "network_ms": network_ms,
    }


def write_csv(path: Path, fieldnames: List[str], rows: List[Dict[str, Any]]) -> None:
    """Write rows to CSV creating parent directories if needed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def read_raw_csv(path: Path) -> List[Dict[str, Any]]:
    """Load raw benchmark CSV and cast numeric fields."""
    rows: List[Dict[str, Any]] = []
    with path.open("r", newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            parsed = dict(row)
            parsed["iteration"] = int(row["iteration"])
            for col in NUMERIC_SUMMARY_METRICS:
                parsed[col] = float(row[col])
            rows.append(parsed)
    return rows


def compute_summary_stats(raw_rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Compute mean, std, p95, min, max over warm runs for every (tier, arch, algorithm)."""
    warm_rows = [r for r in raw_rows if r["run_type"] == "warm"]
    summary_rows: List[Dict[str, Any]] = []

    for tier_key, tier_label, _ in TIERS:
        for arch, alg in CONFIGS:
            group = [
                r
                for r in warm_rows
                if r["tier"] == tier_key and r["architecture"] == arch and r["algorithm"] == alg
            ]
            if not group:
                continue
            entry: Dict[str, Any] = {
                "tier": tier_key,
                "tier_label": tier_label,
                "architecture": arch,
                "algorithm": alg,
                "n_warm": len(group),
            }
            for metric in NUMERIC_SUMMARY_METRICS:
                vals = np.array([float(r[metric]) for r in group], dtype=float)
                entry[f"{metric}_mean"] = round(float(np.mean(vals)), 3)
                entry[f"{metric}_std"] = round(float(np.std(vals, ddof=1)) if len(vals) > 1 else 0.0, 3)
                entry[f"{metric}_p95"] = round(float(np.percentile(vals, 95)), 3)
                entry[f"{metric}_min"] = round(float(np.min(vals)), 3)
                entry[f"{metric}_max"] = round(float(np.max(vals)), 3)
            summary_rows.append(entry)
    return summary_rows


def _summary_lookup(summary_rows: List[Dict[str, Any]]) -> Dict[Tuple[str, str, str], Dict[str, Any]]:
    return {(r["tier"], r["architecture"], r["algorithm"]): r for r in summary_rows}


def plot_latency_breakdown(summary_rows: List[Dict[str, Any]], out_path: Path) -> None:
    """Plot stacked latency breakdown (mean) with total E2E std error bars."""
    lookup = _summary_lookup(summary_rows)
    tier_keys = [t[0] for t in TIERS]
    tier_labels = [t[1] for t in TIERS]
    config_labels = [f"{a.upper()}\n{g}" for a, g in CONFIGS]

    components = [
        ("cv_ms_mean", "CV Redaction", "#4C78A8"),
        ("sign_ms_mean", "Signing", "#F58518"),
        ("verify_ms_mean", "Cloud Verify", "#E45756"),
        ("firebase_ms_mean", "Firebase Storage+RTDB", "#72B7B2"),
        ("network_ms_mean", "Network / Transfer", "#B279A2"),
    ]

    fig, axes = plt.subplots(1, 3, figsize=(15, 5.4), sharey=True)
    x = np.arange(len(CONFIGS))
    bar_width = 0.58

    for idx, (tkey, tlabel) in enumerate(zip(tier_keys, tier_labels)):
        ax = axes[idx]
        bottoms = np.zeros(len(CONFIGS))
        for col, label, color in components:
            vals = np.array([lookup[(tkey, a, g)][col] for a, g in CONFIGS])
            ax.bar(x, vals, width=bar_width, bottom=bottoms, label=label, color=color)
            bottoms += vals

        totals = np.array([lookup[(tkey, a, g)]["client_e2e_ms_mean"] for a, g in CONFIGS])
        stds = np.array([lookup[(tkey, a, g)]["client_e2e_ms_std"] for a, g in CONFIGS])
        ax.errorbar(
            x,
            totals,
            yerr=stds,
            fmt="none",
            ecolor="#222222",
            elinewidth=1.2,
            capsize=4,
            zorder=5,
        )
        for xi, tot, sd in zip(x, totals, stds):
            ax.text(
                xi,
                tot + sd + 35,
                f"{tot:.0f} ms",
                ha="center",
                va="bottom",
                fontsize=8.5,
                fontweight="bold",
            )

        ax.set_title(tlabel, fontsize=11, fontweight="bold")
        ax.set_xticks(x)
        ax.set_xticklabels(config_labels, fontsize=8.5)
        ax.grid(axis="y", linestyle="--", alpha=0.35)
        ax.set_axisbelow(True)

    axes[0].set_ylabel("End-to-End Latency (ms, warm mean ± std)", fontsize=10)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(
        handles,
        labels,
        loc="upper center",
        bbox_to_anchor=(0.5, 0.99),
        ncol=5,
        frameon=False,
        fontsize=9,
    )
    fig.suptitle(
        "EdgeSign End-to-End Latency Breakdown (Warm Runs)",
        fontsize=13,
        fontweight="bold",
        y=1.05,
    )
    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300, bbox_inches="tight")
    plt.close(fig)


def plot_bandwidth_savings(summary_rows: List[Dict[str, Any]], out_path: Path) -> None:
    """Plot upstream payload comparison (2-Tier raw vs 3-Tier redacted) across tiers."""
    lookup = _summary_lookup(summary_rows)
    tier_keys = [t[0] for t in TIERS]
    tier_labels = [t[1] for t in TIERS]

    raw_kb = [lookup[(k, "2-tier", "ML-DSA-44")]["upstream_bytes_mean"] / 1024.0 for k in tier_keys]
    redacted_kb = [
        lookup[(k, "3-tier", "ML-DSA-44")]["upstream_bytes_mean"] / 1024.0 for k in tier_keys
    ]
    saved_pct = [lookup[(k, "3-tier", "ML-DSA-44")]["bandwidth_saved_pct_mean"] for k in tier_keys]

    x = np.arange(len(tier_keys))
    width = 0.34

    fig, ax = plt.subplots(figsize=(8.8, 5.0))
    bars_raw = ax.bar(
        x - width / 2, raw_kb, width, label="2-Tier (Raw Upload to Cloud)", color="#E45756"
    )
    bars_red = ax.bar(
        x + width / 2,
        redacted_kb,
        width,
        label="3-Tier (Edge-Redacted Upload)",
        color="#4C78A8",
    )

    ax.set_yscale("log")
    ax.set_ylim(10, max(raw_kb) * 2.8)
    ax.set_xticks(x)
    ax.set_xticklabels(tier_labels, fontsize=10)
    ax.set_ylabel("Upstream Image Payload (KB, log scale)", fontsize=10)
    ax.set_title(
        "Upstream Bandwidth Reduction: 3-Tier Edge Redaction vs. 2-Tier Raw Upload",
        fontsize=11.5,
        fontweight="bold",
    )
    ax.grid(axis="y", which="both", linestyle="--", alpha=0.35)
    ax.set_axisbelow(True)
    ax.legend(frameon=False, fontsize=9.5, loc="upper left")

    for b in bars_raw:
        h = b.get_height()
        ax.text(
            b.get_x() + b.get_width() / 2,
            h * 1.12,
            f"{h:.1f} KB",
            ha="center",
            va="bottom",
            fontsize=8.5,
        )

    for b, pct in zip(bars_red, saved_pct):
        h = b.get_height()
        ax.text(
            b.get_x() + b.get_width() / 2,
            h * 1.12,
            f"{h:.1f} KB\n(-{pct:.1f}%)",
            ha="center",
            va="bottom",
            fontsize=8.5,
            fontweight="bold",
            color="#1F4E79",
        )

    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300, bbox_inches="tight")
    plt.close(fig)


def plot_pqc_overhead(summary_rows: List[Dict[str, Any]], out_path: Path) -> None:
    """Plot ML-DSA-44 vs ECDSA signing/verification time and signature size."""
    lookup = _summary_lookup(summary_rows)
    tier_keys = [t[0] for t in TIERS]
    tier_labels = ["Small", "Medium", "High-Res"]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.2, 4.8))

    x = np.arange(len(tier_keys))
    w = 0.25

    sign_mldsa = [lookup[(k, "3-tier", "ML-DSA-44")]["sign_ms_mean"] for k in tier_keys]
    sign_mldsa_std = [lookup[(k, "3-tier", "ML-DSA-44")]["sign_ms_std"] for k in tier_keys]
    verify_mldsa = [lookup[(k, "3-tier", "ML-DSA-44")]["verify_ms_mean"] for k in tier_keys]
    verify_mldsa_std = [lookup[(k, "3-tier", "ML-DSA-44")]["verify_ms_std"] for k in tier_keys]
    sign_ecdsa = [lookup[(k, "3-tier", "ECDSA")]["sign_ms_mean"] for k in tier_keys]
    verify_ecdsa = [lookup[(k, "3-tier", "ECDSA")]["verify_ms_mean"] for k in tier_keys]

    bars_sign = ax1.bar(
        x - w, sign_mldsa, w, yerr=sign_mldsa_std, capsize=3, label="ML-DSA-44 Sign (Edge)", color="#F58518"
    )
    bars_ver = ax1.bar(
        x, verify_mldsa, w, yerr=verify_mldsa_std, capsize=3, label="ML-DSA-44 Verify (Cloud)", color="#E45756"
    )
    bars_ecdsa = ax1.bar(
        x + w,
        [s + v for s, v in zip(sign_ecdsa, verify_ecdsa)],
        w,
        label="ECDSA Sign+Verify",
        color="#72B7B2",
    )

    for xi, sm, sm_sd, vm, vm_sd, se, ve in zip(
        x, sign_mldsa, sign_mldsa_std, verify_mldsa, verify_mldsa_std, sign_ecdsa, verify_ecdsa
    ):
        ax1.text(xi - w, sm + sm_sd + 1.2, f"{sm:.1f} ms", ha="center", va="bottom", fontsize=8)
        ax1.text(xi, vm + vm_sd + 1.2, f"{vm:.1f} ms", ha="center", va="bottom", fontsize=8)
        ax1.text(xi + w, se + ve + 1.2, f"{se+ve:.2f} ms", ha="center", va="bottom", fontsize=8)

    max_top = max(s + sd for s, sd in zip(sign_mldsa, sign_mldsa_std))
    ax1.set_ylim(0, max_top * 1.32)
    ax1.set_xticks(x)
    ax1.set_xticklabels(tier_labels, fontsize=9.5)
    ax1.set_ylabel("Cryptographic Latency (ms, warm mean ± std)", fontsize=9.5)
    ax1.set_title(
        "Crypto Time: ML-DSA-44 (dilithium-py) vs. ECDSA P-256",
        fontsize=10.5,
        fontweight="bold",
    )
    ax1.legend(frameon=False, fontsize=8.5, loc="upper right")
    ax1.grid(axis="y", linestyle="--", alpha=0.35)
    ax1.set_axisbelow(True)
    ax1.set_xlabel(
        "Note: dilithium-py is pure Python (~26–32 ms Edge sign vs <1 ms in C/liboqs)",
        fontsize=8,
        color="#555555",
        labelpad=8,
    )

    sig_mldsa = np.mean([lookup[(k, "3-tier", "ML-DSA-44")]["signature_bytes_mean"] for k in tier_keys])
    sig_ecdsa = np.mean([lookup[(k, "3-tier", "ECDSA")]["signature_bytes_mean"] for k in tier_keys])
    algs = ["ECDSA P-256", "ML-DSA-44 (FIPS 204)"]
    sig_sizes = [sig_ecdsa, sig_mldsa]
    bars = ax2.bar(algs, sig_sizes, width=0.45, color=["#72B7B2", "#F58518"])
    for b, sz in zip(bars, sig_sizes):
        ax2.text(
            b.get_x() + b.get_width() / 2,
            sz + 60,
            f"{int(round(sz)):,} B",
            ha="center",
            va="bottom",
            fontsize=9.5,
            fontweight="bold",
        )
    ax2.set_ylim(0, max(sig_sizes) * 1.18)
    ax2.set_ylabel("Signature Size (bytes)", fontsize=9.5)
    ax2.set_title("Signature Footprint Comparison", fontsize=10.5, fontweight="bold")
    ax2.grid(axis="y", linestyle="--", alpha=0.35)
    ax2.set_axisbelow(True)

    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300, bbox_inches="tight")
    plt.close(fig)


def execute_benchmark(
    edge_url: str,
    cloud_url: str,
    assets_dir: Path,
    results_dir: Path,
    warm_runs: int,
    uid: str,
    timeout_sec: int,
    pause_sec: float,
) -> List[Dict[str, Any]]:
    """Run cold/warmup probe followed by interleaved warm benchmark iterations."""
    tiers = load_tier_images(assets_dir)
    small_tier = tiers[0]
    raw_rows: List[Dict[str, Any]] = []

    with requests.Session() as session:
        # 1. Cold-start / warmup probes (captured separately before warm runs)
        print("[Phase 1/2] Running cold/warmup probes...")
        for arch, alg in CONFIGS:
            runner = run_single_3tier if arch == "3-tier" else run_single_2tier
            base_url = edge_url if arch == "3-tier" else cloud_url
            row = runner(session, base_url, small_tier, alg, "cold_or_warmup", 0, uid, timeout_sec)
            raw_rows.append(row)
            print(
                f"  warmup {arch:6s} {alg:9s} {small_tier['tier']:7s}: "
                f"e2e={row['client_e2e_ms']:.1f}ms (cv={row['cv_ms']:.1f}, sign={row['sign_ms']:.1f})"
            )
            time.sleep(pause_sec)

        # 2. Warmed iterations interleaved across iterations to minimize temporal drift
        total_warm = warm_runs * len(tiers) * len(CONFIGS)
        print(f"[Phase 2/2] Running {warm_runs} warm iterations x {len(tiers)*len(CONFIGS)} configs ({total_warm} runs)...")
        completed = 0
        for iteration in range(1, warm_runs + 1):
            for tier_info in tiers:
                for arch, alg in CONFIGS:
                    runner = run_single_3tier if arch == "3-tier" else run_single_2tier
                    base_url = edge_url if arch == "3-tier" else cloud_url
                    row = runner(session, base_url, tier_info, alg, "warm", iteration, uid, timeout_sec)
                    raw_rows.append(row)
                    completed += 1
                    print(
                        f"  [{completed:3d}/{total_warm}] iter={iteration:2d} {tier_info['tier']:7s} "
                        f"{arch:6s} {alg:9s} e2e={row['client_e2e_ms']:7.1f}ms "
                        f"saved={row['bandwidth_saved_pct']:5.1f}%"
                    )
                    if pause_sec > 0:
                        time.sleep(pause_sec)

    write_csv(results_dir / "raw_runs.csv", RAW_FIELDNAMES, raw_rows)
    return raw_rows


def summarize_and_plot(raw_rows: List[Dict[str, Any]], results_dir: Path) -> List[Dict[str, Any]]:
    """Compute summary CSV and generate all publication-ready charts."""
    summary_rows = compute_summary_stats(raw_rows)
    if not summary_rows:
        raise RuntimeError("No warm rows available to summarize")

    summary_fieldnames = list(summary_rows[0].keys())
    write_csv(results_dir / "summary_stats.csv", summary_fieldnames, summary_rows)

    charts_dir = results_dir / "charts"
    plot_latency_breakdown(summary_rows, charts_dir / "latency_breakdown.png")
    plot_bandwidth_savings(summary_rows, charts_dir / "bandwidth_savings.png")
    plot_pqc_overhead(summary_rows, charts_dir / "pqc_overhead.png")
    return summary_rows


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="EdgeSign Phase 4 Benchmark Runner")
    parser.add_argument("--edge-url", default=DEFAULT_EDGE_URL)
    parser.add_argument("--cloud-url", default=DEFAULT_CLOUD_URL)
    parser.add_argument("--assets-dir", type=Path, default=DEFAULT_ASSETS_DIR)
    parser.add_argument("--results-dir", type=Path, default=DEFAULT_RESULTS_DIR)
    parser.add_argument("--runs", type=int, default=15, help="Warm iterations per config (default: 15)")
    parser.add_argument("--uid", default="benchmark-phase4")
    parser.add_argument("--timeout", type=int, default=60)
    parser.add_argument("--pause", type=float, default=0.05)
    parser.add_argument(
        "--replot-only",
        action="store_true",
        help="Regenerate summary_stats.csv and charts from existing raw_runs.csv",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    raw_csv_path = args.results_dir / "raw_runs.csv"
    if args.replot_only:
        raw_rows = read_raw_csv(raw_csv_path)
    else:
        raw_rows = execute_benchmark(
            edge_url=args.edge_url.rstrip("/"),
            cloud_url=args.cloud_url.rstrip("/"),
            assets_dir=args.assets_dir,
            results_dir=args.results_dir,
            warm_runs=args.runs,
            uid=args.uid,
            timeout_sec=args.timeout,
            pause_sec=args.pause,
        )

    summary_rows = summarize_and_plot(raw_rows, args.results_dir)
    print("\n=== Warm Summary (mean / std / p95 client_e2e_ms) ===")
    for row in summary_rows:
        print(
            f"{row['tier']:7s} | {row['architecture']:6s} | {row['algorithm']:9s} | "
            f"e2e={row['client_e2e_ms_mean']:7.1f} ± {row['client_e2e_ms_std']:5.1f} ms "
            f"(p95={row['client_e2e_ms_p95']:7.1f}) | "
            f"up={row['upstream_bytes_mean']/1024:7.1f} KB "
            f"(saved={row['bandwidth_saved_pct_mean']:5.1f}%)"
        )
    print(f"\nSaved outputs in: {args.results_dir}")


if __name__ == "__main__":
    main()

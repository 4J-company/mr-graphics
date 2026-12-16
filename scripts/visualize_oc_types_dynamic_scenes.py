#!/usr/bin/env python3
"""
Plots for bench_oc_types_dynamic_scenes.py.

One PNG per scene, two subplots, one line per occlusion variant.
X is seconds inside the measure window. A slower variant has fewer points
and a coarser line over the same interval.

  ./scripts/visualize_oc_types_dynamic_scenes.py --run bench_results/dynamic_oc/<stamp>
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

VARIANT_ORDER = (
    "None",
    "hiz",
    "msoc",
    "msoc_hiz_coarse",
    "msoc_adaptive",
    "msoc_adaptive_coarse",
)
COLORS = {
    "None": "#4d4d4d",
    "hiz": "#1f77b4",
    "msoc": "#ff7f0e",
    "msoc_hiz_coarse": "#2ca02c",
    "msoc_adaptive": "#d62728",
    "msoc_adaptive_coarse": "#9467bd",
}


def load_jsonl(path: Path) -> list[dict]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


_RUN_SUFFIX = re.compile(r"__r\d+$")


def split_stem(stem: str, variants: set[str]) -> tuple[str, str] | None:
    stem = _RUN_SUFFIX.sub("", stem)
    for name in sorted(variants, key=len, reverse=True):
        suffix = f"__{name}"
        if stem.endswith(suffix):
            return stem[: -len(suffix)], name
    return None


def mean(xs: list[float]) -> float:
    return sum(xs) / len(xs) if xs else float("nan")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--run", type=Path, required=True, help="Directory with manifest.json and frames/")
    p.add_argument("--out-dir", type=Path, default=None, help="Plot directory (default: <run>/plots)")
    args = p.parse_args()

    run_dir = args.run.resolve()
    manifest_path = run_dir / "manifest.json"
    if not manifest_path.is_file():
        print(f"Error: no {manifest_path}", file=sys.stderr)
        return 1
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    warmup = float(manifest["warmup_seconds"])
    measure = float(manifest["measure_seconds"])
    variant_names = list(manifest.get("variants") or VARIANT_ORDER)
    known = set(variant_names)

    frames_dir = run_dir / "frames"
    grouped: dict[str, dict[str, list[list[dict]]]] = {}
    for path in sorted(frames_dir.glob("*.jsonl")):
        parsed = split_stem(path.stem, known)
        if parsed is None:
            print(f"skip {path.name}: unknown variant suffix", file=sys.stderr)
            continue
        scene, variant = parsed
        grouped.setdefault(scene, {}).setdefault(variant, []).append(load_jsonl(path))

    if not grouped:
        print(f"Error: no frame logs in {frames_dir}", file=sys.stderr)
        return 1

    out_dir = args.out_dir.resolve() if args.out_dir is not None else run_dir / "plots"
    out_dir.mkdir(parents=True, exist_ok=True)
    order = [name for name in VARIANT_ORDER if name in known]
    order += [name for name in variant_names if name not in order]

    for scene, by_variant in grouped.items():
        fig, axes = plt.subplots(2, 1, figsize=(12, 8), sharex=True)
        acc_means: list[str] = []
        time_means: list[str] = []
        for name in order:
            runs = by_variant.get(name)
            if not runs:
                print(f"{scene}: missing {name}", file=sys.stderr)
                continue
            color = COLORS.get(name, None)
            run_acc: list[float] = []
            run_gpu: list[float] = []
            labeled = False
            line_alpha = 0.45 if len(runs) > 1 else 1.0
            for rows in runs:
                window = [r for r in rows if warmup <= float(r["t_sec"]) < warmup + measure]
                if not window:
                    print(f"{scene} {name}: no measured samples", file=sys.stderr)
                    continue
                xs = [float(r["t_sec"]) - warmup for r in window]
                acc = [float(r["occlusion_culling_accuracy"]) for r in window]
                gpu = [float(r["gpu_rendering_time_ms"]) for r in window]
                axes[0].plot(
                    xs, acc, label=name if not labeled else None,
                    color=color, linewidth=1.2, alpha=line_alpha,
                )
                axes[1].plot(
                    xs, gpu, label=name if not labeled else None,
                    color=color, linewidth=1.2, alpha=line_alpha,
                )
                labeled = True
                run_acc.append(mean(acc))
                run_gpu.append(mean(gpu))
            if not run_acc:
                continue
            acc_means.append(f"{name}={mean(run_acc):.3f}")
            time_means.append(f"{name}={mean(run_gpu):.2f}")

        axes[0].set_ylabel("occlusion_culling_accuracy")
        axes[1].set_ylabel("gpu_rendering_time_ms")
        axes[1].set_xlabel("seconds in measure window (warmup excluded)")
        axes[0].set_title("accuracy\n" + "  ".join(acc_means), fontsize=9)
        axes[1].set_title("frame time (ms)\n" + "  ".join(time_means), fontsize=9)
        axes[0].grid(True, alpha=0.3)
        axes[1].grid(True, alpha=0.3)
        axes[0].legend(loc="best", fontsize=8)
        fig.suptitle(scene)
        fig.tight_layout()
        dest = out_dir / f"{scene}.png"
        fig.savefig(dest, dpi=120)
        plt.close(fig)
        print(dest)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

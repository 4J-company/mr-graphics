#!/usr/bin/env python3
"""
Plots for bench_oc_types_dynamic_scenes.py.

One PNG per scene, plus bar charts: render_speedup.png, accuracy.png,
accuracy_with_worst.png, and cull_time.png.
X is seconds inside the measure window. A slower variant has fewer points
and a coarser line over the same interval.

--preset=accuracy uses the accuracy frames (gbuffer read included in the time).
--preset=perf uses the perf frames and skips the accuracy subplot.
With no --preset, a run that contains both presets produces one combined
figure: accuracy from the accuracy preset, frame time and speedup from perf.
A run with only one preset is plotted as that preset.

  ./scripts/visualize_oc_types_dynamic_scenes.py --run bench_results/dynamic_oc/<stamp>
  ./scripts/visualize_oc_types_dynamic_scenes.py --run bench_results/dynamic_oc/<stamp> --preset=perf
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.patheffects as pe
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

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
SPEEDUP_METHODS = (
    "hiz",
    "msoc",
    "msoc_hiz_coarse",
    "msoc_adaptive",
    "msoc_adaptive_coarse",
)
DISPLAY_NAMES = {
    "hiz": "HiZ",
    "msoc": "MOC",
    "msoc_hiz_coarse": "MOC+coarse",
    "msoc_adaptive": "MOC+adaptive",
    "msoc_adaptive_coarse": "MOC+adaptive+coarse",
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


def short_scene(name: str) -> str:
    if "_" in name:
        prefix, suffix = name.split("_", 1)
        return f"{prefix}\n{suffix[:6]}"
    return name


def format_ms(value: float) -> str:
    if value >= 100:
        return f"{value:.0f} мс"
    return f"{value:.2f} мс"


def plot_render_speedup(
    out_path: Path,
    scenes: list[str],
    gpu_ms: dict[str, dict[str, float]],
    title_note: str | None = None,
) -> None:
    """Bar chart of t(None) / t(method). gpu_ms is scene -> variant -> mean frame time."""
    methods = [m for m in SPEEDUP_METHODS if any(m in gpu_ms.get(s, {}) for s in scenes)]
    baseline = []
    values: dict[str, list[float]] = {m: [] for m in methods}
    kept: list[str] = []
    for scene in scenes:
        by_var = gpu_ms.get(scene, {})
        t_none = by_var.get("None")
        if t_none is None or not t_none > 0:
            print(f"{scene}: skip speedup, no None frame time", file=sys.stderr)
            continue
        kept.append(scene)
        baseline.append(t_none)
        for method in methods:
            t_m = by_var.get(method)
            values[method].append(t_none / t_m if t_m is not None and t_m > 0 else float("nan"))
    if not kept or not methods:
        print("skip render_speedup.png: nothing to plot", file=sys.stderr)
        return

    winners = []
    for si in range(len(kept)):
        best_m = methods[0]
        best_v = values[best_m][si]
        for method in methods[1:]:
            v = values[method][si]
            if v == v and (best_v != best_v or v > best_v):
                best_m, best_v = method, v
        winners.append(best_m)

    x = list(range(len(kept)))
    width = 0.8 / len(methods)
    fig, ax = plt.subplots(figsize=(12, 6.5))
    for i, method in enumerate(methods):
        offset = (i - (len(methods) - 1) / 2) * width
        edgecolors = ["#333333" if winners[si] == method else "none" for si in range(len(kept))]
        linewidths = [1.2 if winners[si] == method else 0.0 for si in range(len(kept))]
        ax.bar(
            [xi + offset for xi in x],
            values[method],
            width,
            label=DISPLAY_NAMES.get(method, method),
            color=COLORS.get(method),
            edgecolor=edgecolors,
            linewidth=linewidths,
            zorder=3,
        )
    ax.axhline(1.0, color="gray", linestyle="--", linewidth=1)
    ax.set_xticks(x)
    ax.set_xticklabels(
        [f"{short_scene(scene)}\nNone:\n{format_ms(t_none)}" for scene, t_none in zip(kept, baseline)],
        fontsize=12,
    )
    ax.set_ylim(bottom=0)
    ax.set_ylabel("ускорение = t(None) / t(метод)", fontsize=16)
    title = "Ускорение времени отрисовки относительно\nотсутствия отсечения (None)"
    if title_note:
        title = f"{title}\n{title_note}"
    ax.set_title(title, fontsize=16)
    ax.tick_params(axis="y", labelsize=12)
    ax.legend(loc="upper right", fontsize=11)
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(out_path, dpi=180, bbox_inches="tight")
    plt.close(fig)
    print(out_path)


def plot_grouped_bars(
    out_path: Path,
    title: str,
    ylabel: str,
    scenes: list[str],
    methods: list[str],
    by_scene: dict[str, dict[str, float]],
    *,
    higher_is_better: bool,
    highlight_best: bool = True,
    ylim: tuple[float, float] | None = None,
    legend_location: str = "upper right",
    scene_hrefs: dict[str, float] | None = None,
    title_note: str | None = None,
) -> None:
    """Grouped bars. by_scene is scene -> variant -> value. None is not a bar."""
    methods = [m for m in methods if any(m in by_scene.get(s, {}) for s in scenes)]
    kept: list[str] = []
    values: dict[str, list[float]] = {m: [] for m in methods}
    for scene in scenes:
        by_var = by_scene.get(scene, {})
        if not any(m in by_var for m in methods):
            continue
        kept.append(scene)
        for method in methods:
            values[method].append(by_var.get(method, float("nan")))
    if not kept or not methods:
        print(f"skip {out_path.name}: nothing to plot", file=sys.stderr)
        return

    winners: list[str] | None = None
    if highlight_best:
        winners = []
        for si in range(len(kept)):
            best_m = methods[0]
            best_v = values[best_m][si]
            for method in methods[1:]:
                v = values[method][si]
                if v != v:
                    continue
                if best_v != best_v or (v > best_v if higher_is_better else v < best_v):
                    best_m, best_v = method, v
            winners.append(best_m)

    x = list(range(len(kept)))
    width = 0.8 / len(methods)
    fig, ax = plt.subplots(figsize=(12, 6.5))
    for i, method in enumerate(methods):
        offset = (i - (len(methods) - 1) / 2) * width
        if winners is None:
            edgecolors: str | list[str] = "none"
            linewidths: float | list[float] = 0.0
        else:
            edgecolors = ["#333333" if winners[si] == method else "none" for si in range(len(kept))]
            linewidths = [1.2 if winners[si] == method else 0.0 for si in range(len(kept))]
        ax.bar(
            [xi + offset for xi in x],
            values[method],
            width,
            label=DISPLAY_NAMES.get(method, method),
            color=COLORS.get(method),
            edgecolor=edgecolors,
            linewidth=linewidths,
            zorder=3,
        )
    if scene_hrefs is not None:
        half = 0.42
        for si, scene in enumerate(kept):
            y = scene_hrefs.get(scene, float("nan"))
            if y != y:
                continue
            ax.hlines(y, si - half, si + half, colors="black", linewidth=4.5, zorder=5)
            ax.hlines(y, si - half, si + half, colors="white", linewidth=2.2, zorder=6)
        legend_worst = Line2D(
            [0], [0], color="white", linewidth=2.2,
            label="худшая (на экране / в пирамиде)",
            path_effects=[pe.Stroke(linewidth=4.5, foreground="black"), pe.Normal()],
        )
    else:
        legend_worst = None
    ax.set_xticks(x)
    ax.set_xticklabels([short_scene(scene) for scene in kept], fontsize=12)
    if ylim is not None:
        ax.set_ylim(*ylim)
    else:
        ax.set_ylim(bottom=0)
    ax.set_ylabel(ylabel, fontsize=16)
    if title_note:
        title = f"{title}\n{title_note}"
    ax.set_title(title, fontsize=16)
    ax.tick_params(axis="y", labelsize=12)
    handles, labels_leg = ax.get_legend_handles_labels()
    if legend_worst is not None:
        handles = [legend_worst, *handles]
        labels_leg = [legend_worst.get_label(), *labels_leg]
    ax.legend(handles, labels_leg, loc=legend_location, fontsize=11)
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(out_path, dpi=180, bbox_inches="tight")
    plt.close(fig)
    print(out_path)


def means_by_scene(
    grouped: dict[str, dict[str, list[list[dict]]]],
    scenes: list[str],
    order: list[str],
    warmup: float,
    measure: float,
    key: str,
) -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {}
    for scene in scenes:
        out[scene] = {}
        for name in order:
            runs = grouped.get(scene, {}).get(name)
            if not runs:
                continue
            _plotted, value = window_series(runs, warmup, measure, key)
            if value == value:
                out[scene][name] = value
    return out


def worst_accuracy_line(
    grouped: dict[str, dict[str, list[list[dict]]]],
    scenes: list[str],
    warmup: float,
    measure: float,
) -> dict[str, float]:
    """really_visible / objects_in_frustum on HiZ, mean of per-run means."""
    out: dict[str, float] = {}
    for scene in scenes:
        runs = grouped.get(scene, {}).get("hiz") or []
        run_ratios: list[float] = []
        for rows in runs:
            window = [r for r in rows if warmup <= float(r["t_sec"]) < warmup + measure]
            ratios: list[float] = []
            for rec in window:
                frustum = float(rec.get("total_objects_number") or 0) - float(rec.get("outside_frustum_objects_number") or 0)
                if frustum > 0:
                    ratios.append(float(rec.get("really_visible_objects_number") or 0) / frustum)
            if ratios:
                run_ratios.append(mean(ratios))
        if run_ratios:
            out[scene] = mean(run_ratios)
    return out


def load_manifest(path: Path) -> dict:
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def has_frames(root: Path) -> bool:
    frames = root / "frames"
    return frames.is_dir() and any(frames.glob("*.jsonl"))


def normalize_preset(value: str) -> str:
    key = value.lower()
    aliases = {"acc": "accuracy", "accuracy": "accuracy", "perf": "perf", "performance": "perf"}
    if key not in aliases:
        raise argparse.ArgumentTypeError(
            f"invalid preset {value!r} (expected accuracy, acc, perf, or performance)"
        )
    return aliases[key]


def resolve_sources(run_dir: Path, preset: str | None) -> tuple[str, list[tuple[str, Path]]]:
    """Return ('full'|'single', [(preset name, directory with frames/)])."""
    acc_root = run_dir / "accuracy"
    perf_root = run_dir / "perf"
    if preset is None and has_frames(acc_root) and has_frames(perf_root):
        return "full", [("accuracy", acc_root), ("perf", perf_root)]

    if preset is None:
        if not has_frames(run_dir):
            raise FileNotFoundError(f"no frame logs in {run_dir / 'frames'}")
        recorded = load_manifest(run_dir / "manifest.json").get("preset")
        name = recorded if recorded in ("accuracy", "perf") else "accuracy"
        return "single", [(name, run_dir)]

    sub = run_dir / preset
    if has_frames(sub):
        return "single", [(preset, sub)]
    if has_frames(run_dir):
        recorded = load_manifest(run_dir / "manifest.json").get("preset")
        if recorded == "full":
            raise FileNotFoundError(f"no {preset} frames under {run_dir}")
        effective = recorded if recorded in ("accuracy", "perf") else "accuracy"
        if preset != effective:
            raise FileNotFoundError(
                f"{run_dir} is a {effective} run and has no {preset} frames"
            )
        return "single", [(preset, run_dir)]
    raise FileNotFoundError(f"no {preset} frames under {run_dir}")


def load_grouped(frames_dir: Path, known: set[str]) -> dict[str, dict[str, list[list[dict]]]]:
    grouped: dict[str, dict[str, list[list[dict]]]] = {}
    for path in sorted(frames_dir.glob("*.jsonl")):
        parsed = split_stem(path.stem, known)
        if parsed is None:
            print(f"skip {path.name}: unknown variant suffix", file=sys.stderr)
            continue
        scene, variant = parsed
        grouped.setdefault(scene, {}).setdefault(variant, []).append(load_jsonl(path))
    return grouped


def window_series(
    runs: list[list[dict]],
    warmup: float,
    measure: float,
    key: str,
) -> tuple[list[tuple[list[float], list[float]]], float]:
    plotted: list[tuple[list[float], list[float]]] = []
    run_means: list[float] = []
    for rows in runs:
        window = [r for r in rows if warmup <= float(r["t_sec"]) < warmup + measure]
        if not window:
            continue
        xs = [float(r["t_sec"]) - warmup for r in window]
        ys = [float(r[key]) for r in window]
        plotted.append((xs, ys))
        run_means.append(mean(ys))
    return plotted, mean(run_means)


def plot_scene(
    path: Path,
    scene: str,
    panels: list[tuple[str, str, dict[str, list[tuple[list[float], list[float]]]]]],
    order: list[str],
) -> None:
    fig, axes = plt.subplots(len(panels), 1, figsize=(12, 4 * len(panels)), sharex=True, squeeze=False)
    for ax, (ylabel, title, by_variant) in zip(axes.ravel(), panels):
        for name in order:
            runs = by_variant.get(name)
            if not runs:
                continue
            color = COLORS.get(name)
            line_alpha = 0.45 if len(runs) > 1 else 1.0
            for index, (xs, ys) in enumerate(runs):
                ax.plot(
                    xs, ys, label=name if index == 0 else None,
                    color=color, linewidth=1.2, alpha=line_alpha,
                )
        ax.set_ylabel(ylabel)
        ax.set_title(title, fontsize=9)
        ax.grid(True, alpha=0.3)
        ax.legend(loc="best", fontsize=8)
    axes.ravel()[-1].set_xlabel("seconds in measure window (warmup excluded)")
    fig.suptitle(scene)
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)
    print(path)


def panel_for(
    grouped: dict[str, dict[str, list[list[dict]]]],
    scene: str,
    warmup: float,
    measure: float,
    key: str,
    order: list[str],
    ylabel: str,
    title_prefix: str,
    fmt: str,
) -> tuple[str, str, dict[str, list[tuple[list[float], list[float]]]], dict[str, float]]:
    by_variant: dict[str, list[tuple[list[float], list[float]]]] = {}
    means: dict[str, float] = {}
    bits: list[str] = []
    for name in order:
        runs = grouped.get(scene, {}).get(name)
        if not runs:
            print(f"{scene}: missing {name}", file=sys.stderr)
            continue
        plotted, value = window_series(runs, warmup, measure, key)
        if not plotted:
            print(f"{scene} {name}: no measured samples", file=sys.stderr)
            continue
        by_variant[name] = plotted
        means[name] = value
        bits.append(f"{name}={value:{fmt}}")
    title = title_prefix + ("\n" + "  ".join(bits) if bits else "")
    return ylabel, title, by_variant, means


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--run", type=Path, required=True, help="Directory with manifest.json and frames/")
    p.add_argument("--out-dir", type=Path, default=None, help="Plot directory (default: <run>/plots)")
    p.add_argument(
        "--preset",
        type=normalize_preset,
        default=None,
        help="accuracy or perf. Default: both, as one figure, when the run has both",
    )
    args = p.parse_args()

    run_dir = args.run.resolve()
    try:
        mode, sources = resolve_sources(run_dir, args.preset)
    except FileNotFoundError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1

    manifests = [(name, root, load_manifest(root / "manifest.json")) for name, root in sources]
    for name, root, manifest in manifests:
        if "warmup_seconds" not in manifest or "measure_seconds" not in manifest:
            print(f"Error: {root / 'manifest.json'} has no warmup/measure", file=sys.stderr)
            return 1
    if mode == "full":
        left = manifests[0][2]
        right = manifests[1][2]
        if float(left["warmup_seconds"]) != float(right["warmup_seconds"]) or float(left["measure_seconds"]) != float(right["measure_seconds"]):
            print("Error: accuracy and perf manifests disagree on warmup/measure", file=sys.stderr)
            return 1

    variant_names: list[str] = []
    for _name, _root, manifest in manifests:
        for name in manifest.get("variants") or []:
            if name not in variant_names:
                variant_names.append(name)
    if not variant_names:
        variant_names = list(VARIANT_ORDER)
    known = set(variant_names)
    order = [name for name in VARIANT_ORDER if name in known]
    order += [name for name in variant_names if name not in order]

    grouped_by_preset: dict[str, dict[str, dict[str, list[list[dict]]]]] = {}
    timing: dict[str, tuple[float, float]] = {}
    for name, root, manifest in manifests:
        grouped_by_preset[name] = load_grouped(root / "frames", known)
        if not grouped_by_preset[name]:
            print(f"Error: no frame logs in {root / 'frames'}", file=sys.stderr)
            return 1
        timing[name] = (float(manifest["warmup_seconds"]), float(manifest["measure_seconds"]))

    if args.out_dir is not None:
        out_dir = args.out_dir.resolve()
    elif mode == "full" or sources[0][1] == run_dir:
        out_dir = run_dir / "plots"
    else:
        out_dir = run_dir / "plots" / sources[0][0]
    out_dir.mkdir(parents=True, exist_ok=True)

    scenes = sorted({scene for grouped in grouped_by_preset.values() for scene in grouped})
    gpu_ms: dict[str, dict[str, float]] = {}
    speedup_note = None
    time_preset = "perf" if "perf" in grouped_by_preset else sources[0][0]
    if time_preset == "accuracy" and "perf" not in grouped_by_preset:
        speedup_note = "времена из прогона accuracy (--read-gbuf)"

    for scene in scenes:
        panels = []
        if "accuracy" in grouped_by_preset and (mode == "full" or time_preset == "accuracy"):
            warmup, measure = timing["accuracy"]
            ylabel, title, by_variant, _means = panel_for(
                grouped_by_preset["accuracy"], scene, warmup, measure,
                "occlusion_culling_accuracy", order,
                "occlusion_culling_accuracy", "accuracy", ".3f",
            )
            panels.append((ylabel, title, by_variant))
        warmup, measure = timing[time_preset]
        time_prefix = "frame time, perf (ms)" if mode == "full" else "frame time (ms)"
        ylabel, title, by_variant, means = panel_for(
            grouped_by_preset[time_preset], scene, warmup, measure,
            "gpu_rendering_time_ms", order,
            "gpu_rendering_time_ms", time_prefix, ".2f",
        )
        panels.append((ylabel, title, by_variant))
        gpu_ms[scene] = means
        if not any(panel[2] for panel in panels):
            continue
        plot_scene(out_dir / f"{scene}.png", scene, panels, order)

    plot_render_speedup(out_dir / "render_speedup.png", scenes, gpu_ms, speedup_note)

    bar_methods = [name for name in SPEEDUP_METHODS if name in known]
    if "accuracy" in grouped_by_preset and (mode == "full" or time_preset == "accuracy"):
        warmup, measure = timing["accuracy"]
        accuracy = means_by_scene(
            grouped_by_preset["accuracy"], scenes, bar_methods, warmup, measure,
            "occlusion_culling_accuracy",
        )
        plot_grouped_bars(
            out_dir / "accuracy.png",
            "Точность отсечения по сценам и алгоритмам",
            "точность отсечения",
            scenes, bar_methods, accuracy,
            higher_is_better=True,
            ylim=(0, 1),
            legend_location="upper left",
        )
        plot_grouped_bars(
            out_dir / "accuracy_with_worst.png",
            "Точность отсечения по сценам и алгоритмам",
            "точность",
            scenes, bar_methods, accuracy,
            higher_is_better=True,
            ylim=(0, 1),
            legend_location="upper left",
            scene_hrefs=worst_accuracy_line(grouped_by_preset["accuracy"], scenes, warmup, measure),
        )
    else:
        print("skip accuracy bars: this run has no accuracy frames", file=sys.stderr)

    warmup, measure = timing[time_preset]
    plot_grouped_bars(
        out_dir / "cull_time.png",
        "Время GPU на этап отсечения по сценам и алгоритмам",
        "время отсечения на GPU, мс",
        scenes, bar_methods,
        means_by_scene(
            grouped_by_preset[time_preset], scenes, bar_methods, warmup, measure,
            "occlusion_culling_gpu_time_ms",
        ),
        higher_is_better=False,
        highlight_best=False,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

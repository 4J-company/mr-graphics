#!/usr/bin/env python3
"""Charts for occlusion-culling type benchmarks (PNG + optional preview windows).

Scenes are split into separate panels by the order of magnitude of the plotted
metric, so a cube with tens of milliseconds lands on its own panel only because
of that scale. Any other scene with a similar peak joins the same panel.
Draw time is models GPU time plus shading GPU time.

  python3 scripts/plot_oc_types.py
  python3 scripts/plot_oc_types.py --csv bench_results/oc_types_full_with_none_FullHD.csv
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patheffects as pe
import numpy as np
import pandas as pd
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.lines import Line2D

SCRIPTS = Path(__file__).resolve().parent
ROOT = SCRIPTS.parent
BENCH_RESULTS = ROOT / "bench_results"

BASELINE = "None"
METHOD_ORDER = [
    "hiz",
    "msoc",
    "msoc_hiz_coarse",
    "msoc_adaptive",
    "msoc_adaptive_coarse",
]

DISPLAY_NAMES: dict[str, str] = {
    "hiz": "HiZ",
    "msoc": "MOC",
    "msoc_hiz_coarse": "MOC+coarse",
    "msoc_adaptive": "MOC+adaptive",
    "msoc_adaptive_coarse": "MOC+adaptive+coarse",
    BASELINE: "None",
}

PERF_RENDER_COL = "perf_mean_gpu_rendering_time_ms"
PERF_CULL_COL = "perf_mean_oc_culling_gpu_time_ms"
PERF_MODELS_COL = "perf_mean_gpu_models_time_ms"
PERF_SHADING_COL = "perf_mean_gpu_shading_time_ms"
ACC_TOTAL_COL = "acc_mean_total_objects_number"
ACC_ACCURACY_COL = "acc_mean_occlusion_culling_accuracy"
ACC_FRUSTUM_COL = "acc_mean_objects_inside_frustum"
ACC_REALLY_COL = "acc_mean_really_visible_objects_number"

BEST_EDGE = "#333333"
BEST_LW = 1.2
NORMAL_EDGE = "none"
NORMAL_LW = 0.0
BASELINE_COLOR = "#7f7f7f"

TIME_DECADE_LABELS = {
    -1: "доли миллисекунды",
    0: "единицы миллисекунд",
    1: "десятки миллисекунд",
    2: "сотни миллисекунд",
    3: "секунды",
}
SPEEDUP_DECADE_LABELS = {
    0: "ускорение до 10×",
    1: "ускорение от 10×",
    2: "ускорение от 100×",
}


def display_name(method: str) -> str:
    return DISPLAY_NAMES.get(method, method)


def short_scene(name: str) -> str:
    if "_" in name:
        prefix, suffix = name.split("_", 1)
        return f"{prefix}\n{suffix[:6]}"
    return name


def format_ms(value: float) -> str:
    if value >= 100:
        return f"{value:.0f} мс"
    return f"{value:.2f} мс"


def is_finite(value: float) -> bool:
    return value == value and math.isfinite(value)


def parse_float(value: object) -> float:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return float("nan")
    return number if is_finite(number) else float("nan")


def load_df(csv_path: Path) -> pd.DataFrame:
    df = pd.read_csv(csv_path, keep_default_na=False)
    if "oc_type" not in df.columns or "scene_name" not in df.columns:
        raise SystemExit(f"{csv_path}: нужны колонки oc_type и scene_name")
    df["oc_type"] = df["oc_type"].astype(str)
    df["scene_name"] = df["scene_name"].astype(str)
    return df


def has_columns(df: pd.DataFrame, *columns: str) -> bool:
    return all(column in df.columns for column in columns)


def scene_order(df: pd.DataFrame) -> list[str]:
    return list(dict.fromkeys(df["scene_name"].tolist()))


def present_types(df: pd.DataFrame) -> list[str]:
    return list(dict.fromkeys(df["oc_type"].tolist()))


def active_methods(df: pd.DataFrame) -> list[str]:
    present = set(present_types(df))
    ordered = [method for method in METHOD_ORDER if method in present]
    extras = [
        method
        for method in present_types(df)
        if method not in METHOD_ORDER and method != BASELINE
    ]
    return ordered + extras


def methods_with_baseline(df: pd.DataFrame) -> list[str]:
    methods = active_methods(df)
    if BASELINE in set(present_types(df)):
        return [*methods, BASELINE]
    return methods


def method_colors(methods: list[str]) -> dict[str, tuple]:
    cmap = plt.get_cmap("tab10")
    extra_cmap = plt.get_cmap("tab20")
    colors: dict[str, tuple] = {}
    extra_i = 0
    for method in methods:
        if method == BASELINE:
            colors[method] = matplotlib.colors.to_rgba(BASELINE_COLOR)
        elif method in METHOD_ORDER:
            colors[method] = cmap(METHOD_ORDER.index(method))
        else:
            colors[method] = extra_cmap(extra_i % 20)
            extra_i += 1
    return colors


def row_lookup(df: pd.DataFrame) -> dict[tuple[str, str], object]:
    return {(str(r.oc_type), str(r.scene_name)): r for r in df.itertuples(index=False)}


def perf_ok(row: object | None) -> bool:
    return row is not None and parse_float(getattr(row, PERF_RENDER_COL, None)) > 0


def accuracy_ok(row: object | None) -> bool:
    return row is not None and parse_float(getattr(row, ACC_TOTAL_COL, None)) > 0


def finite_values(values: dict[str, list[float]]) -> list[float]:
    return [v for series in values.values() for v in series if is_finite(v)]


def best_method_per_scene(
    values: dict[str, list[float]],
    scenes: list[str],
    methods: list[str],
    *,
    higher_is_better: bool,
) -> list[str | None]:
    winners: list[str | None] = []
    for si, _scene in enumerate(scenes):
        best_m: str | None = None
        best_v = float("nan")
        for method in methods:
            v = values[method][si]
            if not is_finite(v):
                continue
            if best_m is None or (higher_is_better and v > best_v) or (
                not higher_is_better and v < best_v
            ):
                best_m, best_v = method, v
        winners.append(best_m)
    return winners


def scene_peak(values: dict[str, list[float]], index: int) -> float:
    peaks = [series[index] for series in values.values() if is_finite(series[index])]
    return max(peaks) if peaks else 0.0


def decade_of(peak: float, *, min_decade: int) -> int:
    if peak <= 0:
        return min_decade
    return max(int(math.floor(math.log10(peak))), min_decade)


def decade_label(peak: float, labels: dict[int, str], unit: str, *, min_decade: int) -> str:
    decade = decade_of(peak, min_decade=min_decade)
    if decade in labels:
        return labels[decade]
    return f"порядок 10^{decade} {unit}"


def split_scenes_by_decade(
    scenes: list[str],
    values: dict[str, list[float]],
    labels: dict[int, str],
    unit: str,
    *,
    min_decade: int,
) -> list[tuple[str, list[int]]]:
    buckets: dict[int, list[int]] = {}
    for index, _scene in enumerate(scenes):
        decade = decade_of(scene_peak(values, index), min_decade=min_decade)
        buckets.setdefault(decade, []).append(index)
    groups: list[tuple[str, list[int]]] = []
    for decade in sorted(buckets, reverse=True):
        indices = buckets[decade]
        peak = max(scene_peak(values, i) for i in indices)
        groups.append((decade_label(peak, labels, unit, min_decade=min_decade), indices))
    return groups or [("все сцены", list(range(len(scenes))))]


def subset_values(
    values: dict[str, list[float]], indices: list[int]
) -> dict[str, list[float]]:
    return {method: [series[i] for i in indices] for method, series in values.items()}


def figure_width(n_scenes: int) -> float:
    return max(13.0, 1.35 * max(n_scenes, 1) + 3.5)


def draw_grouped_bars(
    ax: Axes,
    *,
    ylabel: str,
    scenes: list[str],
    methods: list[str],
    values: dict[str, list[float]],
    higher_is_better: bool,
    ylim: tuple[float, float] | None = None,
    href: float | None = None,
    scene_hrefs: list[float] | None = None,
    highlight_best: bool = True,
    xtick_suffixes: list[str] | None = None,
    show_legend: bool = False,
) -> None:
    colors = method_colors(methods)
    winners = (
        best_method_per_scene(
            values, scenes, methods, higher_is_better=higher_is_better
        )
        if highlight_best
        else None
    )

    n = len(scenes)
    tick_fs = 11 if n > 10 else 12 if n > 8 else 14
    x = np.arange(n)
    width = min(0.8 / max(len(methods), 1), 0.18)

    for i, method in enumerate(methods):
        offset = (i - (len(methods) - 1) / 2) * width
        bar_vals = [v if is_finite(v) else np.nan for v in values[method]]
        if winners is None:
            edgecolors = NORMAL_EDGE
            linewidths = NORMAL_LW
        else:
            edgecolors = [
                BEST_EDGE if winners[si] == method else NORMAL_EDGE for si in range(n)
            ]
            linewidths = [
                BEST_LW if winners[si] == method else NORMAL_LW for si in range(n)
            ]
        bars = ax.bar(
            x + offset,
            bar_vals,
            width,
            label=display_name(method),
            color=colors[method],
            edgecolor=edgecolors,
            linewidth=linewidths,
            zorder=3,
        )
        if n <= 3:
            for bar, value in zip(bars, bar_vals):
                if not is_finite(value):
                    continue
                ax.text(
                    bar.get_x() + bar.get_width() / 2,
                    bar.get_height(),
                    f"{value:.2f}" if value < 100 else f"{value:.0f}",
                    ha="center",
                    va="bottom",
                    fontsize=9,
                    zorder=4,
                )

    if href is not None:
        ax.axhline(href, color="gray", linestyle="--", linewidth=1, zorder=2)
    legend_worst = None
    if scene_hrefs is not None:
        half = 0.42
        for si, y in enumerate(scene_hrefs):
            if not is_finite(y):
                continue
            ax.hlines(
                y, si - half, si + half, colors="black", linewidth=4.5, zorder=5
            )
            ax.hlines(
                y, si - half, si + half, colors="white", linewidth=2.2, zorder=6
            )
        legend_worst = Line2D(
            [0],
            [0],
            color="white",
            linewidth=2.2,
            label="худшая (на экране / в пирамиде)",
            path_effects=[pe.Stroke(linewidth=4.5, foreground="black"), pe.Normal()],
        )

    ax.set_xticks(x)
    labels = [short_scene(s) for s in scenes]
    if xtick_suffixes is not None:
        labels = [f"{lab}\n{suf}" for lab, suf in zip(labels, xtick_suffixes)]
    ax.set_xticklabels(labels, fontsize=tick_fs)

    if ylim is not None:
        ax.set_ylim(*ylim)
    else:
        finite = finite_values(values)
        if href is not None:
            finite.append(href)
        if scene_hrefs is not None:
            finite.extend(y for y in scene_hrefs if is_finite(y))
        hi = max(finite) if finite else 1.0
        pad = 1.22 if n <= 3 else 1.15
        ax.set_ylim(0.0, hi * pad if hi > 0 else 1.0)

    ax.set_ylabel(ylabel, fontsize=14)
    ax.tick_params(axis="y", labelsize=12)
    ax.grid(axis="y", alpha=0.3)
    if show_legend:
        handles, labels_leg = ax.get_legend_handles_labels()
        if legend_worst is not None:
            handles = [legend_worst, *handles]
            labels_leg = [legend_worst.get_label(), *labels_leg]
        ax.legend(
            handles,
            labels_leg,
            loc="upper left",
            bbox_to_anchor=(1.01, 1.0),
            fontsize=12,
            borderaxespad=0.0,
        )


def finish_figure(fig: Figure, title: str, note: str | None) -> Figure:
    fig.suptitle(title, fontsize=18)
    if note:
        fig.text(0.01, 0.01, note, ha="left", va="bottom", fontsize=10, color="#444444")
    fig.tight_layout(rect=(0.0, 0.05 if note else 0.02, 0.84, 0.94))
    return fig


def missing_note(pairs: list[str]) -> str | None:
    if not pairs:
        return None
    return "нет замера: " + ", ".join(pairs)


def collect_metric(
    df: pd.DataFrame,
    methods: list[str],
    getter,
    *,
    row_ok,
) -> tuple[list[str], dict[str, list[float]], list[str]]:
    scenes = scene_order(df)
    rows = row_lookup(df)
    values: dict[str, list[float]] = {}
    missing: list[str] = []
    for method in methods:
        vals: list[float] = []
        for scene in scenes:
            row = rows.get((method, scene))
            if not row_ok(row):
                vals.append(float("nan"))
                missing.append(
                    f"{short_scene(scene).replace(chr(10), ' ')} / {display_name(method)}"
                )
                continue
            value = getter(row)
            if not is_finite(value):
                vals.append(float("nan"))
                missing.append(
                    f"{short_scene(scene).replace(chr(10), ' ')} / {display_name(method)}"
                )
                continue
            vals.append(value)
        values[method] = vals
    return scenes, values, missing


def plot_metric_by_decade(
    *,
    title: str,
    ylabel: str,
    scenes: list[str],
    methods: list[str],
    values: dict[str, list[float]],
    missing: list[str],
    labels: dict[int, str],
    unit: str,
    min_decade: int,
    higher_is_better: bool,
    highlight_best: bool,
    href: float | None = None,
    xtick_suffixes: list[str] | None = None,
) -> Figure:
    groups = split_scenes_by_decade(
        scenes, values, labels, unit, min_decade=min_decade
    )
    fig, axes = plt.subplots(
        len(groups),
        1,
        figsize=(
            figure_width(max(len(idx) for _, idx in groups)),
            4.6 * len(groups) + 1.2,
        ),
        squeeze=False,
    )
    for ax, (group_name, indices) in zip(axes[:, 0], groups):
        suffixes = None
        if xtick_suffixes is not None:
            suffixes = [xtick_suffixes[i] for i in indices]
        draw_grouped_bars(
            ax,
            ylabel=ylabel,
            scenes=[scenes[i] for i in indices],
            methods=methods,
            values=subset_values(values, indices),
            higher_is_better=higher_is_better,
            href=href,
            highlight_best=highlight_best,
            xtick_suffixes=suffixes,
            show_legend=(ax is axes[0, 0]),
        )
        if len(groups) > 1:
            ax.set_title(group_name, fontsize=13, loc="left")
    return finish_figure(fig, title, missing_note(missing))


def plot_render_speedup(df: pd.DataFrame) -> Figure:
    scenes = scene_order(df)
    methods = active_methods(df)
    rows = row_lookup(df)
    baseline_ms: list[float] = []
    for scene in scenes:
        base = rows.get((BASELINE, scene))
        baseline_ms.append(
            parse_float(base.perf_mean_gpu_rendering_time_ms) if perf_ok(base) else float("nan")
        )

    values: dict[str, list[float]] = {}
    missing: list[str] = []
    for method in methods:
        vals: list[float] = []
        for scene, t_base in zip(scenes, baseline_ms):
            row = rows.get((method, scene))
            t_method = (
                parse_float(row.perf_mean_gpu_rendering_time_ms) if perf_ok(row) else float("nan")
            )
            if not is_finite(t_method) or not is_finite(t_base) or t_base <= 0 or t_method <= 0:
                vals.append(float("nan"))
                missing.append(
                    f"{short_scene(scene).replace(chr(10), ' ')} / {display_name(method)}"
                )
                continue
            vals.append(t_base / t_method)
        values[method] = vals
    if missing:
        print("speedup: нет данных: " + ", ".join(missing), file=sys.stderr)

    suffixes = [
        f"None:\n{format_ms(v)}" if is_finite(v) else "None:\nн/д" for v in baseline_ms
    ]
    return plot_metric_by_decade(
        title="Ускорение времени отрисовки относительно отсутствия отсечения (None)",
        ylabel="ускорение = t(None) / t(метод)",
        scenes=scenes,
        methods=methods,
        values=values,
        missing=missing,
        labels=SPEEDUP_DECADE_LABELS,
        unit="×",
        min_decade=0,
        higher_is_better=True,
        highlight_best=True,
        href=1.0,
        xtick_suffixes=suffixes,
    )


def accuracy_table(
    df: pd.DataFrame,
) -> tuple[list[str], list[str], dict[str, list[float]], list[str], list[str]]:
    scenes = scene_order(df)
    methods = active_methods(df)
    rows = row_lookup(df)
    values: dict[str, list[float]] = {}
    missing: list[str] = []
    kept: list[str] = []
    dropped: list[str] = []
    for method in methods:
        vals: list[float] = []
        any_ok = False
        for scene in scenes:
            row = rows.get((method, scene))
            if not accuracy_ok(row):
                vals.append(float("nan"))
                missing.append(
                    f"{short_scene(scene).replace(chr(10), ' ')} / {display_name(method)}"
                )
                continue
            any_ok = True
            vals.append(parse_float(row.acc_mean_occlusion_culling_accuracy))
        if any_ok:
            kept.append(method)
            values[method] = vals
        else:
            dropped.append(display_name(method))
    return scenes, kept, values, missing, dropped


def accuracy_note(dropped: list[str], missing: list[str]) -> str | None:
    parts: list[str] = []
    if dropped:
        parts.append("нет успешного замера точности: " + ", ".join(dropped))
    partial = [item for item in missing if item.split(" / ")[-1] not in dropped]
    if partial:
        parts.append("нет замера: " + ", ".join(partial))
    return "; ".join(parts) if parts else None


def plot_accuracy(df: pd.DataFrame) -> Figure:
    scenes, methods, values, missing, dropped = accuracy_table(df)
    if dropped or missing:
        print("accuracy: " + (accuracy_note(dropped, missing) or ""), file=sys.stderr)
    fig, ax = plt.subplots(figsize=(figure_width(len(scenes)), 6.8))
    draw_grouped_bars(
        ax,
        ylabel="точность отсечения",
        scenes=scenes,
        methods=methods,
        values=values,
        higher_is_better=True,
        ylim=(0, 1.05),
        show_legend=True,
    )
    return finish_figure(
        fig,
        "Точность отсечения по сценам и алгоритмам",
        accuracy_note(dropped, missing),
    )


def plot_accuracy_with_worst(df: pd.DataFrame) -> Figure:
    scenes, methods, values, missing, dropped = accuracy_table(df)
    rows = row_lookup(df)
    worst: list[float] = []
    for scene in scenes:
        ref = rows.get(("hiz", scene))
        if ref is None:
            for method in methods:
                candidate = rows.get((method, scene))
                if accuracy_ok(candidate):
                    ref = candidate
                    break
        if not accuracy_ok(ref):
            worst.append(float("nan"))
            continue
        frustum = parse_float(ref.acc_mean_objects_inside_frustum)
        really = parse_float(ref.acc_mean_really_visible_objects_number)
        worst.append(really / frustum if frustum > 0 else float("nan"))

    fig, ax = plt.subplots(figsize=(figure_width(len(scenes)), 6.8))
    draw_grouped_bars(
        ax,
        ylabel="точность",
        scenes=scenes,
        methods=methods,
        values=values,
        higher_is_better=True,
        ylim=(0, 1.05),
        scene_hrefs=worst,
        show_legend=True,
    )
    return finish_figure(
        fig,
        "Точность отсечения по сценам и алгоритмам",
        accuracy_note(dropped, missing),
    )


def plot_cull_time(df: pd.DataFrame) -> Figure:
    methods = active_methods(df)
    scenes, values, missing = collect_metric(
        df,
        methods,
        lambda row: parse_float(row.perf_mean_oc_culling_gpu_time_ms),
        row_ok=perf_ok,
    )
    if missing:
        print("cull_time: нет данных: " + ", ".join(missing), file=sys.stderr)
    return plot_metric_by_decade(
        title="Время GPU на этап отсечения по сценам и алгоритмам",
        ylabel="время отсечения на GPU, мс",
        scenes=scenes,
        methods=methods,
        values=values,
        missing=missing,
        labels=TIME_DECADE_LABELS,
        unit="мс",
        min_decade=-1,
        higher_is_better=False,
        highlight_best=False,
    )


def draw_time_ms(row: object) -> float:
    models = parse_float(getattr(row, PERF_MODELS_COL, None))
    shading = parse_float(getattr(row, PERF_SHADING_COL, None))
    if is_finite(models) and is_finite(shading):
        return max(models + shading, 0.0)
    render = parse_float(getattr(row, PERF_RENDER_COL, None))
    cull = parse_float(getattr(row, PERF_CULL_COL, None))
    if not is_finite(render):
        return float("nan")
    if not is_finite(cull):
        cull = 0.0
    return max(render - cull, 0.0)


def plot_draw_time(df: pd.DataFrame) -> Figure:
    methods = methods_with_baseline(df)
    if has_columns(df, PERF_MODELS_COL, PERF_SHADING_COL):
        print("draw_time: models_time + shading_time", file=sys.stderr)
    else:
        print(
            "draw_time: нет колонок models/shading, запасной вариант "
            "gpu_rendering_time - oc_culling_time",
            file=sys.stderr,
        )
    scenes, values, missing = collect_metric(
        df,
        methods,
        draw_time_ms,
        row_ok=perf_ok,
    )
    if missing:
        print("draw_time: нет данных: " + ", ".join(missing), file=sys.stderr)
    return plot_metric_by_decade(
        title="Время GPU на отрисовку моделей и освещение",
        ylabel="models + light, мс",
        scenes=scenes,
        methods=methods,
        values=values,
        missing=missing,
        labels=TIME_DECADE_LABELS,
        unit="мс",
        min_decade=-1,
        higher_is_better=False,
        highlight_best=False,
    )


def save_fig(fig: Figure, out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=180, bbox_inches="tight")
    print(f"wrote {out_path}")


def csv_has_oc_types(path: Path) -> bool:
    try:
        header = pd.read_csv(path, nrows=0).columns
    except Exception:
        return False
    return "oc_type" in header and "scene_name" in header


def default_csv() -> Path:
    candidates = [
        path
        for path in BENCH_RESULTS.glob("oc_types*.csv")
        if path.is_file() and csv_has_oc_types(path)
    ]
    if not candidates:
        raise SystemExit(
            "не найден CSV: укажите --csv или положите bench_results/oc_types*.csv"
        )
    return max(candidates, key=lambda path: path.stat().st_mtime)


def default_out_dir(csv_path: Path) -> Path:
    return BENCH_RESULTS / f"plots_{csv_path.stem}"


def build_charts(df: pd.DataFrame) -> list[tuple[str, Figure]]:
    charts: list[tuple[str, Figure]] = []
    has_perf = has_columns(df, PERF_RENDER_COL)
    has_cull = has_columns(df, PERF_CULL_COL)
    has_acc = has_columns(df, ACC_ACCURACY_COL, ACC_TOTAL_COL)
    has_worst = has_columns(df, ACC_FRUSTUM_COL, ACC_REALLY_COL)
    has_baseline = BASELINE in set(present_types(df))

    if has_perf and has_baseline:
        charts.append(("render_speedup.png", plot_render_speedup(df)))
    elif has_perf:
        print("speedup: нет строк None, график пропущен", file=sys.stderr)

    if has_acc:
        charts.append(("accuracy.png", plot_accuracy(df)))
        if has_worst:
            charts.append(("accuracy_with_worst.png", plot_accuracy_with_worst(df)))
        else:
            print("accuracy_with_worst: нет колонок frustum/really_visible", file=sys.stderr)
    else:
        print("accuracy: нет колонок точности, графики пропущены", file=sys.stderr)

    if has_perf and has_cull:
        charts.append(("cull_time.png", plot_cull_time(df)))
    elif has_perf:
        print("cull_time: нет колонки времени отсечения", file=sys.stderr)

    if has_perf and (
        has_columns(df, PERF_MODELS_COL, PERF_SHADING_COL) or has_cull
    ):
        charts.append(("draw_time.png", plot_draw_time(df)))
    elif has_perf:
        print("draw_time: нет колонок models/shading и oc_culling", file=sys.stderr)

    if not charts:
        raise SystemExit("в CSV нет колонок, по которым можно построить графики")
    return charts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--csv",
        type=Path,
        default=None,
        help="входной CSV; по умолчанию самый свежий bench_results/oc_types*.csv",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="каталог PNG; по умолчанию bench_results/plots_<имя CSV>",
    )
    parser.add_argument("--show", action="store_true")
    args = parser.parse_args()

    csv_path = args.csv if args.csv is not None else default_csv()
    if not csv_path.is_file():
        raise SystemExit(f"нет файла: {csv_path}")
    out_dir = args.out_dir if args.out_dir is not None else default_out_dir(csv_path)

    if args.show:
        matplotlib.use("qtagg", force=True)

    print(f"csv: {csv_path}")
    df = load_df(csv_path)
    charts = build_charts(df)
    for name, fig in charts:
        save_fig(fig, out_dir / name)
        if not args.show:
            plt.close(fig)
    if args.show:
        plt.show()


if __name__ == "__main__":
    main()

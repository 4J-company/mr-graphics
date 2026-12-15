#!/usr/bin/env python3
"""
Dynamic occlusion-culling bench.

The exe is unchanged. Each variant renders in its own Xvfb. A real cursor
(XTest) walks an ellipse for warmup_seconds + measure_seconds. During the
measure window the cursor completes `turns` revolutions (default 2.5).
A slower algorithm produces fewer frames over the same wall time.

Frame time is taken from the same --read-gbuf run as accuracy. Per-frame
t_sec is the sum of cpu_time_ms, so the plot x-axis is time, not a shared
frame index.

  ./scripts/bench_oc_types_dynamic_scenes.py default_scenes.json --preview
  ./scripts/bench_oc_types_dynamic_scenes.py default_scenes.json --dry-run
"""

from __future__ import annotations

import argparse
import csv
import ctypes
import json
import math
import os
import shlex
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

SCRIPTS = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS.parent
sys.path.insert(0, str(SCRIPTS))

from batch_mr_graphics_bench import (  # noqa: E402
    STATS_JSON,
    build_argv,
    camera_hash8,
    default_exe_path,
    default_simple_bench_exe,
    format_csv_numeric,
    load_scenes,
    parse_concat_json_objects,
    resolve_bench_config,
    resolve_model_path,
)
from bench_oc_types import DEFAULT_MSOC_PARAMS_CONFIG, OcVariant, load_oc_variants  # noqa: E402

SAFETY_FRAMES = 20000
MOUSE_HZ = 120
READ_GBUF_WARNING = (
    "Времена кадра сняты в том же прогоне, что и точность (--read-gbuf).\n"
    "Чтение gbuffer входит в стоимость кадра. Соотношения алгоритмов по этим\n"
    "временам смотреть можно, чистое время — нет. Отдельный --preset=perf\n"
    "без --read-gbuf этот скрипт не делает."
)


def yellow(text: str) -> None:
    use_color = sys.stderr.isatty()
    bar = "=" * 72

    def emit(line: str) -> None:
        if use_color:
            print(f"\033[33m{line}\033[0m", file=sys.stderr)
        else:
            print(line, file=sys.stderr)

    emit(bar)
    emit("WARNING")
    for line in text.splitlines():
        emit(line)
    emit(bar)


def print_cmd(argv: list[str]) -> None:
    print("  $ " + " ".join(shlex.quote(a) for a in argv), file=sys.stderr)


def parse_resolution(scene, override: str | None) -> tuple[int, int]:
    text = override if override is not None else scene.resolution
    w_s, h_s = text.lower().split("x", 1)
    return int(w_s), int(h_s)


def variant_argv(
    args: argparse.Namespace,
    scene,
    model: Path,
    variant: OcVariant,
    preset: str,
) -> tuple[list[str], Path]:
    disabled = variant.disable_occlusion_culling
    # frames-number is only a fuse. The run stops when the window closes after N seconds.
    return build_argv(
        args.exe.resolve(),
        args.simple_bench_exe.resolve(),
        scene,
        model,
        preset,
        warmup=0,
        measure=SAFETY_FRAMES,
        xvfb=False,
        global_bench_instances=args.bench_instances_number,
        oc_bounds=args.oc_bounds,
        oc_type=None if disabled else variant.oc_type,
        msoc_tile_size=None if disabled else variant.msoc_tile_size,
        msoc_tiles_per_thread=None if disabled else variant.msoc_tiles_per_thread,
        msoc_with_hiz_coarse=bool(variant.msoc_with_hiz_coarse) and not disabled,
        disable_occlusion_culling=disabled,
        resolution=args.resolution,
    )


def free_display() -> str:
    for n in range(200, 280):
        if not Path(f"/tmp/.X11-unix/X{n}").exists():
            return f":{n}"
    raise RuntimeError("no free X display")


class _XWindowAttributes(ctypes.Structure):
    _fields_ = [
        ("x", ctypes.c_int),
        ("y", ctypes.c_int),
        ("width", ctypes.c_int),
        ("height", ctypes.c_int),
        ("border_width", ctypes.c_int),
        ("depth", ctypes.c_int),
        ("visual", ctypes.c_void_p),
        ("root", ctypes.c_ulong),
        ("klass", ctypes.c_int),
        ("bit_gravity", ctypes.c_int),
        ("win_gravity", ctypes.c_int),
        ("backing_store", ctypes.c_int),
        ("backing_planes", ctypes.c_ulong),
        ("backing_pixel", ctypes.c_ulong),
        ("save_under", ctypes.c_int),
        ("colormap", ctypes.c_ulong),
        ("map_installed", ctypes.c_int),
        ("map_state", ctypes.c_int),
        ("all_event_masks", ctypes.c_long),
        ("your_event_mask", ctypes.c_long),
        ("do_not_propagate_mask", ctypes.c_long),
        ("override_redirect", ctypes.c_int),
        ("screen", ctypes.c_void_p),
    ]


class _XDisplay:
    def __init__(self, name: str) -> None:
        self.lib = ctypes.CDLL("libX11.so.6")
        self.xtst = ctypes.CDLL("libXtst.so.6")
        self.lib.XOpenDisplay.restype = ctypes.c_void_p
        self.lib.XRootWindow.restype = ctypes.c_ulong
        self.lib.XRootWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
        self.lib.XQueryTree.argtypes = [
            ctypes.c_void_p, ctypes.c_ulong,
            ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(ctypes.POINTER(ctypes.c_ulong)), ctypes.POINTER(ctypes.c_uint),
        ]
        self.lib.XGetWindowAttributes.argtypes = [
            ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(_XWindowAttributes),
        ]
        self.lib.XFree.argtypes = [ctypes.c_void_p]
        self.lib.XFlush.argtypes = [ctypes.c_void_p]
        self.lib.XCloseDisplay.argtypes = [ctypes.c_void_p]
        self.xtst.XTestFakeMotionEvent.argtypes = [
            ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_ulong,
        ]
        self.dpy = self.lib.XOpenDisplay(name.encode())
        if not self.dpy:
            raise RuntimeError(f"XOpenDisplay({name}) failed")

    def close(self) -> None:
        if self.dpy:
            self.lib.XCloseDisplay(self.dpy)
            self.dpy = None

    def find_viewable(self) -> tuple[int, int, int, int, int] | None:
        root = self.lib.XRootWindow(self.dpy, 0)
        root_ret = ctypes.c_ulong()
        parent = ctypes.c_ulong()
        children = ctypes.POINTER(ctypes.c_ulong)()
        count = ctypes.c_uint()
        if self.lib.XQueryTree(
            self.dpy, root, ctypes.byref(root_ret), ctypes.byref(parent),
            ctypes.byref(children), ctypes.byref(count),
        ) == 0:
            return None
        best = None
        try:
            for i in range(count.value):
                win = int(children[i])
                attr = _XWindowAttributes()
                if self.lib.XGetWindowAttributes(self.dpy, win, ctypes.byref(attr)) == 0:
                    continue
                if attr.map_state != 2 or attr.width < 64 or attr.height < 64:
                    continue
                area = attr.width * attr.height
                if best is None or area > best[0]:
                    best = (area, win, attr.x, attr.y, attr.width, attr.height)
        finally:
            if children:
                self.lib.XFree(children)
        if best is None:
            return None
        return best[1], best[2], best[3], best[4], best[5]

    def move(self, x: int, y: int) -> None:
        self.xtst.XTestFakeMotionEvent(self.dpy, 0, int(x), int(y), 0)
        self.lib.XFlush(self.dpy)


def wait_window(disp: _XDisplay, proc: subprocess.Popen, timeout: float | None) -> tuple[int, int, int, int, int]:
    deadline = None if timeout is None else time.perf_counter() + timeout
    while True:
        if proc.poll() is not None:
            raise RuntimeError(f"renderer exited before a window appeared (code {proc.returncode})")
        found = disp.find_viewable()
        if found is not None:
            return found
        if deadline is not None and time.perf_counter() > deadline:
            raise RuntimeError("timed out waiting for the xvfb window")
        time.sleep(0.05)


def orbit_xy(t: float, cx: float, cy: float, rx: float, ry: float, turns: float, measure: float) -> tuple[int, int]:
    revs = turns * t / measure
    theta = 2.0 * math.pi * revs + 0.25 * math.sin(2.0 * math.pi * revs)
    return int(round(cx + rx * math.cos(theta))), int(round(cy + ry * math.sin(theta)))


def drive_cursor(
    disp: _XDisplay,
    origin: tuple[int, int, int, int],
    seconds: float,
    turns: float,
    measure: float,
    rx_frac: float,
    ry_frac: float,
) -> None:
    win_x, win_y, width, height = origin
    cx = win_x + width / 2
    cy = win_y + height / 2
    rx = rx_frac * width
    ry = ry_frac * height
    tick = 1.0 / MOUSE_HZ
    t0 = time.perf_counter()
    next_tick = t0
    while True:
        elapsed = time.perf_counter() - t0
        if elapsed >= seconds:
            break
        x, y = orbit_xy(elapsed, cx, cy, rx, ry, turns, measure)
        disp.move(x, y)
        next_tick += tick
        delay = next_tick - time.perf_counter()
        if delay > 0:
            time.sleep(delay)


def close_window(display: str, win: int) -> None:
    env = os.environ.copy()
    env["DISPLAY"] = display
    subprocess.run(
        ["xdotool", "windowactivate", "--sync", str(win), "key", "--window", str(win), "Escape"],
        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
    )
    subprocess.run(
        ["xdotool", "windowclose", str(win)],
        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
    )


def annotate_time(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Place each frame on a timeline built from cpu_time_ms.

    The first real sample's cpu_time_ms is since the clock epoch, so that gap is dropped.
    """
    out: list[dict[str, Any]] = []
    t = 0.0
    seen = False
    for rec in records:
        cpu = float(rec.get("cpu_time_ms") or 0)
        gpu = float(rec.get("gpu_rendering_time_ms") or 0)
        if not seen and cpu == 0 and gpu == 0:
            continue
        dt = cpu / 1000.0
        if not seen or dt > 5.0:
            dt = 0.0
        seen = True
        t += dt
        row = dict(rec)
        row["t_sec"] = t
        out.append(row)
    return out


def measured_records(records: list[dict[str, Any]], warmup: float, measure: float) -> list[dict[str, Any]]:
    end = warmup + measure
    return [r for r in records if warmup <= float(r["t_sec"]) < end]


def mean_of(records: list[dict[str, Any]], key: str) -> float:
    vals = [float(r[key]) for r in records]
    return sum(vals) / len(vals) if vals else float("nan")


def write_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fout:
        for rec in records:
            fout.write(json.dumps(rec, ensure_ascii=False) + "\n")


def stop_proc(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()


def run_in_xvfb(
    argv: list[str],
    exe: Path,
    display_size: tuple[int, int],
    seconds: float,
    turns: float,
    measure: float,
    rx_frac: float,
    ry_frac: float,
    load_timeout: float | None,
    mp4: Path | None,
) -> list[dict[str, Any]] | None:
    if shutil_which("Xvfb") is None or shutil_which("xdotool") is None:
        raise RuntimeError("need Xvfb and xdotool")
    display = free_display()
    width, height = display_size
    xvfb = subprocess.Popen(
        ["Xvfb", display, "-screen", "0", f"{width}x{height}x24", "-ac", "-nolisten", "tcp"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    ffmpeg = None
    proc = None
    disp = None
    stats_path = exe.parent / STATS_JSON
    try:
        time.sleep(0.3)
        if xvfb.poll() is not None:
            err = b""
            if xvfb.stderr is not None:
                err = xvfb.stderr.read()
            raise RuntimeError(f"Xvfb failed to start\n{err.decode('utf-8', 'replace')[-400:]}")
        env = os.environ.copy()
        env["DISPLAY"] = display
        if mp4 is not None:
            mp4.parent.mkdir(parents=True, exist_ok=True)
            ffmpeg = subprocess.Popen(
                [
                    "ffmpeg", "-y", "-loglevel", "error",
                    "-f", "x11grab", "-draw_mouse", "0",
                    "-framerate", "30",
                    "-video_size", f"{width}x{height}",
                    "-i", display,
                    "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    str(mp4),
                ],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        stats_path.unlink(missing_ok=True)
        proc = subprocess.Popen(
            argv,
            cwd=str(exe.parent),
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
        )
        err_parts: list[str] = []

        def _drain_stderr() -> None:
            if proc is not None and proc.stderr is not None:
                err_parts.append(proc.stderr.read())

        stderr_thread = threading.Thread(target=_drain_stderr, daemon=True)
        stderr_thread.start()
        disp = _XDisplay(display)
        _win, x, y, w, h = wait_window(disp, proc, load_timeout)
        drive_cursor(disp, (x, y, w, h), seconds, turns, measure, rx_frac, ry_frac)
        close_window(display, _win)
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            stop_proc(proc)
            raise RuntimeError("renderer kept running after the window was closed")
        stderr_thread.join(timeout=2)
        if proc.returncode not in (0, None):
            err = "".join(err_parts)[-800:]
            raise RuntimeError(f"exit {proc.returncode}\n{err}")
        if mp4 is not None:
            return None
        if not stats_path.is_file():
            raise RuntimeError(f"missing {stats_path}")
        return parse_concat_json_objects(stats_path.read_text(encoding="utf-8"))
    finally:
        if disp is not None:
            disp.close()
        if ffmpeg is not None and ffmpeg.poll() is None:
            ffmpeg.send_signal(signal.SIGINT)
            try:
                ffmpeg.wait(timeout=10)
            except subprocess.TimeoutExpired:
                ffmpeg.kill()
        if proc is not None:
            stop_proc(proc)
        if xvfb.poll() is None:
            xvfb.terminate()
            try:
                xvfb.wait(timeout=5)
            except subprocess.TimeoutExpired:
                xvfb.kill()


def shutil_which(name: str) -> str | None:
    from shutil import which
    return which(name)


def log_span(scene_name: str, variant: str, rows: list[dict[str, Any]]) -> None:
    if not rows:
        print(f"  {scene_name} {variant}: no measured frames", file=sys.stderr)
        return
    ts = [float(r["t_sec"]) for r in rows]
    print(
        f"  {scene_name} {variant}: frames={len(rows)} t=[{min(ts):.3f}, {max(ts):.3f}]",
        file=sys.stderr,
    )


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("config", type=Path, help="Bench config (path or name under bench_configs/)")
    p.add_argument("--out-dir", type=Path, default=None)
    p.add_argument("--msoc-params-config", type=Path, default=DEFAULT_MSOC_PARAMS_CONFIG)
    p.add_argument("--exe", type=Path, default=default_exe_path())
    p.add_argument("--simple-bench-exe", type=Path, default=None)
    p.add_argument("--assets-base", type=Path, default=Path("bin/models"))
    p.add_argument("--resolution", type=str, default=None)
    p.add_argument("--oc-bounds", choices=("Box", "Sphere", "DynamicBest", "Both"), default=None)
    p.add_argument("--bench-instances-number", type=int, default=None)
    p.add_argument("--warmup-seconds", type=float, default=2.0)
    p.add_argument("--measure-seconds", type=float, default=8.0)
    p.add_argument("--turns", type=float, default=2.5, help="Cursor revolutions during the measure window")
    p.add_argument("--rx-frac", type=float, default=0.18)
    p.add_argument("--ry-frac", type=float, default=0.12)
    p.add_argument("--timeout", type=float, default=None, help="Seconds to wait for the window, including model load")
    p.add_argument("--preview", action="store_true", help="Also record the xvfb window of one hiz run")
    p.add_argument("--preview-variant", default="hiz")
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()

    if args.simple_bench_exe is None:
        args.simple_bench_exe = default_simple_bench_exe(args.exe)
    if not (args.warmup_seconds >= 0 and args.measure_seconds > 0 and args.turns > 0):
        print("Error: warmup >= 0, measure > 0, turns > 0", file=sys.stderr)
        return 1
    if args.rx_frac < 0 or args.ry_frac < 0:
        print("Error: orbit radii must be non-negative", file=sys.stderr)
        return 1

    try:
        scenes_path = resolve_bench_config(args.config)
        scenes = load_scenes(scenes_path)
        variants = load_oc_variants(args.msoc_params_config.resolve())
    except (OSError, json.JSONDecodeError, ValueError, TypeError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1

    by_name = {v.name: v for v in variants}
    if args.preview and args.preview_variant not in by_name:
        print(f"Error: --preview-variant {args.preview_variant!r} is not a known oc variant", file=sys.stderr)
        return 1

    yellow(READ_GBUF_WARNING)
    limit = args.warmup_seconds + args.measure_seconds
    names = ", ".join(v.name for v in variants)
    print(
        f"dynamic oc bench: {len(variants)} variants ({names}), "
        f"warmup={args.warmup_seconds}s measure={args.measure_seconds}s turns={args.turns}, "
        f"cursor via XTest, scenes={scenes_path.name}, preview={args.preview}",
        file=sys.stderr,
    )

    if args.dry_run:
        assets = args.assets_base.resolve()
        for scene in scenes:
            model = resolve_model_path(scene, assets)
            w, h = parse_resolution(scene, args.resolution)
            for variant in variants:
                argv, _exe = variant_argv(args, scene, model, variant, "accuracy")
                print(
                    f"  # Xvfb {w}x{h}, XTest ellipse {args.turns} turns "
                    f"over {args.measure_seconds}s measure, total {limit}s, then Escape",
                    file=sys.stderr,
                )
                print_cmd(argv)
            if args.preview:
                argv, _exe = variant_argv(args, scene, model, by_name[args.preview_variant], "perf")
                print("  # preview: same cursor, ffmpeg x11grab, stats discarded", file=sys.stderr)
                print_cmd(argv)
        return 0

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir = args.out_dir if args.out_dir is not None else REPO_ROOT / "bench_results" / "dynamic_oc" / stamp
    out_dir = out_dir.resolve()
    frames_dir = out_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    manifest = {
        "scenes_config": str(scenes_path),
        "warmup_seconds": args.warmup_seconds,
        "measure_seconds": args.measure_seconds,
        "orbit_turns": args.turns,
        "rx_frac": args.rx_frac,
        "ry_frac": args.ry_frac,
        "limit_seconds": limit,
        "mouse": "xtest",
        "variants": [v.name for v in variants],
        "preview": args.preview,
        "preview_variant": args.preview_variant if args.preview else None,
        "note": "gpu_rendering_time_ms is from the --read-gbuf run; t_sec is summed cpu_time_ms",
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    summary_path = out_dir / "summary.csv"
    assets = args.assets_base.resolve()
    with summary_path.open("w", newline="", encoding="utf-8") as summary_file:
        writer = csv.DictWriter(
            summary_file,
            fieldnames=[
                "scene_name",
                "oc_type",
                "mean_gpu_rendering_time_ms",
                "mean_occlusion_culling_accuracy",
                "n_frames",
            ],
        )
        writer.writeheader()

        for scene in scenes:
            model = resolve_model_path(scene, assets)
            scene_name = f"{scene.scene_id}_{camera_hash8(scene.scene_id, scene.camera)}"
            size = parse_resolution(scene, args.resolution)
            print(f"scene {scene_name}", file=sys.stderr)
            for variant in variants:
                argv, exe = variant_argv(args, scene, model, variant, "accuracy")
                print_cmd(argv)
                try:
                    raw = run_in_xvfb(
                        argv, exe, size, limit, args.turns, args.measure_seconds,
                        args.rx_frac, args.ry_frac, args.timeout, None,
                    )
                except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as e:
                    print(f"Error: {scene_name} {variant.name}: {e}", file=sys.stderr)
                    return 1
                assert raw is not None
                timed = annotate_time(raw)
                if not timed:
                    print(f"Error: {scene_name} {variant.name}: no frame stats", file=sys.stderr)
                    return 1
                rows = measured_records(timed, args.warmup_seconds, args.measure_seconds)
                if not rows:
                    print(f"Error: {scene_name} {variant.name}: no frames inside the measure window", file=sys.stderr)
                    return 1
                if len(timed) >= SAFETY_FRAMES - 2:
                    yellow(f"{scene_name} {variant.name}: упёрлись в {SAFETY_FRAMES} кадров, окно не закрылось вовремя")
                write_jsonl(frames_dir / f"{scene_name}__{variant.name}.jsonl", timed)
                log_span(scene_name, variant.name, rows)
                writer.writerow({
                    "scene_name": scene_name,
                    "oc_type": variant.name,
                    "mean_gpu_rendering_time_ms": format_csv_numeric(mean_of(rows, "gpu_rendering_time_ms")),
                    "mean_occlusion_culling_accuracy": format_csv_numeric(
                        mean_of(rows, "occlusion_culling_accuracy")
                    ),
                    "n_frames": str(len(rows)),
                })
                summary_file.flush()

            if args.preview:
                preview_variant = by_name[args.preview_variant]
                argv, exe = variant_argv(args, scene, model, preview_variant, "perf")
                mp4 = out_dir / "preview" / f"{scene_name}.mp4"
                print(f"  preview {preview_variant.name} {size[0]}x{size[1]} (stats discarded)", file=sys.stderr)
                print_cmd(argv)
                try:
                    run_in_xvfb(
                        argv, exe, size, limit, args.turns, args.measure_seconds,
                        args.rx_frac, args.ry_frac, args.timeout, mp4,
                    )
                except (OSError, RuntimeError, subprocess.TimeoutExpired) as e:
                    yellow(f"preview пропущен: {e}")

    print(f"Wrote {out_dir}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""
Dynamic occlusion-culling bench.

The exe is unchanged. Each variant renders in its own Xvfb. A real cursor
(XTest) walks an ellipse for warmup_seconds + measure_seconds. During the
measure window the cursor completes `turns` revolutions (default 2.5).
A slower algorithm produces fewer frames over the same wall time.

--preset=accuracy reads the gbuffer and records occlusion accuracy.
--preset=perf does not, so its frame times have no gbuffer-read cost.
With no --preset the script runs both and writes a combined summary.csv
(perf times, accuracy from the accuracy preset). --run-number is the perf
repeat count. --accuracy-run, when set, is the accuracy repeat count
instead of --run-number. Summary std_* columns are the sample standard
deviation of the per-run means (blank when a preset ran once). Per-frame
t_sec is the sum of cpu_time_ms, so the plot x-axis is time, not a shared
frame index.

  ./scripts/bench_oc_types_dynamic_scenes.py default_scenes.json --preview
  ./scripts/bench_oc_types_dynamic_scenes.py default_scenes.json --dry-run
  ./scripts/bench_oc_types_dynamic_scenes.py default_scenes.json --preset=perf
  ./scripts/bench_oc_types_dynamic_scenes.py default_scenes.json --run-number 20 --accuracy-run 3 --measure-seconds 30

--orbit-speed is a JSON object of scene_name -> turns_scale. The scale
multiplies --turns (0.5 is twice slower). Keys starting with _ are ignored.
Scene names are {scene_id}_{camera_hash8}, same as the preview filenames.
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
FIRST_FRAME_TIMEOUT = 180.0
READ_GBUF_WARNING = (
    "Frame times for --preset=accuracy come from the same run as accuracy (--read-gbuf).\n"
    "The gbuffer read is part of the frame cost. Ratios between algorithms\n"
    "on these times are usable; absolute times are not."
)
BOTH_PRESETS_WARNING = (
    READ_GBUF_WARNING + "\n"
    "This run also measures --preset=perf without --read-gbuf.\n"
    "summary.csv uses perf frame times and accuracy from the accuracy preset."
)

_PRESET_ALIASES = {
    "acc": "accuracy",
    "accuracy": "accuracy",
    "perf": "perf",
    "performance": "perf",
}
TIME_METRICS = (
    "gpu_rendering_time_ms",
    "occlusion_culling_gpu_time_ms",
    "gpu_models_time_ms",
)
ACC_METRICS = ("occlusion_culling_accuracy",)


def mean_std_fields(prefix: str, metrics: tuple[str, ...]) -> list[str]:
    fields: list[str] = []
    for metric in metrics:
        fields.append(f"{prefix}mean_{metric}")
        fields.append(f"{prefix}std_{metric}")
    return fields


SUMMARY_FIELDS = [
    "scene_name",
    "oc_type",
    "preset",
    *mean_std_fields("", TIME_METRICS),
    *mean_std_fields("", ACC_METRICS),
    "n_frames",
    "n_runs",
]
COMBINED_FIELDS = [
    "scene_name",
    "oc_type",
    *mean_std_fields("perf_", TIME_METRICS),
    "perf_n_frames",
    "perf_n_runs",
    *mean_std_fields("acc_", ("gpu_rendering_time_ms", *ACC_METRICS)),
    "acc_n_frames",
    "acc_n_runs",
]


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
        self.lib.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
        self.lib.XInternAtom.restype = ctypes.c_ulong
        self.lib.XSendEvent.argtypes = [
            ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_long, ctypes.c_void_p,
        ]
        self.lib.XSendEvent.restype = ctypes.c_int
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

    def request_close(self, win: int) -> None:
        # WM_DELETE_WINDOW makes GLFW set shouldClose. xdotool windowclose
        # destroys the X window instead, and the renderer then sticks in Vulkan.
        class _XClientMessage(ctypes.Structure):
            _fields_ = [
                ("type", ctypes.c_int),
                ("serial", ctypes.c_ulong),
                ("send_event", ctypes.c_int),
                ("display", ctypes.c_void_p),
                ("window", ctypes.c_ulong),
                ("message_type", ctypes.c_ulong),
                ("format", ctypes.c_int),
                ("data", ctypes.c_long * 5),
            ]

        ev = _XClientMessage()
        ev.type = 33  # ClientMessage
        ev.display = self.dpy
        ev.window = win
        ev.message_type = self.lib.XInternAtom(self.dpy, b"WM_PROTOCOLS", 0)
        ev.format = 32
        ev.data[0] = self.lib.XInternAtom(self.dpy, b"WM_DELETE_WINDOW", 0)
        if self.lib.XSendEvent(self.dpy, win, 0, 0, ctypes.byref(ev)) == 0:
            raise RuntimeError(f"XSendEvent(WM_DELETE_WINDOW) failed for window {win}")
        self.lib.XFlush(self.dpy)


def wait_rendered_frame(stats_path: Path, proc: subprocess.Popen, timeout: float) -> None:
    """Block until stats contain the dummy record and one completed frame.

    The window is mapped before the first frame finishes. A new shader variant
    can spend that frame compiling, and closing during it leaves only the dummy stat.
    """
    deadline = time.perf_counter() + timeout
    announced = False
    while True:
        if proc.poll() is not None:
            raise RuntimeError(f"renderer exited before a frame was recorded (code {proc.returncode})")
        n = 0
        if stats_path.is_file():
            try:
                n = stats_path.read_text(encoding="utf-8").count('"frame_number"')
            except OSError:
                n = 0
        if n >= 2:
            return
        if not announced and time.perf_counter() + timeout - deadline > 0.5:
            print("  waiting for the first rendered frame", file=sys.stderr, flush=True)
            announced = True
        if time.perf_counter() > deadline:
            raise RuntimeError("timed out waiting for the first rendered frame")
        time.sleep(0.05)


def load_stats(path: Path) -> list[dict[str, Any]]:
    text = path.read_text(encoding="utf-8")
    try:
        return parse_concat_json_objects(text)
    except json.JSONDecodeError:
        # A killed renderer can tear the last object.
        last = text.rfind("}")
        if last < 0:
            raise
        return parse_concat_json_objects(text[: last + 1])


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


def mean_numbers(xs: list[float]) -> float:
    return sum(xs) / len(xs) if xs else float("nan")


def sample_std(xs: list[float]) -> float:
    """Sample standard deviation of per-run means. Blank (nan) for a single run."""
    n = len(xs)
    if n < 2:
        return float("nan")
    center = sum(xs) / n
    return math.sqrt(sum((x - center) ** 2 for x in xs) / (n - 1))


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
    if shutil_which("Xvfb") is None:
        raise RuntimeError("need Xvfb")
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
        wait_rendered_frame(stats_path, proc, FIRST_FRAME_TIMEOUT)
        if mp4 is not None:
            # Grab only the orbit. Starting earlier records model load; leaving
            # ffmpeg up through process shutdown pads the file with a frozen tail.
            mp4.parent.mkdir(parents=True, exist_ok=True)
            ffmpeg = subprocess.Popen(
                [
                    "ffmpeg", "-y", "-loglevel", "error",
                    "-f", "x11grab", "-draw_mouse", "0",
                    "-framerate", "30",
                    "-video_size", f"{width}x{height}",
                    "-t", f"{seconds:.3f}",
                    "-i", display,
                    "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    str(mp4),
                ],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        drive_cursor(disp, (x, y, w, h), seconds, turns, measure, rx_frac, ry_frac)
        if ffmpeg is not None:
            try:
                ffmpeg.wait(timeout=5)
            except subprocess.TimeoutExpired:
                ffmpeg.send_signal(signal.SIGINT)
                try:
                    ffmpeg.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    ffmpeg.kill()
            ffmpeg = None
        try:
            disp.request_close(_win)
        except RuntimeError as exc:
            print(f"  warning: {exc}", file=sys.stderr)
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            # Some variants keep presenting after WM_DELETE_WINDOW. Stats are
            # already flushed per frame, so stop the process and keep them.
            print("  warning: renderer kept running after close; stopped it and kept stats", file=sys.stderr)
            stop_proc(proc)
        stderr_thread.join(timeout=2)
        if proc.returncode not in (0, -15, -9, None):
            err = "".join(err_parts)[-800:]
            raise RuntimeError(f"exit {proc.returncode}\n{err}")
        if mp4 is not None:
            return None
        if not stats_path.is_file():
            raise RuntimeError(f"missing {stats_path}")
        return load_stats(stats_path)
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


def load_orbit_scales(path: Path) -> dict[str, float]:
    """scene_name -> multiplier on --turns. Keys starting with _ are comments."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"{path}: expected an object of scene_name -> turns_scale")
    out: dict[str, float] = {}
    for key, value in raw.items():
        if not isinstance(key, str) or key.startswith("_"):
            continue
        if isinstance(value, dict):
            value = value.get("turns_scale")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{path}: {key}: turns_scale must be a positive number")
        scale = float(value)
        if not scale > 0:
            raise ValueError(f"{path}: {key}: turns_scale must be positive")
        out[key] = scale
    return out


def scene_turns(scene_name: str, base_turns: float, scales: dict[str, float]) -> float:
    return base_turns * scales.get(scene_name, 1.0)


def log_span(scene_name: str, variant: str, rows: list[dict[str, Any]], run_index: int, run_number: int) -> None:
    tag = f"{scene_name} {variant}"
    if run_number > 1:
        tag += f" run {run_index + 1}/{run_number}"
    if not rows:
        print(f"  {tag}: no measured frames", file=sys.stderr)
        return
    ts = [float(r["t_sec"]) for r in rows]
    print(
        f"  {tag}: frames={len(rows)} t=[{min(ts):.3f}, {max(ts):.3f}]",
        file=sys.stderr,
    )


def normalize_preset(value: str) -> str:
    key = value.lower()
    if key not in _PRESET_ALIASES:
        raise argparse.ArgumentTypeError(
            f"invalid preset {value!r} (expected accuracy, acc, perf, or performance)"
        )
    return _PRESET_ALIASES[key]


def selected_presets(value: str | None) -> list[str]:
    if value is None:
        return ["accuracy", "perf"]
    return [normalize_preset(value)]


def runs_for(preset: str, args: argparse.Namespace) -> int:
    """Perf uses --run-number. Accuracy uses --accuracy-run when that flag is set."""
    if preset == "accuracy" and args.accuracy_run is not None:
        return args.accuracy_run
    return args.run_number


def collect_variant(
    argv: list[str],
    exe: Path,
    size: tuple[int, int],
    scene_name: str,
    variant_name: str,
    preset: str,
    frames_dir: Path,
    *,
    limit: float,
    turns: float,
    measure: float,
    warmup: float,
    rx_frac: float,
    ry_frac: float,
    timeout: float | None,
    run_number: int,
) -> dict[str, float]:
    samples: dict[str, list[float]] = {metric: [] for metric in TIME_METRICS}
    if preset == "accuracy":
        for metric in ACC_METRICS:
            samples[metric] = []
    frame_counts: list[int] = []
    for run_index in range(run_number):
        tag = f"{scene_name} {variant_name} {preset} run {run_index + 1}"
        try:
            raw = run_in_xvfb(
                argv, exe, size, limit, turns, measure,
                rx_frac, ry_frac, timeout, None,
            )
        except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as e:
            raise RuntimeError(f"{tag}: {e}") from e
        assert raw is not None
        timed = annotate_time(raw)
        if not timed:
            raise RuntimeError(f"{tag}: no frame stats")
        rows = measured_records(timed, warmup, measure)
        if not rows:
            raise RuntimeError(f"{tag}: no frames inside the measure window")
        if len(timed) >= SAFETY_FRAMES - 2:
            yellow(f"{tag}: hit the {SAFETY_FRAMES}-frame fuse; window did not close in time")
        write_jsonl(frames_dir / frame_log_name(scene_name, variant_name, run_index, run_number), timed)
        log_span(scene_name, f"{variant_name} {preset}", rows, run_index, run_number)
        for metric in samples:
            samples[metric].append(mean_of(rows, metric))
        frame_counts.append(len(rows))
    stats: dict[str, float] = {"n_frames": mean_numbers([float(n) for n in frame_counts]), "n_runs": float(run_number)}
    for metric, values in samples.items():
        stats[f"mean_{metric}"] = mean_numbers(values)
        stats[f"std_{metric}"] = sample_std(values)
    log_variant_stats(scene_name, variant_name, preset, stats)
    return stats


def format_pm(stats: dict[str, float], metric: str) -> str:
    mean = stats.get(f"mean_{metric}")
    if mean is None:
        return ""
    std = stats.get(f"std_{metric}", float("nan"))
    text = format_csv_numeric(mean)
    if std == std:
        text += f" ± {format_csv_numeric(std)}"
    return text


def log_variant_stats(scene_name: str, variant_name: str, preset: str, stats: dict[str, float]) -> None:
    parts = [
        f"gpu {format_pm(stats, 'gpu_rendering_time_ms')} ms",
        f"cull {format_pm(stats, 'occlusion_culling_gpu_time_ms')} ms",
        f"models {format_pm(stats, 'gpu_models_time_ms')} ms",
    ]
    if "mean_occlusion_culling_accuracy" in stats:
        parts.append(f"acc {format_pm(stats, 'occlusion_culling_accuracy')}")
    n_runs = int(stats["n_runs"])
    print(
        f"  {scene_name} {variant_name} {preset}: {', '.join(parts)} ({n_runs} runs)",
        file=sys.stderr,
    )


def _put_mean_std(row: dict[str, str], prefix: str, stats: dict[str, float], metrics: tuple[str, ...]) -> None:
    for metric in metrics:
        for kind in ("mean", "std"):
            key = f"{kind}_{metric}"
            row[f"{prefix}{key}"] = format_csv_numeric(stats[key]) if key in stats else ""


def summary_row(scene_name: str, variant_name: str, preset: str, stats: dict[str, float]) -> dict[str, str]:
    row = {
        "scene_name": scene_name,
        "oc_type": variant_name,
        "preset": preset,
        "n_frames": format_csv_numeric(stats["n_frames"]),
        "n_runs": str(int(stats["n_runs"])),
    }
    _put_mean_std(row, "", stats, TIME_METRICS + ACC_METRICS)
    return row


def combined_row(scene_name: str, variant_name: str, results: dict[str, dict[str, float]]) -> dict[str, str]:
    acc = results["accuracy"]
    perf = results["perf"]
    row = {
        "scene_name": scene_name,
        "oc_type": variant_name,
        "perf_n_frames": format_csv_numeric(perf["n_frames"]),
        "perf_n_runs": str(int(perf["n_runs"])),
        "acc_n_frames": format_csv_numeric(acc["n_frames"]),
        "acc_n_runs": str(int(acc["n_runs"])),
    }
    _put_mean_std(row, "perf_", perf, TIME_METRICS)
    _put_mean_std(row, "acc_", acc, ("gpu_rendering_time_ms", *ACC_METRICS))
    return row


def frame_log_name(scene_name: str, variant: str, run_index: int, run_number: int) -> str:
    if run_number == 1:
        return f"{scene_name}__{variant}.jsonl"
    width = max(2, len(str(run_number - 1)))
    return f"{scene_name}__{variant}__r{run_index:0{width}d}.jsonl"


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
    p.add_argument(
        "--run-number",
        type=int,
        default=1,
        help="Repeats per scene and variant for perf (and for accuracy, unless --accuracy-run is set)",
    )
    p.add_argument(
        "--accuracy-run",
        type=int,
        default=None,
        help="Accuracy repeats. When set, --run-number applies only to perf",
    )
    p.add_argument("--turns", type=float, default=2.5, help="Cursor revolutions during the measure window")
    p.add_argument(
        "--orbit-speed",
        type=Path,
        default=None,
        help="JSON of scene_name -> turns_scale (multiplies --turns; 0.5 is twice slower). "
        "Path or name under bench_configs/",
    )
    p.add_argument("--rx-frac", type=float, default=0.18)
    p.add_argument("--ry-frac", type=float, default=0.12)
    p.add_argument("--timeout", type=float, default=None, help="Seconds to wait for the window, including model load")
    p.add_argument("--preview", action="store_true", help="Also record the xvfb window of one hiz run")
    p.add_argument("--preview-only", action="store_true", help="Record the preview and skip the measured runs")
    p.add_argument("--preview-variant", default="hiz")
    p.add_argument(
        "--preset",
        type=normalize_preset,
        default=None,
        help="accuracy (--read-gbuf) or perf. Default: both, plus a combined summary.csv",
    )
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()

    if args.simple_bench_exe is None:
        args.simple_bench_exe = default_simple_bench_exe(args.exe)
    if not (args.warmup_seconds >= 0 and args.measure_seconds > 0 and args.turns > 0):
        print("Error: warmup >= 0, measure > 0, turns > 0", file=sys.stderr)
        return 1
    if args.run_number < 1:
        print("Error: --run-number must be >= 1", file=sys.stderr)
        return 1
    if args.accuracy_run is not None and args.accuracy_run < 1:
        print("Error: --accuracy-run must be >= 1", file=sys.stderr)
        return 1
    if args.rx_frac < 0 or args.ry_frac < 0:
        print("Error: orbit radii must be non-negative", file=sys.stderr)
        return 1

    try:
        scenes_path = resolve_bench_config(args.config)
        scenes = load_scenes(scenes_path)
        variants = load_oc_variants(args.msoc_params_config.resolve())
        orbit_scales: dict[str, float] = {}
        orbit_speed_path: Path | None = None
        if args.orbit_speed is not None:
            orbit_speed_path = resolve_bench_config(args.orbit_speed)
            orbit_scales = load_orbit_scales(orbit_speed_path)
    except (OSError, json.JSONDecodeError, ValueError, TypeError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1

    if args.preview_only:
        args.preview = True
    presets = selected_presets(args.preset)
    if args.accuracy_run is not None and "accuracy" not in presets:
        print("Error: --accuracy-run needs the accuracy preset; omit --preset or pass --preset=accuracy", file=sys.stderr)
        return 1
    by_name = {v.name: v for v in variants}
    if args.preview and args.preview_variant not in by_name:
        print(f"Error: --preview-variant {args.preview_variant!r} is not a known oc variant", file=sys.stderr)
        return 1

    if not args.preview_only:
        if presets == ["accuracy", "perf"]:
            yellow(BOTH_PRESETS_WARNING)
        elif "accuracy" in presets:
            yellow(READ_GBUF_WARNING)
    limit = args.warmup_seconds + args.measure_seconds
    names = ", ".join(v.name for v in variants)
    preset_label = "full" if presets == ["accuracy", "perf"] else presets[0]
    scene_names = [
        f"{scene.scene_id}_{camera_hash8(scene.scene_id, scene.camera)}" for scene in scenes
    ]
    unknown_speed = sorted(set(orbit_scales) - set(scene_names))
    if unknown_speed:
        yellow("orbit-speed keys match no scene: " + ", ".join(unknown_speed))
    speed_note = f", orbit-speed={orbit_speed_path.name}" if orbit_speed_path is not None else ""
    print(
        f"dynamic oc bench: {len(variants)} variants ({names}), preset={preset_label}, "
        f"warmup={args.warmup_seconds}s measure={args.measure_seconds}s turns={args.turns}{speed_note}, "
        f"runs={', '.join(f'{preset}:{runs_for(preset, args)}' for preset in presets)}, "
        f"cursor via XTest, scenes={scenes_path.name}, preview={args.preview}",
        file=sys.stderr,
    )

    if args.dry_run:
        assets = args.assets_base.resolve()
        for scene, scene_name in zip(scenes, scene_names, strict=True):
            model = resolve_model_path(scene, assets)
            w, h = parse_resolution(scene, args.resolution)
            turns = scene_turns(scene_name, args.turns, orbit_scales)
            print(f"scene {scene_name} turns={turns:g}", file=sys.stderr)
            if not args.preview_only:
                for variant in variants:
                    for preset in presets:
                        argv, _exe = variant_argv(args, scene, model, variant, preset)
                        print(
                            f"  # preset={preset} Xvfb {w}x{h}, XTest ellipse {turns:g} turns "
                            f"over {args.measure_seconds}s measure, total {limit}s, "
                            f"repeated {runs_for(preset, args)} times, then WM_DELETE_WINDOW",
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
    both = preset_label == "full"
    frames_dirs = {
        preset: (out_dir / preset / "frames" if both else out_dir / "frames")
        for preset in presets
    }
    if not args.preview_only:
        for path in frames_dirs.values():
            path.mkdir(parents=True, exist_ok=True)

    def manifest_for(preset_name: str) -> dict[str, Any]:
        if both and preset_name == "full":
            note = (
                "summary.csv joins both presets: perf_ columns are frame times without --read-gbuf, "
                "acc_ columns are from the accuracy preset. Means are the mean of per-run means. "
                "std_ columns are the sample standard deviation of those per-run means. "
                "t_sec is summed cpu_time_ms."
            )
        elif preset_name == "accuracy":
            note = (
                "gpu_rendering_time_ms is from the --read-gbuf run; t_sec is summed cpu_time_ms; "
                "summary means are the mean of per-run means; std_ is their sample standard deviation"
            )
        else:
            note = (
                "gpu_rendering_time_ms is from a perf run without --read-gbuf; "
                "t_sec is summed cpu_time_ms; summary means are the mean of per-run means; "
                "std_ is their sample standard deviation"
            )
        counted = runs_for("perf" if preset_name == "full" else preset_name, args)
        return {
            "scenes_config": str(scenes_path),
            "preset": preset_name,
            "warmup_seconds": args.warmup_seconds,
            "measure_seconds": args.measure_seconds,
            "orbit_turns": args.turns,
            "orbit_speed": str(orbit_speed_path) if orbit_speed_path is not None else None,
            "orbit_turns_by_scene": {
                name: scene_turns(name, args.turns, orbit_scales) for name in scene_names
            },
            "rx_frac": args.rx_frac,
            "ry_frac": args.ry_frac,
            "limit_seconds": limit,
            "run_number": counted,
            "accuracy_run": runs_for("accuracy", args) if "accuracy" in presets else None,
            "mouse": "xtest",
            "variants": [v.name for v in variants],
            "preview": args.preview,
            "preview_variant": args.preview_variant if args.preview else None,
            "note": note,
        }

    def write_manifest(path: Path, preset_name: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(manifest_for(preset_name), indent=2) + "\n", encoding="utf-8")

    write_manifest(out_dir / "manifest.json", preset_label)
    if both:
        for preset in presets:
            write_manifest(out_dir / preset / "manifest.json", preset)

    assets = args.assets_base.resolve()
    summary_files: list[Any] = []
    try:
        writers: dict[str, csv.DictWriter] = {}
        for preset in presets:
            summary_path = out_dir / preset / "summary.csv" if both else out_dir / "summary.csv"
            summary_path.parent.mkdir(parents=True, exist_ok=True)
            handle = summary_path.open("w", newline="", encoding="utf-8")
            summary_files.append(handle)
            writers[preset] = csv.DictWriter(handle, fieldnames=SUMMARY_FIELDS)
            writers[preset].writeheader()
            handle.flush()
        combined_writer: csv.DictWriter | None = None
        if both:
            combined_handle = (out_dir / "summary.csv").open("w", newline="", encoding="utf-8")
            summary_files.append(combined_handle)
            combined_writer = csv.DictWriter(combined_handle, fieldnames=COMBINED_FIELDS)
            combined_writer.writeheader()
            combined_handle.flush()

        for scene in scenes:
            model = resolve_model_path(scene, assets)
            scene_name = f"{scene.scene_id}_{camera_hash8(scene.scene_id, scene.camera)}"
            turns = scene_turns(scene_name, args.turns, orbit_scales)
            size = parse_resolution(scene, args.resolution)
            print(f"scene {scene_name} turns={turns:g}", file=sys.stderr)
            if not args.preview_only:
                for variant in variants:
                    results: dict[str, dict[str, float]] = {}
                    for preset in presets:
                        argv, exe = variant_argv(args, scene, model, variant, preset)
                        print_cmd(argv)
                        try:
                            results[preset] = collect_variant(
                                argv, exe, size, scene_name, variant.name, preset, frames_dirs[preset],
                                limit=limit, turns=turns, measure=args.measure_seconds,
                                warmup=args.warmup_seconds, rx_frac=args.rx_frac, ry_frac=args.ry_frac,
                                timeout=args.timeout, run_number=runs_for(preset, args),
                            )
                        except RuntimeError as e:
                            print(f"Error: {e}", file=sys.stderr)
                            return 1
                        writers[preset].writerow(
                            summary_row(scene_name, variant.name, preset, results[preset])
                        )
                        summary_files[presets.index(preset)].flush()
                    if combined_writer is not None:
                        combined_writer.writerow(
                            combined_row(scene_name, variant.name, results)
                        )
                        summary_files[-1].flush()

            if args.preview:
                preview_variant = by_name[args.preview_variant]
                argv, exe = variant_argv(args, scene, model, preview_variant, "perf")
                mp4 = out_dir / "preview" / f"{scene_name}.mp4"
                print(f"  preview {preview_variant.name} {size[0]}x{size[1]} (stats discarded)", file=sys.stderr)
                print_cmd(argv)
                try:
                    run_in_xvfb(
                        argv, exe, size, limit, turns, args.measure_seconds,
                        args.rx_frac, args.ry_frac, args.timeout, mp4,
                    )
                except (OSError, RuntimeError, subprocess.TimeoutExpired) as e:
                    yellow(f"preview skipped: {e}")
    finally:
        for handle in summary_files:
            handle.close()

    print(f"Wrote {out_dir}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

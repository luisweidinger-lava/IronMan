#!/usr/bin/env python3
"""
Listen for two claps on the default microphone, then:
1) Set macOS output volume to 100
2) Open Visual Studio Code
3) Open and play a YouTube Shorts URL in the default browser

Usage:
  python3 clap_launch.py

Dependencies:
  pip install numpy sounddevice
"""

from __future__ import annotations

import subprocess
import sys
import time
import urllib.request
import webbrowser
from collections import deque
from datetime import datetime
from pathlib import Path
from threading import Event

import numpy as np
import sounddevice as sd

VIDEO_ID = "MGVQ5WMCjUg"
VIDEO_START_SECONDS = 1
YOUTUBE_URL = (
    f"https://www.youtube.com/watch?v={VIDEO_ID}"
    f"&autoplay=1&start={VIDEO_START_SECONDS}&t={VIDEO_START_SECONDS}s"
)
SAMPLE_RATE = 44100
BLOCKSIZE = 1024

# Tune this if needed. Lower = more sensitive.
CLAP_THRESHOLD = 0.14
CLAP_COOLDOWN_SECONDS = 0.10
DOUBLE_CLAP_WINDOW_SECONDS = 2.00
MIN_DOUBLE_CLAP_GAP_SECONDS = 0.05
DEBUG = True


def debug_log(message: str) -> None:
    if not DEBUG:
        return
    now = datetime.now().strftime("%H:%M:%S")
    print(f"[DEBUG {now}] {message}")


def run_cmd(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    debug_log(f"Running: {' '.join(cmd)}")
    try:
        result = subprocess.run(
            cmd,
            check=False,
            text=True,
            capture_output=True,
        )
    except FileNotFoundError as exc:
        debug_log(f"Command not found: {exc}")
        return subprocess.CompletedProcess(
            args=cmd,
            returncode=127,
            stdout="",
            stderr=str(exc),
        )
    debug_log(f"Return code: {result.returncode}")
    if result.stdout.strip():
        debug_log(f"stdout: {result.stdout.strip()}")
    if result.stderr.strip():
        debug_log(f"stderr: {result.stderr.strip()}")
    return result


def warm_up_youtube_connection() -> None:
    # Best-effort warm-up: reduce first-load latency by pre-establishing network path.
    try:
        debug_log("Warming up YouTube connection...")
        req = urllib.request.Request(
            "https://www.youtube.com/generate_204",
            headers={"User-Agent": "Mozilla/5.0"},
        )
        with urllib.request.urlopen(req, timeout=2.5) as resp:
            debug_log(f"YouTube warm-up status: {resp.status}")
    except Exception as exc:
        debug_log(f"YouTube warm-up skipped/failed: {exc}")


def run_actions() -> None:
    # Set system output volume to maximum (macOS: 0-100).
    run_cmd(
        ["osascript", "-e", "set volume output volume 100"],
    )

    # Open YouTube first.
    yt_result = run_cmd(["open", YOUTUBE_URL])
    if yt_result.returncode != 0:
        debug_log("open URL failed; trying python webbrowser fallback.")
        wb_ok = webbrowser.open(YOUTUBE_URL, new=2, autoraise=True)
        debug_log(f"webbrowser.open returned: {wb_ok}")

    # Some browsers block autoplay with sound; send a play toggle once loaded.
    time.sleep(2.0)
    run_cmd(
        [
            "osascript",
            "-e",
            'tell application "System Events" to keystroke "k"',
        ],
    )

    # Open the current IronMan folder in VS Code, then bring VS Code to front.
    ironman_dir = str(Path(__file__).resolve().parent)
    code_result = run_cmd(["code", "-n", ironman_dir])
    if code_result.returncode != 0:
        debug_log("`code` CLI failed/unavailable; trying app-open fallback.")
        run_cmd(["open", "-a", "Visual Studio Code", ironman_dir])

    run_cmd(["osascript", "-e", 'tell application "Visual Studio Code" to activate'])
    time.sleep(0.8)
    run_cmd(
        [
            "osascript",
            "-e",
            'tell application "System Events" to keystroke "f" using {control down, command down}',
        ],
    )


def listen_for_double_clap() -> None:
    clap_times: deque[float] = deque(maxlen=2)
    last_clap_time = 0.0
    launch_event = Event()

    def audio_callback(indata, frames, time_info, status):  # noqa: ANN001
        nonlocal last_clap_time

        if status:
            print(f"Audio status: {status}", file=sys.stderr)

        now = time.monotonic()
        peak = float(np.max(np.abs(indata)))

        if peak >= CLAP_THRESHOLD and (now - last_clap_time) >= CLAP_COOLDOWN_SECONDS:
            last_clap_time = now
            clap_times.append(now)
            count = len(clap_times)
            print(f"Clap detected ({count}/2, peak={peak:.3f}).")
            if count == 1:
                print("Waiting for second clap...")

            if len(clap_times) == 2:
                gap = clap_times[1] - clap_times[0]
                print(f"Clap gap: {gap:.2f}s")
                if MIN_DOUBLE_CLAP_GAP_SECONDS <= gap <= DOUBLE_CLAP_WINDOW_SECONDS:
                    print("Double clap detected.")
                    launch_event.set()
                else:
                    print("Second clap outside allowed window, resetting.")
                    clap_times.clear()
                    clap_times.append(now)

    print("Listening... Clap twice to trigger.")
    print(
        "Tip: if claps are missed, reduce CLAP_THRESHOLD slightly in the script "
        f"(current={CLAP_THRESHOLD})."
    )
    print(f"Double-clap window: {MIN_DOUBLE_CLAP_GAP_SECONDS:.2f}s to {DOUBLE_CLAP_WINDOW_SECONDS:.2f}s")
    print(f"Video start time: 0:{VIDEO_START_SECONDS:02d}")
    warm_up_youtube_connection()
    with sd.InputStream(
        samplerate=SAMPLE_RATE,
        channels=1,
        dtype="float32",
        blocksize=BLOCKSIZE,
        callback=audio_callback,
    ):
        while True:
            if launch_event.is_set():
                print("Launching actions...")
                run_actions()
                break
            sd.sleep(200)


if __name__ == "__main__":
    try:
        listen_for_double_clap()
    except KeyboardInterrupt:
        print("\nStopped.")
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)

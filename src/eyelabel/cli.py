"""Command line: ``eyelabel``.

    eyelabel --version
    eyelabel info [--settings eyelabel.toml] [recording.mat]

The labelling window is added in a later step and will be the default action.
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

from eyelabel import __version__
from eyelabel.errors import EyeLabelError
from eyelabel.kinematics import compute_kinematics
from eyelabel.recording import load_recording
from eyelabel.settings import Settings
from eyelabel.windowing import WindowLayout

DEFAULT_SETTINGS_FILE = "eyelabel.toml"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="eyelabel", description="Hand-label eye-movement events on Tobii gaze recordings."
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("-v", "--verbose", action="store_true", help="show progress messages")
    commands = parser.add_subparsers(dest="command", required=True)

    info = commands.add_parser("info", help="summarise a recording without opening a window")
    info.add_argument("recording", nargs="?", type=Path, help="recording .mat file")
    info.add_argument(
        "--settings",
        type=Path,
        help=f"settings file (default: {DEFAULT_SETTINGS_FILE} in the current folder, if present)",
    )
    info.set_defaults(run=_run_info)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(levelname)s: %(message)s",
    )
    try:
        return int(args.run(args))
    except EyeLabelError as exc:
        print(f"eyelabel: {exc}", file=sys.stderr)
        return 2


def load_settings(settings_file: Path | None, recording: Path | None = None) -> Settings:
    """Settings from the given file, else from eyelabel.toml here, else the defaults."""
    if settings_file is None and Path(DEFAULT_SETTINGS_FILE).is_file():
        settings_file = Path(DEFAULT_SETTINGS_FILE)
    settings = Settings() if settings_file is None else Settings.from_toml(settings_file)
    if recording is not None:
        settings = replace(settings, data_file=recording)
    return settings


def _run_info(args: argparse.Namespace) -> int:
    settings = load_settings(args.settings, args.recording)
    recording = load_recording(settings)
    kinematics = compute_kinematics(recording, settings)
    layout = WindowLayout.from_settings(recording.n_samples, recording.sampling_rate, settings)
    m = kinematics.measurements
    print(recording.summary())
    print(f"duration      {recording.duration:.1f} s")
    print(f"eye           {recording.eye}")
    print(f"windows       {layout.count} of {settings.window_seconds:g} s")
    print(
        f"screen        {m.monitor_width_cm:g} x {m.monitor_height_cm:g} cm at "
        f"{m.eye_monitor_distance_cm:g} cm ({m.theta_x_deg:.1f} x {m.theta_y_deg:.1f} deg, "
        f"{m.degree_conversion})"
    )
    print(f"filter        Savitzky-Golay, order {m.sgolay_order}, {m.sgolay_window} samples")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

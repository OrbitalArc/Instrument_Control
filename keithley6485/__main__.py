
"""CLI for Keithley 6485: read, stream, plot, and SCPI utilities."""
from __future__ import annotations

import argparse
import csv
import sys
import time
from collections import deque
from pathlib import Path

import pyvisa

from .arguments import add_connection_arguments, open_meter

CSV_HEADER = ["timestamp_utc", "amperes", "raw"]
UNIT_SCALE = {"A": 1.0, "nA": 1e9, "pA": 1e12}


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Keithley 6485 picoammeter CLI"
    )
    add_connection_arguments(parser)
    sub = parser.add_subparsers(dest="action", required=True)

    for name in ("ports", "id", "error", "reset", "clear"):
        sub.add_parser(name)

    for name in ("query", "write"):
        sub.add_parser(name).add_argument("scpi")

    cfg = sub.add_parser("configure")
    cfg.add_argument("--range", type=float, dest="range_amperes")
    cfg.add_argument("--nplc", type=float)
    cfg.add_argument("--filter", choices=["on", "off"])

    for name in ("read", "stream", "plot"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--prepare-trigger", action="store_true")
        cmd.add_argument(
            "--read-mode",
            choices=["fresh", "latest"],
            default="fresh"
        )

        if name in ("stream", "plot"):
            cmd.add_argument(
                "--interval",
                type=float,
                default=1.0,
                help="Requested seconds between readings (default: 1)"
            )
            cmd.add_argument(
                "--count",
                type=int,
                default=0,
                help="Maximum readings (0 means unlimited)"
            )
            cmd.add_argument(
                "--csv",
                type=Path,
                help="Append timestamped measurements to CSV"
            )
            cmd.add_argument(
                "--unit",
                choices=["A", "nA", "pA"],
                default="pA"
            )

        if name == "plot":
            cmd.add_argument(
                "--history",
                type=int,
                default=300,
                help="Maximum visible readings (default: 300)"
            )

    return parser


def format_reading(reading, unit: str) -> str:
    value = reading.amperes * UNIT_SCALE[unit]
    return f"{reading.timestamp_utc} | {value:.6f} {unit}"


def acquire(meter, args) -> None:
    """Shared acquisition and CSV path for stream and plot."""

    if args.interval <= 0:
        raise ValueError("--interval must be greater than zero")
    if args.count < 0:
        raise ValueError("--count cannot be negative")
    if args.action == "plot" and args.history < 2:
        raise ValueError("--history must be at least 2")

    # Import plotting dependencies only when needed.
    if args.action == "plot":
        import matplotlib.pyplot as plt

    if args.prepare_trigger:
        meter.prepare_immediate_reading()

    handle = None

    try:
        writer = None

        if args.csv:
            args.csv.parent.mkdir(parents=True, exist_ok=True)

            new_file = (
                not args.csv.exists()
                or args.csv.stat().st_size == 0
            )

            handle = args.csv.open(
                "a",
                newline="",
                encoding="utf-8"
            )
            writer = csv.writer(handle)

            if new_file:
                writer.writerow(CSV_HEADER)
                handle.flush()

        if args.action == "plot":
            xs = deque(maxlen=args.history)
            ys = deque(maxlen=args.history)

            fig, ax = plt.subplots()

            line, = ax.plot(
                [],
                [],
                label=f"Current ({args.unit})"
            )

            status = ax.text(
                0.02,
                0.97,
                "Starting...",
                transform=ax.transAxes,
                va="top"
            )

            ax.set(
                xlabel="Elapsed time (s)",
                ylabel=f"Current ({args.unit})",
                title="Keithley 6485 — Live Current"
            )

            ax.grid(True)
            ax.legend()
            plt.show(block=False)

        start = time.monotonic()
        next_read = start
        count = 0

        try:
            while not args.count or count < args.count:

                if args.action == "plot":
                    if not plt.fignum_exists(fig.number):
                        break

                # Acquire a measurement from the Keithley.
                measurement = meter.read_current(
                    mode=args.read_mode
                )

                print(
                    format_reading(measurement, args.unit),
                    flush=True
                )

                # Log the same measurement used by the plot.
                if writer:
                    writer.writerow([
                        measurement.timestamp_utc,
                        measurement.amperes,
                        measurement.raw
                    ])
                    handle.flush()

                # Update the graph without reopening it.
                if args.action == "plot":
                    xs.append(time.monotonic() - start)

                    value = (
                        measurement.amperes
                        * UNIT_SCALE[args.unit]
                    )
                    ys.append(value)

                    line.set_data(
                        list(xs),
                        list(ys)
                    )

                    ax.relim()
                    ax.autoscale_view()

                    status.set_text(
                        f"Current: {value:.6f} {args.unit}"
                    )

                    plt.pause(0.01)

                count += 1
                next_read += args.interval

                remaining = max(
                    0.0,
                    next_read - time.monotonic()
                )

                if args.action == "plot":
                    # Keep the graph responsive during delays.
                    while (
                        remaining > 0
                        and plt.fignum_exists(fig.number)
                    ):
                        plt.pause(min(0.1, remaining))
                        remaining = max(
                            0.0,
                            next_read - time.monotonic()
                        )

                elif remaining > 0:
                    time.sleep(remaining)

        except KeyboardInterrupt:
            print("\nAcquisition stopped.")

    finally:
        if handle:
            handle.close()


def main(argv=None) -> int:
    parser = make_parser()
    args = parser.parse_args(argv)

    try:
        if args.action == "ports":
            with pyvisa.ResourceManager(args.backend) as rm:
                for resource in rm.list_resources():
                    print(resource)
            return 0

        with open_meter(args) as meter:

            if args.action == "id":
                print(meter.identify())

            elif args.action == "error":
                print(meter.error())

            elif args.action == "reset":
                meter.reset()
                print("Reset command sent")

            elif args.action == "clear":
                meter.clear_status()
                print("Status cleared")

            elif args.action == "query":
                print(meter.query(args.scpi))

            elif args.action == "write":
                meter.write(args.scpi)
                print("Command sent")

            elif args.action == "configure":
                meter.configure_current(
                    range_amperes=args.range_amperes,
                    nplc=args.nplc,
                    filter_enabled=(
                        None
                        if args.filter is None
                        else args.filter == "on"
                    )
                )
                print("Configuration commands sent")

            elif args.action == "read":
                if args.prepare_trigger:
                    meter.prepare_immediate_reading()

                measurement = meter.read_current(
                    mode=args.read_mode
                )

                print(
                    f"{measurement.amperes:.9e} A | "
                    f"{measurement.picoamperes:.3f} pA"
                )

            elif args.action in ("stream", "plot"):
                acquire(meter, args)

        return 0

    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

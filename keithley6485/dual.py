
"""
Dual Keithley 6485 acquisition, plotting, and CSV logging.

Run from the InstrumentScripts root directory:

    py -m keithley6485.dual --ports COM4 COM5 read

    py -m keithley6485.dual --ports COM4 COM5 stream \
        --interval 0.5 --csv logs/dual.csv --prepare-trigger

    py -m keithley6485.dual --ports COM4 COM5 plot \
        --interval 0.5 --csv logs/dual.csv --prepare-trigger

Each meter has its own serial port and is queried concurrently.
Measurements are paired in one CSV row, but are not hardware-synchronized.
"""

from __future__ import annotations

import argparse
import csv
import sys
import time

from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path

from .driver import Keithley6485, Measurement


UNIT_SCALE = {
    "A": 1.0,
    "nA": 1e9,
    "pA": 1e12,
}

CSV_HEADER = [
    "sample",
    "elapsed_s",
    "keithley1_timestamp_utc",
    "keithley1_amperes",
    "keithley1_raw",
    "keithley2_timestamp_utc",
    "keithley2_amperes",
    "keithley2_raw",
    "delta_amperes",
]


@dataclass(frozen=True)
class DualMeasurement:
    sample: int
    elapsed_s: float
    meter1: Measurement
    meter2: Measurement

    @property
    def delta_amperes(self) -> float:
        return self.meter1.amperes - self.meter2.amperes

    def csv_row(self):
        return [
            self.sample,
            self.elapsed_s,
            self.meter1.timestamp_utc,
            self.meter1.amperes,
            self.meter1.raw,
            self.meter2.timestamp_utc,
            self.meter2.amperes,
            self.meter2.raw,
            self.delta_amperes,
        ]


def make_parser():
    parser = argparse.ArgumentParser(
        description="Dual Keithley 6485 acquisition"
    )

    parser.add_argument(
        "--ports",
        nargs=2,
        required=True,
        metavar=("METER1", "METER2"),
        help="Two independent serial ports, e.g. COM4 COM5",
    )

    parser.add_argument(
        "--baud",
        type=int,
        default=9600,
    )

    parser.add_argument(
        "--timeout",
        type=int,
        default=10000,
        help="VISA timeout in milliseconds",
    )

    parser.add_argument(
        "--backend",
        default="@py",
        help="PyVISA backend",
    )

    sub = parser.add_subparsers(
        dest="action",
        required=True,
    )

    for name in ("read", "stream", "plot"):
        cmd = sub.add_parser(name)

        cmd.add_argument(
            "--prepare-trigger",
            action="store_true",
            help="Configure both meters for immediate acquisition",
        )

        cmd.add_argument(
            "--read-mode",
            choices=["fresh", "latest"],
            default="fresh",
        )

        cmd.add_argument(
            "--unit",
            choices=["A", "nA", "pA"],
            default="pA",
        )

        if name in ("stream", "plot"):
            cmd.add_argument(
                "--interval",
                type=float,
                default=1.0,
                help="Requested seconds between paired readings",
            )

            cmd.add_argument(
                "--count",
                type=int,
                default=0,
                help="Number of paired readings; 0 = unlimited",
            )

            cmd.add_argument(
                "--csv",
                type=Path,
                help="CSV output path",
            )

        if name == "plot":
            cmd.add_argument(
                "--history",
                type=int,
                default=300,
                help="Maximum visible samples per graph",
            )

    return parser


class DualKeithley:
    """Manage two independent Keithley 6485 instruments."""

    def __init__(
        self,
        port1: str,
        port2: str,
        *,
        baud: int = 9600,
        timeout_ms: int = 10000,
        backend: str = "@py",
    ):
        if (
            Keithley6485.resource_name(port1).upper()
            == Keithley6485.resource_name(port2).upper()
        ):
            raise ValueError(
                "The two instruments must use different COM ports."
            )

        common = {
            "baud": baud,
            "timeout_ms": timeout_ms,
            "backend": backend,
        }

        self.meter1 = Keithley6485(port1, **common)
        self.meter2 = Keithley6485(port2, **common)

        self._stack = None
        self._executor = None

    def connect(self):
        if self._stack is not None:
            return self

        stack = ExitStack()
        executor = None

        try:
            stack.enter_context(self.meter1)
            stack.enter_context(self.meter2)

            executor = ThreadPoolExecutor(max_workers=2)

        except Exception:
            if executor is not None:
                executor.shutdown(wait=True)
            stack.close()
            raise

        self._stack = stack
        self._executor = executor

        return self

    def close(self):
        if self._executor is not None:
            self._executor.shutdown(wait=True)
            self._executor = None

        if self._stack is not None:
            self._stack.close()
            self._stack = None

    def __enter__(self):
        return self.connect()

    def __exit__(self, exc_type, exc, tb):
        self.close()

    def identify(self):
        return (
            self.meter1.identify(),
            self.meter2.identify(),
        )

    def prepare_immediate_reading(self):
        self.meter1.prepare_immediate_reading()
        self.meter2.prepare_immediate_reading()

    def read(self, mode="fresh"):
        """Query both instruments concurrently."""

        if self._executor is None:
            raise RuntimeError("Instruments are not connected.")

        future1 = self._executor.submit(
            self.meter1.read_current,
            mode=mode,
        )

        future2 = self._executor.submit(
            self.meter2.read_current,
            mode=mode,
        )

        # Both operations have already been submitted.
        # Waiting here does not serialize their acquisition.
        m1 = future1.result()
        m2 = future2.result()

        return m1, m2


def print_reading(reading, unit):
    scale = UNIT_SCALE[unit]

    m1 = reading.meter1.amperes * scale
    m2 = reading.meter2.amperes * scale
    delta = m1 - m2

    print(
        f"Sample {reading.sample:05d} | "
        f"t={reading.elapsed_s:8.3f}s | "
        f"K1: {m1:12.6f} {unit} | "
        f"K2: {m2:12.6f} {unit} | "
        f"Delta: {delta:+12.6f} {unit}",
        flush=True,
    )


def run_acquisition(args):
    if args.action in ("stream", "plot"):
        if args.interval <= 0:
            raise ValueError("--interval must be positive")

        if args.count < 0:
            raise ValueError("--count cannot be negative")

    if args.action == "plot" and args.history < 2:
        raise ValueError("--history must be at least 2")

    if args.action == "plot":
        import matplotlib.pyplot as plt

    with DualKeithley(
        args.ports[0],
        args.ports[1],
        baud=args.baud,
        timeout_ms=args.timeout,
        backend=args.backend,
    ) as meters:

        print("Connected to both Keithley instruments.")

        ids = meters.identify()

        print(f"{args.ports[0]}: {ids[0]}")
        print(f"{args.ports[1]}: {ids[1]}")

        if args.prepare_trigger:
            meters.prepare_immediate_reading()

        if args.action == "read":
            m1, m2 = meters.read(mode=args.read_mode)

            reading = DualMeasurement(
                sample=1,
                elapsed_s=0.0,
                meter1=m1,
                meter2=m2,
            )

            print_reading(reading, args.unit)
            return

        csv_handle = None

        try:
            writer = None

            if args.csv is not None:
                args.csv.parent.mkdir(
                    parents=True,
                    exist_ok=True,
                )

                needs_header = (
                    not args.csv.exists()
                    or args.csv.stat().st_size == 0
                )

                # Append mode matches the other instrument drivers.
                csv_handle = args.csv.open(
                    "a",
                    newline="",
                    encoding="utf-8",
                )

                writer = csv.writer(csv_handle)

                if needs_header:
                    writer.writerow(CSV_HEADER)
                    csv_handle.flush()

            if args.action == "plot":
                fig, (ax1, ax2) = plt.subplots(
                    1,
                    2,
                    figsize=(13, 5),
                )

                fig.suptitle(
                    "Dual Keithley 6485 — Live Current"
                )

                x_values = deque(maxlen=args.history)
                y1_values = deque(maxlen=args.history)
                y2_values = deque(maxlen=args.history)

                line1, = ax1.plot(
                    [],
                    [],
                    label=args.ports[0],
                )

                line2, = ax2.plot(
                    [],
                    [],
                    label=args.ports[1],
                )

                ax1.set_title(
                    f"Keithley 1 — {args.ports[0]}"
                )

                ax2.set_title(
                    f"Keithley 2 — {args.ports[1]}"
                )

                for ax in (ax1, ax2):
                    ax.set_xlabel("Elapsed time (s)")
                    ax.set_ylabel(f"Current ({args.unit})")
                    ax.grid(True)
                    ax.legend()

                status1 = ax1.text(
                    0.02,
                    0.97,
                    "Starting...",
                    transform=ax1.transAxes,
                    va="top",
                )

                status2 = ax2.text(
                    0.02,
                    0.97,
                    "Starting...",
                    transform=ax2.transAxes,
                    va="top",
                )

                fig.tight_layout()
                plt.show(block=False)

            start = time.monotonic()
            next_read = start
            sample = 0

            try:
                while (
                    args.count == 0
                    or sample < args.count
                ):
                    if args.action == "plot":
                        if not plt.fignum_exists(fig.number):
                            break

                    m1, m2 = meters.read(
                        mode=args.read_mode
                    )

                    sample += 1

                    elapsed = time.monotonic() - start

                    reading = DualMeasurement(
                        sample=sample,
                        elapsed_s=elapsed,
                        meter1=m1,
                        meter2=m2,
                    )

                    print_reading(reading, args.unit)

                    if writer is not None:
                        writer.writerow(reading.csv_row())
                        csv_handle.flush()

                    if args.action == "plot":
                        scale = UNIT_SCALE[args.unit]

                        value1 = m1.amperes * scale
                        value2 = m2.amperes * scale

                        x_values.append(elapsed)
                        y1_values.append(value1)
                        y2_values.append(value2)

                        line1.set_data(
                            list(x_values),
                            list(y1_values),
                        )

                        line2.set_data(
                            list(x_values),
                            list(y2_values),
                        )

                        ax1.relim()
                        ax1.autoscale_view()

                        ax2.relim()
                        ax2.autoscale_view()

                        status1.set_text(
                            f"Current: {value1:.6f} {args.unit}"
                        )

                        status2.set_text(
                            f"Current: {value2:.6f} {args.unit}"
                        )

                        plt.pause(0.01)

                    next_read += args.interval

                    remaining = max(
                        0.0,
                        next_read - time.monotonic(),
                    )

                    if args.action == "plot":
                        while (
                            remaining > 0
                            and plt.fignum_exists(fig.number)
                        ):
                            plt.pause(min(0.1, remaining))

                            remaining = max(
                                0.0,
                                next_read - time.monotonic(),
                            )

                    elif remaining > 0:
                        time.sleep(remaining)

            except KeyboardInterrupt:
                print("\nAcquisition stopped.")

        finally:
            if csv_handle is not None:
                csv_handle.close()


def main(argv=None):
    parser = make_parser()
    args = parser.parse_args(argv)

    try:
        run_acquisition(args)
        return 0

    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

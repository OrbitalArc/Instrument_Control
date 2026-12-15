
"""Hardware adapter for the InstrumentScripts desktop GUI.

Uses the existing Keithley6485, DualKeithley, and USB6001Thermocouples
drivers. All hardware access occurs in the GUI's acquisition thread.
"""

from __future__ import annotations

import csv
import math
import time
from pathlib import Path


# Common Keithley settings available through the configuration UI.
# Any additional instrument command can be accessed through raw SCPI.
#
# Format: (display name, SCPI command, value type, allowed values)

SETTINGS = [
    ("Auto range", ":SENS:CURR:RANG:AUTO", "choice", ("ON", "OFF")),
    ("Current range (A)", ":SENS:CURR:RANG", "float", (2e-9, 2e-2)),
    ("Auto range lower limit (A)", ":SENS:CURR:RANG:LLIM", "float", (2e-9, 2e-2)),
    ("Auto range upper limit (A)", ":SENS:CURR:RANG:ULIM", "float", (2e-9, 2e-2)),
    ("Integration (NPLC)", ":SENS:CURR:NPLC", "float", (0.01, 6.0)),
    ("Median filter", ":SENS:MED", "choice", ("ON", "OFF")),
    ("Median rank", ":SENS:MED:RANK", "int", (1, 5)),
    ("Digital average", ":SENS:AVER", "choice", ("ON", "OFF")),
    ("Average count", ":SENS:AVER:COUN", "int", (1, 100)),
    ("Average type", ":SENS:AVER:TCON", "choice", ("MOV", "REP")),
    ("Advanced average", ":SENS:AVER:ADV", "choice", ("ON", "OFF")),
    ("Advanced noise tolerance (%)", ":SENS:AVER:ADV:NTOL", "float", (0, 105)),
    ("Autozero", ":SYST:AZER", "choice", ("ON", "OFF")),
    ("Zero check", ":SYST:ZCH", "choice", ("ON", "OFF")),
    ("Zero correct", ":SYST:ZCOR", "choice", ("ON", "OFF")),
    ("Trigger source", ":TRIG:SOUR", "choice", ("IMM", "TLIN")),
    ("Trigger count", ":TRIG:COUN", "int", (1, 9999)),
    ("Trigger delay (s)", ":TRIG:DEL", "float", (0, 9999)),
    ("Auto trigger delay", ":TRIG:DEL:AUTO", "choice", ("ON", "OFF")),
    ("Arm source", ":ARM:SOUR", "choice", ("IMM", "TLIN")),
    ("Arm count", ":ARM:COUN", "int", (1, 9999)),
    ("Display digits", ":DISP:DIG", "int", (4, 7)),
]

BY_LABEL = {row[0]: row for row in SETTINGS}


def _checked_value(setting, value):
    """Validate settings before generating a SCPI command."""
    label, path, kind, allowed = setting
    raw = str(value).strip().upper()

    if kind == "choice":
        if raw not in allowed:
            raise ValueError(
                f"{label}: choose {', '.join(allowed)}"
            )
        return raw

    number = float(raw)

    if not math.isfinite(number):
        raise ValueError(f"{label}: finite number required")

    low, high = allowed

    if not (low <= number <= high):
        raise ValueError(
            f"{label}: expected {low} to {high}"
        )

    if kind == "int":
        if not number.is_integer():
            raise ValueError(f"{label}: whole number required")
        return str(int(number))

    return f"{number:.12g}"


class CsvRecorder:
    """Append-only CSV logging with schema validation."""

    def __init__(self, path: str, header: list[str]):
        if not str(path).strip():
            raise ValueError("Choose a CSV filename")

        self.path = Path(path).expanduser()
        self.path.parent.mkdir(parents=True, exist_ok=True)

        if self.path.exists() and self.path.stat().st_size:
            with self.path.open(
                "r",
                newline="",
                encoding="utf-8-sig",
            ) as handle:
                existing_header = next(
                    csv.reader(handle),
                    [],
                )

            if existing_header != header:
                raise ValueError(
                    "CSV columns do not match this instrument "
                    "mode; choose another file"
                )

        new_file = (
            not self.path.exists()
            or self.path.stat().st_size == 0
        )

        self.file = self.path.open(
            "a",
            newline="",
            encoding="utf-8",
        )
        self.writer = csv.writer(self.file)

        if new_file:
            self.writer.writerow(header)
            self.file.flush()

    def write(self, row):
        self.writer.writerow(row)
        self.file.flush()

    def close(self):
        self.file.close()


class InstrumentSession:
    """Adapter for one Keithley, dual Keithley, or USB-6001."""

    def __init__(self, kind: str, cfg: dict):
        if kind not in ("single", "dual", "daq"):
            raise ValueError("Unknown instrument mode")

        self.kind = kind
        self.cfg = cfg.copy()
        self.device = None
        self.index = 0
        self.started = time.monotonic()
        self.csv_header = []

    def connect(self):
        c = self.cfg

        if self.kind == "single":
            from keithley6485.driver import Keithley6485

            self.device = Keithley6485(
                c["port1"],
                baud=c["baud"],
                timeout_ms=c["timeout"],
                backend=c["backend"],
                parity=c["parity"],
                stop_bits=c["stop_bits"],
                flow_control=c["flow"],
                read_termination={
                    "LF": "\n",
                    "CR": "\r",
                    "CRLF": "\r\n",
                }[c["read_term"]],
                write_termination={
                    "LF": "\n",
                    "CR": "\r",
                    "CRLF": "\r\n",
                }[c["write_term"]],
            ).connect()

            self.csv_header = [
                "timestamp_utc",
                "amperes",
                "raw",
            ]

            return [self.device.identify()]

        if self.kind == "dual":
            from keithley6485.dual import (
                DualKeithley,
                CSV_HEADER,
            )

            self.device = DualKeithley(
                c["port1"],
                c["port2"],
                baud=c["baud"],
                timeout_ms=c["timeout"],
                backend=c["backend"],
            ).connect()

            self.csv_header = list(CSV_HEADER)

            return list(self.device.identify())

        from usb6001.driver import (
            USB6001Thermocouples,
            SensorCalibration,
            CSV_HEADER,
        )

        calibration = tuple(
            SensorCalibration(
                volts_per_celsius=float(c[f"slope{i}"]),
                reference_volts=float(c[f"ref{i}"]),
                temperature_offset_c=float(c[f"offset{i}"]),
            )
            for i in (1, 2)
        )

        self.device = USB6001Thermocouples(
            device=c["device"],
            channels=(c["ai1"], c["ai2"]),
            calibrations=calibration,
            samples_per_read=c["samples"],
            voltage_range=(c["vmin"], c["vmax"]),
        ).connect()

        self.csv_header = list(CSV_HEADER)

        return [
            f'{c["device"]}/ai{c["ai1"]}',
            f'{c["device"]}/ai{c["ai2"]}',
        ]

    def close(self):
        if self.device is not None:
            try:
                self.device.close()
            finally:
                self.device = None

    def _meters(self):
        if self.kind == "single":
            return [self.device]

        if self.kind == "dual":
            return [
                self.device.meter1,
                self.device.meter2,
            ]

        raise ValueError(
            "Only Keithley instruments support SCPI"
        )

    def prepare_trigger(self):
        if self.kind != "daq":
            self.device.prepare_immediate_reading()

    def begin(self):
        self.index = 0
        self.started = time.monotonic()

    def read(self, mode="fresh"):
        """Return normalized readings and existing CLI-compatible CSV data."""
        self.index += 1

        if self.kind == "single":
            m = self.device.read_current(mode=mode)

            result = {
                "values": [m.amperes],
                "times": [m.timestamp_utc],
                "raw": [m.raw],
                "row": [
                    m.timestamp_utc,
                    m.amperes,
                    m.raw,
                ],
            }

        elif self.kind == "dual":
            from keithley6485.dual import DualMeasurement

            a, b = self.device.read(mode=mode)
            elapsed = time.monotonic() - self.started

            pair = DualMeasurement(
                self.index,
                elapsed,
                a,
                b,
            )

            result = {
                "values": [
                    a.amperes,
                    b.amperes,
                ],
                "times": [
                    a.timestamp_utc,
                    b.timestamp_utc,
                ],
                "raw": [
                    a.raw,
                    b.raw,
                ],
                "row": pair.csv_row(),
            }

        else:
            m = self.device.read()

            result = {
                "values": [
                    m.tc1_c,
                    m.tc2_c,
                ],
                "times": [
                    m.timestamp_utc,
                    m.timestamp_utc,
                ],
                "raw": [
                    m.tc1_volts,
                    m.tc2_volts,
                ],
                "row": m.csv_row(),
            }

        result.update(
            sample=self.index,
            elapsed=time.monotonic() - self.started,
            kind=self.kind,
        )

        return result

    def snapshot(self):
        """Read current Keithley settings without changing any."""
        return [
            {
                label: self._query_or_error(
                    meter,
                    command + "?",
                )
                for label, command, _, _ in SETTINGS
            }
            for meter in self._meters()
        ]

    @staticmethod
    def _query_or_error(meter, command):
        try:
            return meter.query(command).strip()
        except Exception as exc:
            return (
                f"Unavailable ({type(exc).__name__})"
            )

    def apply_setting(self, label, value, target):
        setting = BY_LABEL[label]
        canonical = _checked_value(setting, value)

        for meter in self.selected_meters(target):
            if label == "Current range (A)":
                meter.write(
                    ":SENS:CURR:RANG:AUTO OFF"
                )

            meter.write(
                f"{setting[1]} {canonical}"
            )

        return (
            f"Applied {label} = {canonical} to {target}"
        )

    def selected_meters(self, target):
        meters = self._meters()

        if target == "Both":
            return meters

        index = 0 if target == "Meter 1" else 1

        if index >= len(meters):
            raise ValueError(
                "Meter 2 is not connected"
            )

        return [meters[index]]

    def scpi(self, target, command, query):
        if not command.strip():
            raise ValueError("Enter a SCPI command")

        if "\n" in command or "\r" in command:
            raise ValueError(
                "Send only one SCPI command per operation"
            )

        results = []

        for meter in self.selected_meters(target):
            if query:
                results.append(
                    meter.query(command)
                )
            else:
                meter.write(command)
                results.append("Command sent")

        return results

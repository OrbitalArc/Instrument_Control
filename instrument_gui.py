
"""InstrumentScripts dashboard: two Keithley 6485s + NI USB-6001.

Run:
    py instrument_gui.py

Requires PySide6, pyqtgraph, nidaqmx, and the existing keithley6485 package.
Does not import instrument_gui_backend.py.
"""

from __future__ import annotations

import csv
import math
import sys
import threading
import time
from collections import deque
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path

import pyqtgraph as pg

from PySide6.QtCore import Qt, QThread, QTimer, Signal, Slot
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDoubleSpinBox,
    QFileDialog, QFormLayout, QFrame, QGridLayout, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMessageBox,
    QPlainTextEdit, QPushButton, QScrollArea, QSpinBox, QVBoxLayout,
    QWidget,
)


# ============================================================
# APPEARANCE
# ============================================================

THEME = """
QWidget {
    background: #0d1421;
    color: #e9f1fa;
    font: 10pt 'Segoe UI';
}

QMainWindow, QDialog {
    background: #0b1220;
}

QFrame#panel, QGroupBox {
    background: #162235;
    border: 1px solid #2b4056;
    border-radius: 12px;
}

QGroupBox {
    margin-top: 15px;
    padding: 17px 12px 12px;
    font-weight: 600;
}

QGroupBox::title {
    subcontrol-origin: margin;
    left: 14px;
    padding: 0 5px;
    color: #9fd4e2;
}

QFrame#hero {
    background: #132536;
    border: 1px solid #285065;
    border-radius: 14px;
}

QLabel#headline {
    font: bold 23pt 'Segoe UI';
    color: #f3f7ff;
}

QLabel#subtitle {
    color: #9eb4c8;
}

QLabel#metric {
    font: bold 12pt 'Segoe UI';
    color: #8de0d1;
}

QLabel#section {
    font: bold 12pt 'Segoe UI';
    color: #e9f2fd;
}

QLabel#muted {
    color: #98abc1;
}

QLineEdit, QComboBox, QSpinBox,
QDoubleSpinBox, QPlainTextEdit {
    background: #0e1a2a;
    border: 1px solid #354b63;
    border-radius: 7px;
    padding: 7px;
    selection-background-color: #187a8d;
}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus {
    border: 1px solid #42bcb1;
}

QPushButton {
    background: #233952;
    border: 1px solid #3a536c;
    border-radius: 8px;
    padding: 9px 14px;
    font-weight: 600;
}

QPushButton:hover {
    background: #345271;
}

QPushButton:disabled {
    background: #172233;
    color: #63758b;
    border-color: #29384c;
}

QPushButton#primary {
    background: #0b897b;
    color: white;
    border: 1px solid #20bcac;
}

QPushButton#primary:hover {
    background: #0ca090;
}

QPushButton#danger {
    background: #57303e;
    border: 1px solid #ae5967;
}

QCheckBox {
    spacing: 9px;
}

QCheckBox::indicator {
    width: 17px;
    height: 17px;
}

QScrollArea {
    border: 0;
    background: transparent;
}
"""


CHANNELS = {
    "k1": "Keithley 1",
    "k2": "Keithley 2",
    "tc1": "Thermocouple 1",
    "tc2": "Thermocouple 2",
}

COLORS = {
    "k1": "#64ddce",
    "k2": "#efaf65",
    "tc1": "#82b7ff",
    "tc2": "#cca4fa",
}


# ============================================================
# KEITHLEY SETTINGS
# ============================================================

# Each tuple contains:
# (display name, SCPI command, value type, default, choices, category)

SETTINGS = [
    (
        "Autorange",
        ":SENS:CURR:RANG:AUTO",
        "choice", "OFF",
        ("OFF", "ON"),
        "Range & integration",
    ),
    (
        "Fixed current range (A)",
        ":SENS:CURR:RANG",
        "float", "2e-8",
        None,
        "Range & integration",
    ),
    (
        "Autorange lower limit (A)",
        ":SENS:CURR:RANG:LLIM",
        "float", "2e-9",
        None,
        "Range & integration",
    ),
    (
        "Autorange upper limit (A)",
        ":SENS:CURR:RANG:ULIM",
        "float", "2e-2",
        None,
        "Range & integration",
    ),
    (
        "Integration (NPLC)",
        ":SENS:CURR:NPLC",
        "float", "6",
        None,
        "Range & integration",
    ),
    (
        "Median filter",
        ":SENS:MED:STAT",
        "choice", "OFF",
        ("OFF", "ON"),
        "Filtering",
    ),
    (
        "Median rank",
        ":SENS:MED:RANK",
        "int", "2",
        None,
        "Filtering",
    ),
    (
        "Digital average",
        ":SENS:AVER:STAT",
        "choice", "OFF",
        ("OFF", "ON"),
        "Filtering",
    ),
    (
        "Average count",
        ":SENS:AVER:COUN",
        "int", "5",
        None,
        "Filtering",
    ),
    (
        "Average type",
        ":SENS:AVER:TCON",
        "choice", "MOV",
        ("MOV", "REP"),
        "Filtering",
    ),
    (
        "Advanced average",
        ":SENS:AVER:ADV:STAT",
        "choice", "OFF",
        ("OFF", "ON"),
        "Filtering",
    ),
    (
        "Advanced noise tolerance (%)",
        ":SENS:AVER:ADV:NTOL",
        "float", "30",
        None,
        "Filtering",
    ),
    (
        "Autozero",
        ":SYST:AZER:STAT",
        "choice", "ON",
        ("OFF", "ON"),
        "Zero & display",
    ),
    (
        "Zero check",
        ":SYST:ZCH:STAT",
        "choice", "OFF",
        ("OFF", "ON"),
        "Zero & display",
    ),
    (
        "Zero correction",
        ":SYST:ZCOR:STAT",
        "choice", "OFF",
        ("OFF", "ON"),
        "Zero & display",
    ),
    (
        "Display enabled",
        ":DISP:ENAB",
        "choice", "ON",
        ("OFF", "ON"),
        "Zero & display",
    ),
    (
        "Display digits",
        ":DISP:DIG",
        "int", "6",
        None,
        "Zero & display",
    ),
    (
        "Trigger source",
        ":TRIG:SOUR",
        "choice", "IMM",
        ("IMM", "TLIN"),
        "Trigger & arm",
    ),
    (
        "Trigger delay (s)",
        ":TRIG:DEL",
        "float", "0",
        None,
        "Trigger & arm",
    ),
    (
        "Auto trigger delay",
        ":TRIG:DEL:AUTO",
        "choice", "ON",
        ("OFF", "ON"),
        "Trigger & arm",
    ),
    (
        "Trigger count",
        ":TRIG:COUN",
        "int", "1",
        None,
        "Trigger & arm",
    ),
    (
        "Arm source",
        ":ARM:SOUR",
        "choice", "IMM",
        ("IMM", "TLIN"),
        "Trigger & arm",
    ),
    (
        "Arm count",
        ":ARM:COUN",
        "int", "1",
        None,
        "Trigger & arm",
    ),
]


# ============================================================
# GENERAL HELPERS
# ============================================================

def label(text, style="muted"):
    widget = QLabel(text)
    widget.setObjectName(style)
    widget.setWordWrap(True)
    return widget


def button(text, callback, style=None):
    widget = QPushButton(text)

    if style:
        widget.setObjectName(style)

    widget.clicked.connect(callback)
    return widget


def utc_now():
    return datetime.now(timezone.utc).isoformat(
        timespec="milliseconds"
    )


def open_csv(path, header):
    """
    Open a CSV file in append mode.

    Existing files must have the same columns.

    Each record is flushed after writing, and the file
    is closed when its acquisition worker exits.
    """
    path = Path(path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)

    if path.exists() and path.stat().st_size:
        with path.open(
            "r",
            newline="",
            encoding="utf-8-sig",
        ) as src:
            existing = next(csv.reader(src), [])

        if existing != header:
            raise ValueError(
                f"CSV column mismatch: {path}. "
                "Choose another filename."
            )

    handle = path.open(
        "a",
        newline="",
        encoding="utf-8",
    )

    writer = csv.writer(handle)

    if handle.tell() == 0:
        writer.writerow(header)
        handle.flush()

    return handle, writer


# ============================================================
# SOFTWARE START COORDINATION
# ============================================================

class StartGate:
    """
    Coordinate the software start of multiple workers.

    This does not provide hardware-synchronized sampling.
    """

    def __init__(self, total):
        self.total = total
        self.ready = 0
        self.start_at = None
        self.cancelled = False

        self.condition = threading.Condition()

    def arrive(self, stop_event):
        with self.condition:
            self.ready += 1

            if self.ready == self.total:
                self.start_at = (
                    time.monotonic() + 0.20
                )
                self.condition.notify_all()

            while (
                self.start_at is None
                and not self.cancelled
            ):
                if stop_event.is_set():
                    return None

                self.condition.wait(0.05)

            if stop_event.is_set() or self.cancelled:
                return None

            return self.start_at

    def cancel(self):
        with self.condition:
            self.cancelled = True
            self.condition.notify_all()


# ============================================================
# ACQUISITION WORKER
# ============================================================

class SampleWorker(QThread):
    measured = Signal(str, object)
    state = Signal(str, str)
    problem = Signal(str, str)

    def __init__(
        self,
        key,
        config,
        gate,
        single_read=False,
    ):
        super().__init__()

        self.key = key
        self.cfg = config
        self.gate = gate
        self.single_read = single_read

        self.cancel_event = threading.Event()

    def request_stop(self):
        """
        Request cancellation without blocking the GUI.

        The worker remains responsible for closing its
        own hardware resources and CSV file.
        """
        self.cancel_event.set()
        self.gate.cancel()

    def _read_daq(self, task):
        """
        Read one finite NI-DAQmx acquisition.

        Poll for completion so cancellation can be
        checked instead of blocking inside task.read().
        """
        count = self.cfg["samples"]

        task.start()

        try:
            while not self.cancel_event.is_set():
                if task.is_task_done():
                    break

                self.cancel_event.wait(0.025)

            if self.cancel_event.is_set():
                return None

            data = task.read(
                number_of_samples_per_channel=count,
                timeout=2.0,
            )

        finally:
            # NI-DAQmx task operations remain in this
            # worker thread.
            task.stop()

        if count == 1:
            volts = [
                float(value)
                for value in data
            ]
        else:
            volts = [
                sum(row) / len(row)
                for row in data
            ]

        if len(volts) != 2:
            raise RuntimeError(
                "Expected two DAQ analog-input channels"
            )

        temps = [
            (
                (
                    volts[i]
                    - self.cfg[f"reference{i + 1}"]
                )
                / self.cfg["sensitivity"]
                + self.cfg[f"offset{i + 1}"]
            )
            for i in range(2)
        ]

        return {
            "volts": volts,
            "temps": temps,
        }

    def run(self):
        try:
            with ExitStack() as stack:
                csv_file = None
                writer = None

                # ------------------------------------------
                # CSV INITIALIZATION
                # ------------------------------------------

                if (
                    not self.single_read
                    and self.cfg["csv"]
                ):
                    if self.key == "daq":
                        header = [
                            "timestamp_utc",
                            "elapsed_s",
                            "tc1_volts",
                            "tc2_volts",
                            "tc1_c",
                            "tc2_c",
                            "delta_c",
                        ]
                    else:
                        header = [
                            "timestamp_utc",
                            "elapsed_s",
                            "current_a",
                            "raw",
                        ]

                    csv_file, writer = open_csv(
                        self.cfg["csv"],
                        header,
                    )

                    stack.callback(csv_file.close)

                self.state.emit(
                    self.key,
                    "Initializing",
                )

                # ------------------------------------------
                # INITIALIZE USB-6001
                # ------------------------------------------

                if self.key == "daq":
                    import nidaqmx

                    from nidaqmx.constants import (
                        AcquisitionType,
                        TerminalConfiguration,
                    )

                    task = stack.enter_context(
                        nidaqmx.Task()
                    )

                    for channel in (
                        self.cfg["ai1"],
                        self.cfg["ai2"],
                    ):
                        task.ai_channels.add_ai_voltage_chan(
                            f'{self.cfg["device"]}/ai{channel}',
                            terminal_config=TerminalConfiguration.RSE,
                            min_val=-10.0,
                            max_val=10.0,
                        )

                    task.timing.cfg_samp_clk_timing(
                        rate=self.cfg["rate"],
                        sample_mode=AcquisitionType.FINITE,
                        samps_per_chan=self.cfg["samples"],
                    )

                # ------------------------------------------
                # INITIALIZE KEITHLEY
                # ------------------------------------------

                else:
                    from keithley6485.driver import (
                        Keithley6485,
                    )

                    meter = stack.enter_context(
                        Keithley6485(
                            self.cfg["port"]
                        )
                    )

                    # PyVISA timeout is in milliseconds.
                    # Keep communication bounded so a
                    # failed serial query does not wait
                    # indefinitely during shutdown.
                    instrument = getattr(
                        meter,
                        "instrument",
                        None,
                    )

                    if instrument is not None:
                        instrument.timeout = 8000

                    if self.cancel_event.is_set():
                        return

                    if self.cfg["prepare"]:
                        meter.prepare_immediate_reading()

                # ------------------------------------------
                # COORDINATED START
                # ------------------------------------------

                self.state.emit(
                    self.key,
                    "Ready",
                )

                origin = self.gate.arrive(
                    self.cancel_event
                )

                if origin is None:
                    return

                self.state.emit(
                    self.key,
                    "Sampling",
                )

                deadline = origin
                count = 0

                # ------------------------------------------
                # MEASUREMENT LOOP
                # ------------------------------------------

                while not self.cancel_event.is_set():
                    delay = (
                        deadline
                        - time.monotonic()
                    )

                    if delay > 0:
                        if self.cancel_event.wait(delay):
                            break

                    if self.cancel_event.is_set():
                        break

                    # USB-6001 measurement
                    if self.key == "daq":
                        record = self._read_daq(task)

                        if record is None:
                            break

                    # Keithley measurement
                    else:
                        measurement = meter.read_current(
                            mode="fresh"
                        )

                        record = {
                            "current_a": float(
                                measurement.amperes
                            ),
                            "raw": str(
                                getattr(
                                    measurement,
                                    "raw",
                                    "",
                                )
                            ),
                        }

                    record["timestamp"] = utc_now()
                    record["elapsed"] = (
                        time.monotonic()
                        - origin
                    )

                    # --------------------------------------
                    # WRITE COMPLETED MEASUREMENT
                    # --------------------------------------

                    # If Stop was pressed during a Keithley
                    # query, the completed reading is still
                    # valid and can be saved before exiting.

                    if writer is not None:
                        if self.key == "daq":
                            v = record["volts"]
                            t = record["temps"]

                            writer.writerow([
                                record["timestamp"],
                                record["elapsed"],
                                *v,
                                *t,
                                t[0] - t[1],
                            ])

                        else:
                            writer.writerow([
                                record["timestamp"],
                                record["elapsed"],
                                record["current_a"],
                                record["raw"],
                            ])

                        # Make completed rows available
                        # even before the run finishes.
                        csv_file.flush()

                    self.measured.emit(
                        self.key,
                        record,
                    )

                    count += 1

                    if self.single_read:
                        break

                    if (
                        self.cfg["count"]
                        and count >= self.cfg["count"]
                    ):
                        break

                    # Avoid accumulating delayed samples
                    # when a hardware read takes longer
                    # than the requested interval.
                    deadline = max(
                        deadline + self.cfg["interval"],
                        time.monotonic() + 0.001,
                    )

                # ExitStack closes the task/meter/CSV.

        except Exception as exc:
            self.gate.cancel()

            self.problem.emit(
                self.key,
                (
                    f"{type(exc).__name__}: "
                    f"{exc}"
                ),
            )

        finally:
            # Emitted after hardware cleanup has completed
            # or after a cleanup exception was handled.
            self.state.emit(
                self.key,
                "Idle",
            )


# ============================================================
# KEITHLEY CONFIGURATION COMMAND WORKER
# ============================================================

class CommandWorker(QThread):
    output = Signal(str)
    readback = Signal(str, str, str)
    problem = Signal(str)

    def __init__(
        self,
        ports,
        operation,
        commands,
    ):
        super().__init__()

        self.ports = ports
        self.operation = operation
        self.commands = commands

        self.cancel_event = threading.Event()

    def request_stop(self):
        self.cancel_event.set()

    def run(self):
        try:
            from keithley6485.driver import (
                Keithley6485,
            )

            for meter_name, port in self.ports:
                if self.cancel_event.is_set():
                    break

                with Keithley6485(port) as meter:
                    instrument = getattr(
                        meter,
                        "instrument",
                        None,
                    )

                    if instrument is not None:
                        instrument.timeout = 8000

                    self.output.emit(
                        f"--- {meter_name} ({port}) ---"
                    )

                    for name, command in self.commands:
                        if self.cancel_event.is_set():
                            break

                        try:
                            if (
                                self.operation == "read"
                                or command.endswith("?")
                            ):
                                reply = str(
                                    meter.query(command)
                                ).strip()

                                self.output.emit(
                                    f"{name}: {reply}"
                                )

                                if self.operation == "read":
                                    self.readback.emit(
                                        meter_name,
                                        name,
                                        reply,
                                    )

                            else:
                                meter.write(command)

                                self.output.emit(
                                    f"Sent {command}"
                                )

                        except Exception as exc:
                            self.output.emit(
                                f"{name}: ERROR - {exc}"
                            )

                    if (
                        self.operation != "read"
                        and not self.cancel_event.is_set()
                    ):
                        try:
                            reply = meter.query(
                                ":SYST:ERR?"
                            )

                            self.output.emit(
                                "Error queue: "
                                + str(reply).strip()
                            )

                        except Exception as exc:
                            self.output.emit(
                                f"Error queue query failed: {exc}"
                            )

        except Exception as exc:
            self.problem.emit(
                f"{type(exc).__name__}: {exc}"
            )


# ============================================================
# ONE-SHOT MEASUREMENT DIALOG
# ============================================================

class SnapshotDialog(QDialog):
    def __init__(self, main, selected):
        super().__init__(main)

        self.main = main
        self.selected = selected
        self.results = {}

        self.setWindowTitle(
            "Read selected instruments once"
        )
        self.resize(590, 330)

        layout = QVBoxLayout(self)

        layout.addWidget(
            label(
                "Single measurement check",
                "section",
            )
        )

        layout.addWidget(
            label(
                "No graphs or CSV files are changed. "
                "Each selected instrument takes one reading."
            )
        )

        self.rows = {}

        for key in selected:
            box = QFrame()
            box.setObjectName("panel")

            row = QHBoxLayout(box)

            row.addWidget(
                label(
                    "NI USB-6001"
                    if key == "daq"
                    else CHANNELS[key],
                    "section",
                )
            )

            output = QLabel("Measuring…")

            output.setAlignment(
                Qt.AlignmentFlag.AlignRight
                | Qt.AlignmentFlag.AlignVCenter
            )
            output.setWordWrap(True)

            row.addWidget(output, 1)

            self.rows[key] = output
            layout.addWidget(box)

        layout.addStretch()

        actions = QHBoxLayout()
        actions.addStretch()

        actions.addWidget(
            button(
                "Copy values",
                self.copy_values,
            )
        )

        actions.addWidget(
            button(
                "Close",
                self.close,
            )
        )

        layout.addLayout(actions)

    def set_result(self, key, result):
        if key not in self.rows:
            return

        if key == "daq":
            v = result["volts"]
            t = result["temps"]

            self.rows[key].setText(
                f"TC1: {t[0]:.3f} °C "
                f"({v[0]:.5f} V)\n"
                f"TC2: {t[1]:.3f} °C "
                f"({v[1]:.5f} V)"
            )

            self.results[key] = (
                f"TC1={t[0]:.6g} °C, "
                f"TC2={t[1]:.6g} °C"
            )

        else:
            amps = result["current_a"]

            self.rows[key].setText(
                f"{amps * 1e12:.6g} pA\n"
                f"{amps:.6e} A"
            )

            self.results[key] = (
                f"{CHANNELS[key]}={amps:.6e} A"
            )

    def set_error(self, key, message):
        if key in self.rows:
            self.rows[key].setText(
                "Error: " + message
            )

        self.results[key] = (
            f"{key}: ERROR {message}"
        )

    def copy_values(self):
        text = "\n".join(
            self.results.get(
                key,
                f"{key}: still measuring",
            )
            for key in self.selected
        )

        QApplication.clipboard().setText(text)

    def closeEvent(self, event):
        if (
            self.main.mode == "snapshot"
            and self.main.workers
        ):
            self.main.stop_acquisition()

        event.accept()


# ============================================================
# KEITHLEY CONFIGURATION DIALOG
# ============================================================

class KeithleyConfigDialog(QDialog):
    def __init__(self, main, initial="k1"):
        super().__init__(main)

        self.main = main
        self.worker = None
        self.rows = {}

        self.setWindowTitle(
            "Configure Keithley 6485"
        )
        self.resize(980, 790)

        layout = QVBoxLayout(self)

        layout.addWidget(
            label(
                "Keithley 6485 configuration",
                "section",
            )
        )

        layout.addWidget(
            label(
                "Read existing settings. Only checked "
                "settings are changed when applying."
            )
        )

        header = QHBoxLayout()
        header.addWidget(label("Target:"))

        self.target = QComboBox()

        self.target.addItem(
            "Keithley 1",
            "k1",
        )
        self.target.addItem(
            "Keithley 2",
            "k2",
        )
        self.target.addItem(
            "Both Keithleys",
            "both",
        )

        self.target.setCurrentIndex({
            "k1": 0,
            "k2": 1,
            "both": 2,
        }[initial])

        header.addWidget(self.target)
        header.addStretch()

        self.read_button = button(
            "Read all settings",
            self.read_settings,
        )

        header.addWidget(self.read_button)
        layout.addLayout(header)

        # ----------------------------------------------
        # SCROLLABLE CONFIGURATION TABLES
        # ----------------------------------------------

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)

        inner = QWidget()
        inner_layout = QVBoxLayout(inner)

        last_section = None

        for (
            name,
            scpi,
            kind,
            default,
            choices,
            section,
        ) in SETTINGS:

            if section != last_section:
                group = QGroupBox(section)
                grid = QGridLayout(group)

                grid.setColumnStretch(2, 2)

                headings = (
                    "Change",
                    "Setting",
                    "Requested",
                    "Readback",
                )

                for col, heading in enumerate(headings):
                    grid.addWidget(
                        label(heading),
                        0,
                        col,
                    )

                inner_layout.addWidget(group)

                last_section = section
                rownum = 1

            enabled = QCheckBox()

            if kind == "choice":
                value = QComboBox()
                value.addItems(choices)
                value.setCurrentText(default)
            else:
                value = QLineEdit(
                    str(default)
                )

            readback = label("Not read")
            readback.setMinimumWidth(160)

            grid.addWidget(
                enabled,
                rownum,
                0,
            )

            grid.addWidget(
                QLabel(name),
                rownum,
                1,
            )

            grid.addWidget(
                value,
                rownum,
                2,
            )

            grid.addWidget(
                readback,
                rownum,
                3,
            )

            self.rows[name] = (
                enabled,
                value,
                readback,
                scpi,
                kind,
            )

            rownum += 1

        inner_layout.addStretch()

        scroll.setWidget(inner)
        layout.addWidget(scroll, 1)

        # ----------------------------------------------
        # ADVANCED SCPI
        # ----------------------------------------------

        scpi_box = QGroupBox(
            "Advanced SCPI console"
        )

        scpi_layout = QVBoxLayout(
            scpi_box
        )

        scpi_row = QHBoxLayout()

        self.scpi_input = QLineEdit()
        self.scpi_input.setPlaceholderText(
            ":SENS:CURR:RANG?"
        )

        scpi_row.addWidget(
            self.scpi_input,
            1,
        )

        self.query_button = button(
            "Query",
            self.scpi_query,
        )

        self.write_button = button(
            "Write",
            self.scpi_write,
        )

        scpi_row.addWidget(
            self.query_button
        )
        scpi_row.addWidget(
            self.write_button
        )

        scpi_layout.addLayout(
            scpi_row
        )

        self.console = QPlainTextEdit()
        self.console.setReadOnly(True)
        self.console.setMaximumHeight(110)

        scpi_layout.addWidget(
            self.console
        )

        layout.addWidget(scpi_box)

        # ----------------------------------------------
        # FOOTER BUTTONS
        # ----------------------------------------------

        footer = QHBoxLayout()

        footer.addWidget(
            button(
                "Acquire zero correction…",
                self.acquire_zero,
            )
        )

        footer.addStretch()

        self.apply_button = button(
            "Apply checked settings",
            self.apply_settings,
            "primary",
        )

        footer.addWidget(
            self.apply_button
        )

        footer.addWidget(
            button(
                "Close",
                self.close,
            )
        )

        layout.addLayout(footer)

    def selected_ports(self):
        target = self.target.currentData()

        keys = (
            ("k1", "k2")
            if target == "both"
            else (target,)
        )

        ports = [
            (
                CHANNELS[key],
                self.main.ports[key].text().strip(),
            )
            for key in keys
        ]

        if not all(
            port
            for _, port in ports
        ):
            raise ValueError(
                "Enter COM ports for the selected Keithleys"
            )

        if len({
            port.upper()
            for _, port in ports
        }) != len(ports):
            raise ValueError(
                "Keithleys must have different COM ports"
            )

        return ports

    def send_commands(self, operation, commands):
        if (
            self.worker is not None
            or self.main.is_busy()
        ):
            QMessageBox.information(
                self,
                "Busy",
                "Stop acquisition or finish "
                "the current command first.",
            )
            return

        try:
            ports = self.selected_ports()

        except ValueError as exc:
            QMessageBox.warning(
                self,
                "Port error",
                str(exc),
            )
            return

        worker = CommandWorker(
            ports,
            operation,
            commands,
        )

        self.worker = worker

        # Main window retains a reference until the
        # native Qt thread has actually exited.
        self.main.command_workers.append(
            worker
        )

        worker.output.connect(
            self.console.appendPlainText
        )

        worker.readback.connect(
            self.on_readback
        )

        worker.problem.connect(
            lambda error:
                self.console.appendPlainText(
                    "ERROR: " + error
                )
        )

        worker.finished.connect(
            self.command_finished
        )

        self.read_button.setEnabled(False)
        self.apply_button.setEnabled(False)
        self.query_button.setEnabled(False)
        self.write_button.setEnabled(False)

        worker.start()

        self.main.schedule_cleanup()
        self.main.refresh_ui()

    @Slot()
    def command_finished(self):
        self.worker = None

        for control in (
            self.read_button,
            self.apply_button,
            self.query_button,
            self.write_button,
        ):
            control.setEnabled(True)

        self.main.schedule_cleanup()

    def on_readback(self, meter, name, value):
        if name not in self.rows:
            return

        readback = self.rows[name][2]

        if self.target.currentData() != "both":
            readback.setText(value)

        else:
            old = readback.text()

            readback.setText(
                (
                    ""
                    if old == "Not read"
                    else old + " | "
                )
                + f"{meter}: {value}"
            )

    def read_settings(self):
        for (
            _,
            _,
            current,
            _,
            _,
        ) in self.rows.values():
            current.setText("Not read")

        commands = [
            (name, command + "?")
            for name, command, *_ in SETTINGS
        ]

        self.send_commands(
            "read",
            commands,
        )

    def apply_settings(self):
        commands = []

        for name, (
            selected,
            field,
            _,
            command,
            kind,
        ) in self.rows.items():

            if not selected.isChecked():
                continue

            if isinstance(field, QComboBox):
                value = field.currentText()
            else:
                value = field.text().strip()

            if kind in ("float", "int"):
                try:
                    number = float(value)

                    if not math.isfinite(number):
                        raise ValueError()

                    if (
                        kind == "int"
                        and not number.is_integer()
                    ):
                        raise ValueError()

                except ValueError:
                    QMessageBox.warning(
                        self,
                        "Invalid value",
                        f"{name}: enter a valid {kind}",
                    )
                    return

            if name == "Median rank":
                if not 1 <= int(value) <= 5:
                    QMessageBox.warning(
                        self,
                        "Invalid rank",
                        "Median rank must be 1–5",
                    )
                    return

            # Explicitly disable autoranging when
            # selecting a fixed measurement range.
            if name == "Fixed current range (A)":
                commands.append((
                    "Disable autoranging",
                    ":SENS:CURR:RANG:AUTO OFF",
                ))

            commands.append((
                name,
                f"{command} {value}",
            ))

        if not commands:
            QMessageBox.information(
                self,
                "No changes",
                "Check the settings you want to apply.",
            )
            return

        self.send_commands(
            "write",
            commands,
        )

    def scpi_query(self):
        command = self.scpi_input.text().strip()

        if not command:
            return

        if not command.endswith("?"):
            command += "?"

        self.send_commands(
            "read",
            [(command, command)],
        )

    def scpi_write(self):
        command = self.scpi_input.text().strip()

        if (
            not command
            or command.endswith("?")
        ):
            QMessageBox.warning(
                self,
                "SCPI",
                "Enter a write command without '?'.",
            )
            return

        result = QMessageBox.question(
            self,
            "Confirm",
            f"Send '{command}'?",
        )

        if result == QMessageBox.StandardButton.Yes:
            self.send_commands(
                "write",
                [(command, command)],
            )

    def acquire_zero(self):
        result = QMessageBox.question(
            self,
            "Acquire zero",
            "Only acquire zero with inputs correctly "
            "zeroed. Continue?",
        )

        if result == QMessageBox.StandardButton.Yes:
            self.send_commands(
                "write",
                [(
                    "Acquire zero",
                    ":SYST:ZCOR:ACQ",
                )],
            )

    def closeEvent(self, event):
        if self.worker is not None:
            QMessageBox.information(
                self,
                "Command in progress",
                "Finish the SCPI command before "
                "closing this window.",
            )
            event.ignore()

        else:
            event.accept()


# ============================================================
# MAIN APPLICATION
# ============================================================

class Dashboard(QMainWindow):
    def __init__(self):
        super().__init__()

        self.setWindowTitle(
            "InstrumentScripts | Lab Console"
        )

        self.resize(1450, 900)
        self.setMinimumSize(1080, 680)

        # Keep acquisition QThread objects alive until
        # the native threads have fully finished.
        self.workers = {}

        # Same protection for Keithley command threads.
        self.command_workers = []

        self.gate = None
        self.mode = None

        self.stopping = False
        self.closing = False

        self.snapshot_dialog = None
        self.config_dialog = None

        self.latest = {}

        self.series = {
            name: (
                deque(maxlen=500),
                deque(maxlen=500),
            )
            for name in CHANNELS
        }

        pg.setConfigOptions(
            background="#122134",
            foreground="#b9cfdf",
            antialias=True,
        )

        self.build_ui()
        self.setStyleSheet(THEME)

        # Periodically check for completed threads.
        #
        # This does not block the GUI. Importantly,
        # worker references are not released while
        # isRunning() returns True.
        self.cleanup_timer = QTimer(self)
        self.cleanup_timer.setInterval(80)
        self.cleanup_timer.timeout.connect(
            self.cleanup_threads
        )

        self.refresh_ui()

        # Device detection is independent of sampling.
        self.discovery_timer = QTimer(self)
        self.discovery_timer.timeout.connect(
            self.detect_daq
        )
        self.discovery_timer.start(15000)

        QTimer.singleShot(
            300,
            self.detect_daq,
        )

    # ========================================================
    # UI CONSTRUCTION
    # ========================================================

    def build_ui(self):
        root = QWidget()

        outer = QVBoxLayout(root)
        outer.setContentsMargins(22, 20, 22, 16)
        outer.setSpacing(15)

        self.setCentralWidget(root)

        # ----------------------------------------------------
        # HEADER
        # ----------------------------------------------------

        header = QFrame()
        header.setObjectName("hero")

        hr = QHBoxLayout(header)
        hr.setContentsMargins(19, 15, 19, 15)

        title = QVBoxLayout()

        title.addWidget(
            label(
                "InstrumentScripts",
                "headline",
            )
        )

        title.addWidget(
            label(
                "Multi-instrument acquisition  ·  "
                "Keithley 6485  ·  NI USB-6001",
                "subtitle",
            )
        )

        hr.addLayout(title, 1)

        self.top_status = label(
            "READY",
            "metric",
        )

        hr.addWidget(self.top_status)
        outer.addWidget(header)

        content = QHBoxLayout()
        content.setSpacing(16)

        outer.addLayout(content, 1)

        # ----------------------------------------------------
        # SIDEBAR
        # ----------------------------------------------------

        sidebar = QWidget()
        sl = QVBoxLayout(sidebar)

        sl.setContentsMargins(0, 0, 5, 0)
        sl.setSpacing(12)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFixedWidth(420)

        scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )

        scroll.setWidget(sidebar)
        content.addWidget(scroll)

        # ----------------------------------------------------
        # INSTRUMENT SELECTION
        # ----------------------------------------------------

        devices = QFrame()
        devices.setObjectName("panel")

        dv = QVBoxLayout(devices)
        dv.setContentsMargins(16, 15, 16, 15)

        dv.addWidget(
            label(
                "Instruments",
                "section",
            )
        )

        dv.addWidget(
            label(
                "Check only the instruments you "
                "want to sample. Detection does "
                "not start acquisition."
            )
        )

        self.select = {}
        self.ports = {}
        self.device_states = {}

        instruments = (
            (
                "k1",
                "Keithley 6485 · 1",
                "COM3",
            ),
            (
                "k2",
                "Keithley 6485 · 2",
                "COM4",
            ),
            (
                "daq",
                "NI USB-6001 · Thermocouples",
                "Dev1",
            ),
        )

        for key, text, default in instruments:
            panel = QFrame()
            panel.setObjectName("panel")

            panel.setStyleSheet(
                "QFrame#panel {"
                "background:#1c2d42;"
                "border-radius:9px;"
                "}"
            )

            pv = QVBoxLayout(panel)
            pv.setContentsMargins(11, 9, 11, 9)

            top = QHBoxLayout()

            checkbox = QCheckBox(text)
            checkbox.toggled.connect(
                self.refresh_ui
            )

            self.select[key] = checkbox

            top.addWidget(checkbox, 1)

            if key == "daq":
                top.addWidget(
                    button(
                        "Detect",
                        self.detect_daq,
                    )
                )
            else:
                top.addWidget(
                    button(
                        "Configure",
                        lambda _=False, k=key:
                            self.configure(k),
                    )
                )

            pv.addLayout(top)

            lower = QHBoxLayout()

            port = QLineEdit(default)
            port.setMaximumWidth(110)

            self.ports[key] = port

            lower.addWidget(port)

            state = label(
                "Checking…"
                if key == "daq"
                else "Idle"
            )

            self.device_states[key] = state

            lower.addWidget(state, 1)

            pv.addLayout(lower)
            dv.addWidget(panel)

        dv.addWidget(
            button(
                "Configure both Keithleys…",
                lambda: self.configure("both"),
            )
        )

        sl.addWidget(devices)

        # ----------------------------------------------------
        # ACQUISITION OPTIONS
        # ----------------------------------------------------

        acquisition = QFrame()
        acquisition.setObjectName("panel")

        ac = QVBoxLayout(acquisition)
        ac.setContentsMargins(16, 14, 16, 14)

        ac.addWidget(
            label(
                "Acquisition",
                "section",
            )
        )

        form = QFormLayout()

        self.interval = QDoubleSpinBox()
        self.interval.setRange(0.05, 3600)
        self.interval.setDecimals(2)
        self.interval.setValue(0.5)
        self.interval.setSuffix(" s")

        self.count = QSpinBox()
        self.count.setRange(0, 1000000)
        self.count.setSpecialValueText(
            "Unlimited"
        )

        self.units = QComboBox()
        self.units.addItems([
            "pA",
            "nA",
            "A",
        ])

        self.units.currentTextChanged.connect(
            self.redraw
        )

        self.prepare = QCheckBox(
            "Prepare immediate Keithley readings"
        )
        self.prepare.setChecked(True)

        form.addRow(
            "Interval",
            self.interval,
        )
        form.addRow(
            "Samples (0=∞)",
            self.count,
        )
        form.addRow(
            "Current unit",
            self.units,
        )

        ac.addLayout(form)
        ac.addWidget(self.prepare)

        sl.addWidget(acquisition)

        # ----------------------------------------------------
        # USB-6001 CONFIGURATION
        # ----------------------------------------------------

        self.daq_group = QGroupBox(
            "USB-6001 channel setup"
        )

        self.daq_group.setCheckable(True)
        self.daq_group.setChecked(False)

        df = QFormLayout(self.daq_group)

        self.ai1 = QSpinBox()
        self.ai1.setRange(0, 7)

        self.ai2 = QSpinBox()
        self.ai2.setRange(0, 7)
        self.ai2.setValue(1)

        self.samples = QSpinBox()
        self.samples.setRange(2, 1000)
        self.samples.setValue(10)

        self.rate = QDoubleSpinBox()
        self.rate.setRange(10, 10000)
        self.rate.setValue(1000)
        self.rate.setSuffix(" Hz/channel")

        self.refs = []
        self.offsets = []

        for _ in range(2):
            reference = QDoubleSpinBox()
            reference.setRange(-10, 10)
            reference.setDecimals(4)
            reference.setValue(1.25)

            self.refs.append(reference)

            offset = QDoubleSpinBox()
            offset.setRange(-500, 500)
            offset.setDecimals(3)

            self.offsets.append(offset)

        self.sensitivity = QDoubleSpinBox()
        self.sensitivity.setRange(0.000001, 1)
        self.sensitivity.setDecimals(6)
        self.sensitivity.setValue(0.005)

        fields = (
            ("TC1 AI", self.ai1),
            ("TC2 AI", self.ai2),
            ("Samples/reading", self.samples),
            ("Sample rate", self.rate),
            ("TC1 reference V", self.refs[0]),
            ("TC2 reference V", self.refs[1]),
            ("Sensitivity V/°C", self.sensitivity),
            ("TC1 offset °C", self.offsets[0]),
            ("TC2 offset °C", self.offsets[1]),
        )

        for name, widget in fields:
            df.addRow(name, widget)

        sl.addWidget(self.daq_group)

        # ----------------------------------------------------
        # CSV LOGGING
        # ----------------------------------------------------

        logging = QFrame()
        logging.setObjectName("panel")

        lg = QVBoxLayout(logging)
        lg.setContentsMargins(16, 12, 16, 12)

        lg.addWidget(
            label(
                "CSV recording",
                "section",
            )
        )

        self.logs = {}
        self.paths = {}

        stamp = datetime.now().strftime(
            "%Y%m%d_%H%M%S"
        )

        csv_items = (
            ("k1", "Keithley 1"),
            ("k2", "Keithley 2"),
            ("daq", "Temperatures"),
        )

        for key, name in csv_items:
            row = QHBoxLayout()

            check = QCheckBox(name)
            check.setChecked(True)

            path = QLineEdit(
                f"logs/{key}_{stamp}.csv"
            )

            self.logs[key] = check
            self.paths[key] = path

            row.addWidget(check)
            row.addWidget(path, 1)

            row.addWidget(
                button(
                    "…",
                    lambda _=False, k=key:
                        self.choose_csv(k),
                )
            )

            lg.addLayout(row)

        lg.addWidget(
            label(
                "Read Once never writes a CSV. "
                "Completed streaming rows are "
                "flushed immediately."
            )
        )

        sl.addWidget(logging)
        sl.addStretch()

        # ----------------------------------------------------
        # MAIN MEASUREMENT AREA
        # ----------------------------------------------------

        main = QWidget()
        ml = QVBoxLayout(main)

        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(14)

        content.addWidget(main, 1)

        toolbar = QFrame()
        toolbar.setObjectName("panel")

        tr = QHBoxLayout(toolbar)
        tr.setContentsMargins(14, 11, 14, 11)

        tr.addWidget(
            label(
                "Live measurements",
                "section",
            ),
            1,
        )

        self.once = button(
            "Read selected once",
            lambda: self.start_acquisition(True),
        )

        self.start = button(
            "▶ Start selected",
            lambda: self.start_acquisition(False),
            "primary",
        )

        self.stop_btn = button(
            "■ Stop all",
            self.stop_acquisition,
            "danger",
        )

        tr.addWidget(self.once)
        tr.addWidget(self.start)
        tr.addWidget(self.stop_btn)

        ml.addWidget(toolbar)

        # ----------------------------------------------------
        # LIVE NUMERICAL VALUES
        # ----------------------------------------------------

        readouts = QFrame()
        readouts.setObjectName("panel")

        rr = QHBoxLayout(readouts)
        rr.setContentsMargins(16, 11, 16, 11)

        self.value_labels = {}

        for key in CHANNELS:
            self.value_labels[key] = label(
                "—",
                "metric",
            )

            rr.addWidget(
                self.value_labels[key],
                1,
            )

        ml.addWidget(readouts)

        # ----------------------------------------------------
        # LIVE GRAPHS
        # ----------------------------------------------------

        panel = QFrame()
        panel.setObjectName("panel")

        gl = QVBoxLayout(panel)
        gl.setContentsMargins(12, 12, 12, 12)

        self.graph_grid = QGridLayout()
        self.graph_grid.setSpacing(11)

        gl.addLayout(
            self.graph_grid,
            1,
        )

        self.empty = label(
            "Choose instruments on the left "
            "to show their live graphs."
        )

        self.empty.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )

        gl.addWidget(self.empty)
        ml.addWidget(panel, 1)

        self.plots = {}
        self.curves = {}

        for key, name in CHANNELS.items():
            plot = pg.PlotWidget(
                title=name
            )

            plot.setMinimumHeight(190)

            plot.showGrid(
                x=True,
                y=True,
                alpha=0.2,
            )

            plot.setLabel(
                "bottom",
                "Elapsed time",
                units="s",
            )

            # Do not allow pyqtgraph to prepend
            # an additional SI prefix to pA/nA.
            plot.getAxis(
                "left"
            ).enableAutoSIPrefix(False)

            self.plots[key] = plot

            self.curves[key] = plot.plot(
                pen=pg.mkPen(
                    COLORS[key],
                    width=2,
                )
            )

        self.statusBar().showMessage(
            "Ready — choose instruments, "
            "then Read once or Start"
        )

    # ========================================================
    # GENERAL DASHBOARD HELPERS
    # ========================================================

    def choose_csv(self, key):
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save instrument readings",
            self.paths[key].text(),
            "CSV files (*.csv)",
        )

        if path:
            self.paths[key].setText(path)

    def selected(self):
        return [
            key
            for key in ("k1", "k2", "daq")
            if self.select[key].isChecked()
        ]

    def is_busy(self):
        return (
            bool(
                self.workers
                or self.command_workers
            )
            or self.closing
        )

    # ========================================================
    # ENABLE / DISABLE CONTROLS
    # ========================================================

    def refresh_ui(self, *_):
        busy = self.is_busy()

        for key in self.select:
            self.select[key].setEnabled(
                not busy
            )

            self.ports[key].setEnabled(
                not busy
            )

            self.logs[key].setEnabled(
                not busy
            )

            self.paths[key].setEnabled(
                not busy
            )

        for widget in (
            self.interval,
            self.count,
            self.prepare,
            self.ai1,
            self.ai2,
            self.samples,
            self.rate,
            *self.refs,
            *self.offsets,
            self.sensitivity,
        ):
            widget.setEnabled(not busy)

        can_start = (
            bool(self.selected())
            and not busy
        )

        self.once.setEnabled(can_start)
        self.start.setEnabled(can_start)

        self.stop_btn.setEnabled(
            bool(self.workers)
            and not self.stopping
        )

        if self.closing:
            text = "CLOSING"

        elif self.stopping:
            text = "STOPPING"

        elif self.workers:
            text = "ACQUIRING"

        elif self.command_workers:
            text = "CONFIGURING"

        else:
            text = "READY"

        self.top_status.setText(text)

        self.rebuild_graphs()

    # ========================================================
    # GRAPH LAYOUT
    # ========================================================

    def rebuild_graphs(self):
        while self.graph_grid.count():
            self.graph_grid.takeAt(0)

        names = [
            key
            for key in ("k1", "k2")
            if self.select[key].isChecked()
        ]

        if self.select["daq"].isChecked():
            names.extend((
                "tc1",
                "tc2",
            ))

        self.empty.setVisible(
            not names
        )

        for key, plot in self.plots.items():
            plot.setVisible(
                key in names
            )

            self.value_labels[key].setVisible(
                key in names
            )

        for i, key in enumerate(names):
            self.graph_grid.addWidget(
                self.plots[key],
                i // 2,
                i % 2,
                1,
                2 if len(names) == 1 else 1,
            )

    # ========================================================
    # USB-6001 DISCOVERY
    # ========================================================

    def detect_daq(self):
        if self.is_busy():
            return

        try:
            import nidaqmx

            found = {
                dev.name: dev.product_type
                for dev in (
                    nidaqmx.system.System.local().devices
                )
            }

            desired = (
                self.ports["daq"].text().strip()
            )

            if desired in found:
                message = (
                    f"Detected · {found[desired]}"
                )

            else:
                message = "Not detected"

            self.device_states["daq"].setText(
                message
            )

        except Exception as exc:
            self.device_states["daq"].setText(
                f"Detection error: {exc}"
            )

    # ========================================================
    # ACQUISITION CONFIGURATION
    # ========================================================

    def make_config(self, key, once):
        if (
            self.logs[key].isChecked()
            and not once
        ):
            path = self.paths[key].text().strip()
        else:
            path = ""

        if (
            self.logs[key].isChecked()
            and not once
            and not path
        ):
            raise ValueError(
                f"CSV path missing for {key}"
            )

        cfg = {
            "interval": self.interval.value(),
            "count": (
                1
                if once
                else self.count.value()
            ),
            "csv": path,
        }

        if key == "daq":
            if (
                self.ai1.value()
                == self.ai2.value()
            ):
                raise ValueError(
                    "Select two different "
                    "analog input channels"
                )

            cfg.update(
                device=self.ports[key].text().strip(),
                ai1=self.ai1.value(),
                ai2=self.ai2.value(),
                samples=self.samples.value(),
                rate=self.rate.value(),
                reference1=self.refs[0].value(),
                reference2=self.refs[1].value(),
                offset1=self.offsets[0].value(),
                offset2=self.offsets[1].value(),
                sensitivity=self.sensitivity.value(),
            )

        else:
            cfg.update(
                port=self.ports[key].text().strip(),
                prepare=self.prepare.isChecked(),
            )

        if not (
            cfg.get("device")
            or cfg.get("port")
        ):
            raise ValueError(
                f"Missing port/device for {key}"
            )

        return cfg

    # ========================================================
    # START ACQUISITION
    # ========================================================

    def start_acquisition(self, once=False):
        if self.is_busy():
            return

        chosen = self.selected()

        if not chosen:
            return

        try:
            configs = {
                key: self.make_config(
                    key,
                    once,
                )
                for key in chosen
            }

            # Two Keithleys cannot share a COM port.
            if (
                "k1" in configs
                and "k2" in configs
            ):
                if (
                    configs["k1"]["port"].upper()
                    == configs["k2"]["port"].upper()
                ):
                    raise ValueError(
                        "Each Keithley needs a separate COM port"
                    )

            # Prevent two workers from writing into
            # the same CSV file.
            csv_paths = [
                str(
                    Path(c["csv"]).resolve()
                ).casefold()
                for c in configs.values()
                if c["csv"]
            ]

            if len(csv_paths) != len(
                set(csv_paths)
            ):
                raise ValueError(
                    "Each selected instrument needs "
                    "a different CSV file"
                )

            # Confirm NI hardware is present.
            if "daq" in configs:
                import nidaqmx

                devices = {
                    d.name
                    for d in (
                        nidaqmx.system.System.local().devices
                    )
                }

                if (
                    configs["daq"]["device"]
                    not in devices
                ):
                    raise ValueError(
                        "Selected USB-6001 device "
                        "not detected"
                    )

        except Exception as exc:
            QMessageBox.warning(
                self,
                "Acquisition setup error",
                str(exc),
            )
            return

        self.mode = (
            "snapshot"
            if once
            else "stream"
        )

        self.stopping = False
        self.gate = StartGate(
            len(chosen)
        )

        # ----------------------------------------------
        # ONE-SHOT MODE
        # ----------------------------------------------

        if once:
            self.snapshot_dialog = SnapshotDialog(
                self,
                chosen,
            )

            self.snapshot_dialog.show()

        # ----------------------------------------------
        # CONTINUOUS MODE
        # ----------------------------------------------

        else:
            self.snapshot_dialog = None

            for x, y in self.series.values():
                x.clear()
                y.clear()

            self.latest.clear()
            self.redraw()

        # ----------------------------------------------
        # CREATE INDEPENDENT WORKERS
        # ----------------------------------------------

        for key in chosen:
            worker = SampleWorker(
                key,
                configs[key],
                self.gate,
                single_read=once,
            )

            worker.measured.connect(
                self.on_measurement
            )

            worker.state.connect(
                self.on_state
            )

            worker.problem.connect(
                self.on_problem
            )

            worker.finished.connect(
                self.schedule_cleanup
            )

            self.workers[key] = worker

        # Ensure finished worker objects are
        # collected even if Stop is pressed during
        # initialization or startup.
        self.cleanup_timer.start()

        for worker in self.workers.values():
            worker.start()

        self.refresh_ui()

    # ========================================================
    # STOP ACQUISITION
    # ========================================================

    @Slot()
    def stop_acquisition(self):
        """
        Stop all selected acquisitions.

        This method does not wait for a QThread and does
        not execute blocking instrument commands.

        Each worker checks its cancellation event, stops
        sampling, releases hardware, and closes its CSV.
        """
        if not self.workers:
            return

        if self.stopping:
            return

        self.stopping = True

        # Release workers waiting at the start barrier.
        if self.gate is not None:
            self.gate.cancel()

        # Only signal cancellation from the GUI thread.
        # Never directly close a DAQ task or VISA session
        # that is owned by another thread.
        for worker in tuple(
            self.workers.values()
        ):
            worker.request_stop()

        self.statusBar().showMessage(
            "Stopping acquisition; completing active "
            "hardware reads and closing CSV…"
        )

        self.refresh_ui()

    # ========================================================
    # MEASUREMENT RESULTS
    # ========================================================

    def on_measurement(self, key, record):
        # Single-read results go to the popup only.
        # They do not update graphs or save CSV files.
        if self.mode == "snapshot":
            if self.snapshot_dialog is not None:
                self.snapshot_dialog.set_result(
                    key,
                    record,
                )

            return

        t = record["elapsed"]

        if key == "daq":
            for i, channel in enumerate((
                "tc1",
                "tc2",
            )):
                self.series[channel][0].append(t)

                self.series[channel][1].append(
                    record["temps"][i]
                )

                self.latest[channel] = (
                    record["temps"][i]
                )

        else:
            self.series[key][0].append(t)

            self.series[key][1].append(
                record["current_a"]
            )

            self.latest[key] = (
                record["current_a"]
            )

        self.redraw()

    # ========================================================
    # GRAPH REDRAW
    # ========================================================

    def redraw(self, *_):
        unit = self.units.currentText()

        scale = {
            "pA": 1e12,
            "nA": 1e9,
            "A": 1,
        }[unit]

        for key, plot in self.plots.items():
            is_current = (
                key in ("k1", "k2")
            )

            factor = (
                scale
                if is_current
                else 1
            )

            suffix = (
                unit
                if is_current
                else "°C"
            )

            plot.setLabel(
                "left",
                (
                    "Current"
                    if is_current
                    else "Temperature"
                ),
                units=suffix,
            )

            x, y = self.series[key]

            self.curves[key].setData(
                list(x),
                [
                    value * factor
                    for value in y
                ],
            )

            if key in self.latest:
                text = (
                    f"{CHANNELS[key]}\n"
                    f"{self.latest[key] * factor:.6g} "
                    f"{suffix}"
                )

            else:
                text = (
                    f"{CHANNELS[key]}\n—"
                )

            self.value_labels[key].setText(
                text
            )

    # ========================================================
    # WORKER STATUS
    # ========================================================

    def on_state(self, key, state):
        self.device_states[key].setText(
            state
        )

        self.statusBar().showMessage(
            f"{key}: {state}"
        )

    def on_problem(self, key, error):
        self.stop_acquisition()

        if (
            self.mode == "snapshot"
            and self.snapshot_dialog is not None
        ):
            self.snapshot_dialog.set_error(
                key,
                error,
            )

        elif not self.closing:
            QMessageBox.warning(
                self,
                "Instrument error",
                f"{key}: {error}",
            )

    # ========================================================
    # THREAD LIFECYCLE MANAGEMENT
    # ========================================================

    @Slot()
    def schedule_cleanup(self):
        """
        Schedule nonblocking cleanup of finished workers.
        """
        if not self.cleanup_timer.isActive():
            self.cleanup_timer.start()

        QTimer.singleShot(
            0,
            self.cleanup_threads,
        )

    @Slot()
    def cleanup_threads(self):
        """
        Remove worker objects only after Qt confirms
        their native threads have finished.

        Never call worker.wait() here, because that would
        block the GUI event loop.
        """

        # ----------------------------------------------
        # ACQUISITION WORKERS
        # ----------------------------------------------

        for key, worker in list(
            self.workers.items()
        ):
            if (
                worker.isFinished()
                and not worker.isRunning()
            ):
                self.workers.pop(key)

                # Safe to schedule deletion once the
                # thread has fully finished.
                worker.deleteLater()

        # ----------------------------------------------
        # KEITHLEY COMMAND WORKERS
        # ----------------------------------------------

        remaining = []

        for worker in self.command_workers:
            if (
                worker.isFinished()
                and not worker.isRunning()
            ):
                worker.deleteLater()

            else:
                remaining.append(worker)

        self.command_workers = remaining

        # ----------------------------------------------
        # ACQUISITION COMPLETED
        # ----------------------------------------------

        if (
            not self.workers
            and self.mode is not None
        ):
            if (
                self.mode == "snapshot"
                and self.snapshot_dialog is not None
            ):
                for key in self.snapshot_dialog.selected:
                    if (
                        key
                        not in self.snapshot_dialog.results
                    ):
                        self.snapshot_dialog.set_error(
                            key,
                            "No reading (cancelled)",
                        )

            self.mode = None
            self.gate = None
            self.stopping = False

            if not self.closing:
                self.statusBar().showMessage(
                    "Acquisition complete; CSV files closed"
                )

        # ----------------------------------------------
        # ALL THREADS HAVE FINISHED
        # ----------------------------------------------

        if (
            not self.workers
            and not self.command_workers
        ):
            self.cleanup_timer.stop()

            if self.closing:
                # The GUI event loop is still running.
                # Close on the next event-loop iteration.
                QTimer.singleShot(
                    0,
                    self.close,
                )

            else:
                self.detect_daq()

        self.refresh_ui()

    # ========================================================
    # KEITHLEY CONFIGURATION
    # ========================================================

    def configure(self, key="k1"):
        if self.is_busy():
            QMessageBox.information(
                self,
                "Busy",
                "Stop acquisition before "
                "configuring meters.",
            )
            return

        if (
            self.config_dialog is not None
            and self.config_dialog.isVisible()
        ):
            self.config_dialog.raise_()
            self.config_dialog.activateWindow()
            return

        self.config_dialog = KeithleyConfigDialog(
            self,
            key,
        )

        self.config_dialog.show()

    # ========================================================
    # GRACEFUL APPLICATION SHUTDOWN
    # ========================================================

    def closeEvent(self, event):
        """
        Graceful exit when the user presses X.

        1. Keep the Qt event loop alive.
        2. Signal acquisition workers to stop.
        3. Cancel pending configuration commands.
        4. Let workers close their CSV/hardware resources.
        5. Close automatically when every thread finishes.
        """

        # Nothing is running: close immediately.
        if (
            not self.workers
            and not self.command_workers
        ):
            self.discovery_timer.stop()
            self.cleanup_timer.stop()

            event.accept()
            return

        # Do not destroy the GUI while worker threads
        # are still alive.
        event.ignore()

        # Avoid initiating shutdown more than once.
        if self.closing:
            return

        self.closing = True

        self.discovery_timer.stop()

        # Request acquisition cancellation.
        self.stop_acquisition()

        # Request command-worker cancellation.
        for command in self.command_workers:
            command.request_stop()

        self.statusBar().showMessage(
            "Closing: stopping hardware, flushing CSV "
            "files, releasing resources…"
        )

        self.refresh_ui()
        self.schedule_cleanup()


# ============================================================
# APPLICATION ENTRY POINT
# ============================================================

def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    dashboard = Dashboard()
    dashboard.show()

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

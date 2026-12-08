
"""InstrumentScripts Lab Console — combined Keithley + USB-6001 acquisition.

Run: py instrument_gui.py

Uses existing Keithley6485, DualKeithley, and USB6001Thermocouples
through instrument_gui_backend.InstrumentSession.
"""

from __future__ import annotations

import queue
import sys
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path

import pyqtgraph as pg
from PySide6.QtCore import QThread, Signal, Slot
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog,
    QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QMainWindow, QMessageBox, QPushButton,
    QScrollArea, QSpinBox, QTabWidget, QTableWidget,
    QTableWidgetItem, QTextEdit, QVBoxLayout, QWidget,
)

from instrument_gui_backend import InstrumentSession, CsvRecorder, SETTINGS


CORE_SETTINGS = [
    "Auto range",
    "Current range (A)",
    "Integration (NPLC)",
    "Median filter",
    "Digital average",
    "Average count",
    "Autozero",
    "Zero check",
    "Zero correct",
]


THEME = """
QWidget {
    background: #101827;
    color: #e2ebf8;
    font: 10pt 'Segoe UI';
}
QMainWindow, QTabWidget::pane {
    background: #101827;
}
QGroupBox {
    border: 1px solid #354660;
    border-radius: 10px;
    margin-top: 16px;
    padding: 15px 11px 12px;
    font-weight: 600;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 5px;
    color: #80e3ca;
}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox,
QTextEdit, QTableWidget {
    background: #1b293d;
    color: #eef5ff;
    border: 1px solid #3c4c63;
    border-radius: 5px;
    padding: 5px;
}
QHeaderView::section {
    background: #24354d;
    padding: 7px;
    border: 0;
}
QPushButton {
    padding: 9px 13px;
    background: #263950;
    border: 1px solid #425872;
    border-radius: 7px;
    font-weight: 600;
}
QPushButton:hover {
    background: #36536e;
}
QPushButton:disabled {
    background: #1b2939;
    color: #8090a6;
}
QPushButton#primary {
    background: #0a8f7a;
    color: white;
    border-color: #25bda6;
}
QPushButton#primary:hover {
    background: #0aa990;
}
QPushButton#stop {
    background: #703941;
    border-color: #ad5460;
}
QTabBar::tab {
    padding: 10px 15px;
    background: #25354a;
    border-radius: 5px;
    margin-right: 3px;
}
QTabBar::tab:selected {
    background: #107a6c;
}
"""


def btn(text, callback, primary=False):
    widget = QPushButton(text)
    if primary:
        widget.setObjectName("primary")
    widget.clicked.connect(callback)
    return widget


def pick(values, editable=False):
    widget = QComboBox()
    widget.addItems([str(x) for x in values])
    widget.setEditable(editable)
    return widget


def scroll(content):
    widget = QScrollArea()
    widget.setWidgetResizable(True)
    widget.setWidget(content)
    return widget


class StartGate:
    """Common software launch point for independent instrument workers."""

    def __init__(self):
        self.event = threading.Event()
        self.cancelled = False
        self.start_at = 0.0

    def release(self):
        self.start_at = time.monotonic() + 0.25
        self.event.set()

    def cancel(self):
        self.cancelled = True
        self.event.set()


class DeviceWorker(QThread):
    """Dedicated hardware worker for a Keithley group or USB-6001."""

    online = Signal(str, object)
    offline = Signal(str)
    status = Signal(str, str)
    armed = Signal(str)
    started_run = Signal(str)
    stopped_run = Signal(str)
    data = Signal(str, object)
    settings = Signal(object)
    response = Signal(str)
    error = Signal(str, str)

    def __init__(self, key, mode, config):
        super().__init__()

        self.key = key
        self.mode = mode
        self.config = config

        self.commands = queue.Queue()
        self.session = None
        self.recorder = None

        self.active = False
        self.wait_gate = None
        self.run_options = None
        self.deadline = 0.0
        self.quit_requested = False

    def send(self, operation, **kwargs):
        self.commands.put((operation, kwargs))

    def _stop(self):
        had_run = self.active or self.wait_gate is not None

        self.active = False
        self.wait_gate = None

        if self.recorder:
            try:
                self.recorder.close()
            finally:
                self.recorder = None

        if had_run:
            self.stopped_run.emit(self.key)
            self.status.emit(self.key, "Connected · idle")

    def _snapshot(self, names):
        """Read settings from Keithley hardware without modifying them."""

        meters = self.session._meters()
        readings = []

        for meter in meters:
            result = {}

            for label, command, _, _ in SETTINGS:
                if names is not None and label not in names:
                    continue

                try:
                    instrument = meter.instrument
                    old_timeout = instrument.timeout

                    # Avoid very long delays from unsupported queries.
                    instrument.timeout = min(old_timeout, 1800)

                    try:
                        result[label] = meter.query(
                            command + "?"
                        ).strip()
                    finally:
                        instrument.timeout = old_timeout

                except Exception as exc:
                    result[label] = (
                        f"Unavailable ({type(exc).__name__})"
                    )

            readings.append(result)

        self.settings.emit(readings)

    def _execute(self, operation, args):
        if operation == "disconnect":
            self._stop()
            self.quit_requested = True

        elif operation == "stop":
            self._stop()

        elif operation == "arm":
            if self.active or self.wait_gate:
                raise RuntimeError(
                    "This device is already acquiring or armed"
                )

            gate = args["gate"]
            self.run_options = args

            # All requested CSV files are opened before the
            # shared start signal is released.
            if args["csv_path"]:
                self.recorder = CsvRecorder(
                    args["csv_path"],
                    self.session.csv_header,
                )

            if args["prepare"] and self.mode != "daq":
                self.session.prepare_trigger()

            self.wait_gate = gate

            self.status.emit(
                self.key,
                "Armed · awaiting Start All",
            )
            self.armed.emit(self.key)

        elif operation == "settings":
            if self.active or self.wait_gate:
                raise RuntimeError(
                    "Stop acquisition before reading settings"
                )

            if self.mode == "daq":
                raise RuntimeError(
                    "DAQ configuration is defined in Setup"
                )

            self.status.emit(
                self.key,
                "Reading instrument settings...",
            )

            self._snapshot(args.get("names"))

            self.status.emit(
                self.key,
                "Connected · idle",
            )

        elif operation == "apply":
            if self.active or self.wait_gate:
                raise RuntimeError(
                    "Stop acquisition before applying settings"
                )

            for name, value in args["changes"]:
                message = self.session.apply_setting(
                    name,
                    value,
                    args["target"],
                )
                self.response.emit(message)

            self._snapshot(CORE_SETTINGS)

        elif operation == "scpi":
            if self.active or self.wait_gate:
                raise RuntimeError(
                    "Stop acquisition before sending SCPI"
                )

            answers = self.session.scpi(
                args["target"],
                args["command"],
                args["query"],
            )

            for i, reply in enumerate(answers, 1):
                self.response.emit(
                    f"Reply {i}: {reply}"
                )

        else:
            raise ValueError(
                f"Unknown action: {operation}"
            )

    def run(self):
        try:
            self.session = InstrumentSession(
                self.mode,
                self.config,
            )

            self.status.emit(self.key, "Connecting...")

            identities = self.session.connect()

            self.online.emit(self.key, identities)
            self.status.emit(self.key, "Connected · idle")

            # Automatically read essential Keithley settings.
            if self.mode != "daq":
                self.send(
                    "settings",
                    names=CORE_SETTINGS,
                )

            while not self.quit_requested:
                try:
                    operation, args = self.commands.get(
                        timeout=0.02
                    )
                except queue.Empty:
                    operation = None

                if operation:
                    try:
                        self._execute(operation, args)

                    except Exception as exc:
                        if self.wait_gate:
                            self.wait_gate.cancel()

                        self._stop()

                        # Arm may fail before wait_gate is assigned.
                        if operation == "arm":
                            self.stopped_run.emit(self.key)

                        self.error.emit(
                            self.key,
                            f"{type(exc).__name__}: {exc}",
                        )

                gate = self.wait_gate

                if gate and gate.event.is_set():
                    if gate.cancelled:
                        self._stop()

                    elif time.monotonic() >= gate.start_at:
                        self.session.begin()
                        self.deadline = gate.start_at

                        self.wait_gate = None
                        self.active = True

                        self.started_run.emit(self.key)
                        self.status.emit(
                            self.key,
                            "Acquiring",
                        )

                if self.active and time.monotonic() >= self.deadline:
                    try:
                        reading = self.session.read(
                            mode=self.run_options["read_mode"]
                        )

                        if self.recorder:
                            self.recorder.write(
                                reading["row"]
                            )

                        self.data.emit(self.key, reading)

                        count = self.run_options["count"]

                        if count and reading["sample"] >= count:
                            self._stop()

                        else:
                            self.deadline += (
                                self.run_options["interval"]
                            )

                            # Don't burst-read to catch up after
                            # a slow instrument conversion.
                            if self.deadline < time.monotonic():
                                self.deadline = (
                                    time.monotonic()
                                    + self.run_options["interval"]
                                )

                    except Exception as exc:
                        self._stop()
                        self.error.emit(
                            self.key,
                            f"Acquisition error: {exc}",
                        )

        except Exception as exc:
            self.error.emit(
                self.key,
                f"Connection failed: {exc}",
            )

        finally:
            self._stop()

            if self.session:
                try:
                    self.session.close()
                except Exception as exc:
                    self.error.emit(
                        self.key,
                        f"Error disconnecting: {exc}",
                    )

            self.offline.emit(self.key)


class LabConsole(QMainWindow):
    def __init__(self):
        super().__init__()

        self.setWindowTitle(
            "InstrumentScripts | Lab Console"
        )
        self.resize(1440, 940)

        pg.setConfigOptions(
            antialias=True,
            background="#172337",
            foreground="#d7e3f5",
        )

        self.workers = {}
        self.connected = set()
        self.running = set()
        self.arming = set()
        self.participants = set()
        self.gate = None
        self._close_pending = False

        self.chart_data = {
            key: {
                "x": deque(maxlen=400),
                "ys": [
                    deque(maxlen=400),
                    deque(maxlen=400),
                ],
            }
            for key in ("keithley", "daq")
        }

        self.last = {}

        self._build()
        self.setStyleSheet(THEME)
        self._refresh_ports()
        self._update_ui()

    def _build(self):
        root = QWidget()
        vertical = QVBoxLayout(root)

        heading = QLabel(
            "INSTRUMENTSCRIPTS   /   LAB CONSOLE"
        )
        heading.setStyleSheet(
            "color:#82e5cd;"
            "font-size:23px;"
            "font-weight:700"
        )

        vertical.addWidget(heading)

        vertical.addWidget(
            QLabel(
                "Configure every connected instrument, "
                "then acquire using one shared start control."
            )
        )

        self.tabs = QTabWidget()
        vertical.addWidget(self.tabs)

        self.setCentralWidget(root)

        self.setup = self._make_setup()
        self.config = self._make_settings()
        self.live = self._make_plots()
        self.scpi_page = self._make_scpi()

        self.tabs.addTab(
            scroll(self.setup),
            "1 · Setup & logging",
        )
        self.tabs.addTab(
            self.config,
            "2 · Keithley configuration",
        )
        self.tabs.addTab(
            self.live,
            "3 · Live measurements",
        )
        self.tabs.addTab(
            self.scpi_page,
            "4 · Advanced SCPI",
        )

        self.statusBar().showMessage(
            "Choose instruments, then connect them"
        )

    def _make_setup(self):
        page = QWidget()
        content = QVBoxLayout(page)
        content.setSpacing(12)

        top = QHBoxLayout()
        content.addLayout(top)

        # ---------------- Keithley connection ----------------

        kgroup = QGroupBox(
            "Keithley 6485 · current"
        )
        kform = QFormLayout(kgroup)

        self.k_count = pick((0, 1, 2))
        self.k_count.setCurrentText("2")
        self.k_count.currentTextChanged.connect(
            self._update_ui
        )

        self.port1 = pick(
            ("COM3", "COM4", "COM5"),
            True,
        )
        self.port2 = pick(
            ("COM4", "COM3", "COM5"),
            True,
        )

        self.baud = pick(
            (9600, 19200, 38400, 57600, 115200)
        )

        self.timeout = QSpinBox()
        self.timeout.setRange(1000, 120000)
        self.timeout.setValue(10000)

        self.backend = QLineEdit("@py")

        self.parity = pick(("none", "even", "odd"))
        self.stop_bits = pick(("1", "2"))
        self.flow = pick(("none", "rtscts", "xonxoff"))
        self.read_term = pick(("LF", "CR", "CRLF"))
        self.write_term = pick(("LF", "CR", "CRLF"))

        kform.addRow("Number of meters", self.k_count)
        kform.addRow("Keithley 1 port", self.port1)
        kform.addRow("Keithley 2 port", self.port2)
        kform.addRow("Baud", self.baud)
        kform.addRow("Timeout (ms)", self.timeout)
        kform.addRow("VISA backend", self.backend)

        kform.addRow(
            "Serial parity (single)",
            self.parity,
        )
        kform.addRow(
            "Stop bits (single)",
            self.stop_bits,
        )
        kform.addRow(
            "Flow control (single)",
            self.flow,
        )
        kform.addRow(
            "Read termination (single)",
            self.read_term,
        )
        kform.addRow(
            "Write termination (single)",
            self.write_term,
        )

        self.k_status = QLabel("Disconnected")
        self.k_status.setStyleSheet(
            "color:#f0bf83"
        )
        kform.addRow("Status", self.k_status)

        self.k_connect = btn(
            "Connect Keithley",
            lambda: self._connect("keithley"),
            True,
        )

        self.k_disconnect = btn(
            "Disconnect Keithley",
            lambda: self._disconnect("keithley"),
        )

        row = QHBoxLayout()
        row.addWidget(self.k_connect)
        row.addWidget(self.k_disconnect)
        kform.addRow(row)

        top.addWidget(kgroup, 1)

        # ---------------- USB-6001 connection ----------------

        dgroup = QGroupBox(
            "NI USB-6001 · temperature"
        )
        dform = QFormLayout(dgroup)

        self.d_enabled = QCheckBox(
            "Include USB-6001"
        )
        self.d_enabled.toggled.connect(
            self._update_ui
        )

        self.d_device = pick(("Dev1",), True)

        self.ai1 = pick(range(8))
        self.ai2 = pick(range(8))
        self.ai2.setCurrentText("1")

        self.samples = QSpinBox()
        self.samples.setRange(1, 10000)
        self.samples.setValue(10)

        self.vmin = QDoubleSpinBox()
        self.vmax = QDoubleSpinBox()

        for widget in (self.vmin, self.vmax):
            widget.setRange(-10, 10)
            widget.setDecimals(3)

        self.vmin.setValue(-10)
        self.vmax.setValue(10)

        self.calibration = {}

        dform.addRow(self.d_enabled)
        dform.addRow("DAQ device", self.d_device)
        dform.addRow("Thermocouple 1 input", self.ai1)
        dform.addRow("Thermocouple 2 input", self.ai2)
        dform.addRow("Samples averaged", self.samples)
        dform.addRow("Voltage minimum", self.vmin)
        dform.addRow("Voltage maximum", self.vmax)

        for n in (1, 2):
            for tag, desc, value, lower, upper, digits in (
                ("ref", "Reference V", 1.25, -10, 10, 5),
                ("slope", "Volts per °C", 0.005, 0.000001, 1, 7),
                ("offset", "Offset °C", 0, -500, 500, 3),
            ):
                widget = QDoubleSpinBox()
                widget.setRange(lower, upper)
                widget.setDecimals(digits)
                widget.setValue(value)

                self.calibration[(n, tag)] = widget

                dform.addRow(
                    f"TC{n} {desc}",
                    widget,
                )

        self.d_status = QLabel("Disconnected")
        self.d_status.setStyleSheet(
            "color:#f0bf83"
        )
        dform.addRow("Status", self.d_status)

        self.d_connect = btn(
            "Connect USB-6001",
            lambda: self._connect("daq"),
            True,
        )

        self.d_disconnect = btn(
            "Disconnect DAQ",
            lambda: self._disconnect("daq"),
        )

        row = QHBoxLayout()
        row.addWidget(self.d_connect)
        row.addWidget(self.d_disconnect)
        dform.addRow(row)

        top.addWidget(dgroup, 1)

        # ---------------- Instrument discovery ----------------

        discovery = QHBoxLayout()

        discovery.addWidget(
            btn(
                "Refresh available COM ports / DAQ devices",
                self._refresh_ports,
            )
        )

        self.connect_all = btn(
            "Connect Selected",
            self._connect_all,
            True,
        )
        discovery.addWidget(self.connect_all)
        discovery.addStretch()

        content.addLayout(discovery)

        # ---------------- Acquisition settings ----------------

        control = QGroupBox(
            "Unified acquisition settings"
        )
        form = QFormLayout(control)

        self.interval = QDoubleSpinBox()
        self.interval.setRange(0.05, 3600)
        self.interval.setDecimals(2)
        self.interval.setValue(0.5)
        self.interval.setSuffix(" s")

        self.count = QSpinBox()
        self.count.setRange(0, 100000000)
        self.count.setSpecialValueText("Unlimited")
        self.count.setValue(0)

        self.history = QSpinBox()
        self.history.setRange(20, 50000)
        self.history.setValue(400)
        self.history.valueChanged.connect(
            self._change_history
        )

        self.unit = pick(("pA", "nA", "A"))
        self.unit.currentTextChanged.connect(
            self._draw
        )

        self.mode = pick(("fresh", "latest"))

        self.prepare = QCheckBox(
            "Configure Keithley immediate triggering at run start"
        )
        self.prepare.setChecked(True)

        form.addRow("Requested interval", self.interval)
        form.addRow("Measurement count", self.count)
        form.addRow("Plot history (points)", self.history)
        form.addRow("Current units", self.unit)
        form.addRow("Keithley read mode", self.mode)
        form.addRow(self.prepare)

        content.addWidget(control)

        # ---------------- CSV configuration ----------------

        csvgroup = QGroupBox(
            "Data recording (independent files with a shared start)"
        )
        csvform = QFormLayout(csvgroup)

        self.save_k = QCheckBox("Save Keithley CSV")
        self.save_d = QCheckBox("Save DAQ CSV")

        self.save_k.setChecked(True)
        self.save_d.setChecked(True)

        suffix = datetime.now().strftime(
            "%Y%m%d_%H%M%S"
        )

        self.k_path = QLineEdit(
            f"logs/current_{suffix}.csv"
        )
        self.d_path = QLineEdit(
            f"logs/temperature_{suffix}.csv"
        )

        for name, checkbox, field in (
            ("Keithley CSV", self.save_k, self.k_path),
            ("DAQ CSV", self.save_d, self.d_path),
        ):
            row = QHBoxLayout()
            row.addWidget(checkbox)
            row.addWidget(field, 1)

            row.addWidget(
                btn(
                    "Browse",
                    lambda _=False, f=field: self._browse(f),
                )
            )

            csvform.addRow(name, row)

        csvform.addRow(
            QLabel(
                "Append mode; existing CSV columns must match. "
                "Use distinct filenames per run."
            )
        )
        content.addWidget(csvgroup)

        # ---------------- Shared run controls ----------------

        row = QHBoxLayout()

        self.once_btn = btn(
            "Read All Once",
            lambda: self._start_all(one=True),
        )

        self.start_btn = btn(
            "▶ Start All",
            self._start_all,
            True,
        )

        self.stop_btn = btn(
            "■ Stop All",
            self._stop_all,
        )
        self.stop_btn.setObjectName("stop")

        for widget in (
            self.once_btn,
            self.start_btn,
            self.stop_btn,
        ):
            row.addWidget(widget)

        content.addLayout(row)

        content.addWidget(
            QLabel(
                "Start All arms both acquisition workers first, "
                "then releases them at a common software start time. "
                "Not hardware-synchronized."
            )
        )

        content.addStretch()
        return page

    def _make_settings(self):
        page = QWidget()
        layout = QVBoxLayout(page)

        layout.addWidget(
            QLabel(
                "Connect the Keithley instruments first. "
                "Readback never changes settings; "
                "applying checked rows does."
            )
        )

        actions = QHBoxLayout()

        actions.addWidget(
            btn(
                "Read Current Settings",
                lambda: self._request_settings(False),
            )
        )

        actions.addWidget(
            btn(
                "Read All 22 Settings (slower)",
                lambda: self._request_settings(True),
            )
        )

        actions.addWidget(QLabel("Apply to:"))

        self.target = pick(
            ("Meter 1", "Meter 2", "Both")
        )
        actions.addWidget(self.target)

        self.apply_button = btn(
            "Apply Checked Settings",
            self._apply_settings,
            True,
        )

        actions.addWidget(self.apply_button)
        actions.addStretch()
        layout.addLayout(actions)

        self.settings_note = QLabel(
            "Not connected: connect Keithley under "
            "Setup & logging to read or apply settings."
        )
        self.settings_note.setWordWrap(True)
        layout.addWidget(self.settings_note)

        self.setting_table = QTableWidget(
            len(SETTINGS),
            5,
        )

        self.setting_table.setHorizontalHeaderLabels(
            (
                "Change?",
                "Setting",
                "Meter 1 now",
                "Meter 2 now",
                "Requested value",
            )
        )

        header = self.setting_table.horizontalHeader()

        header.setSectionResizeMode(
            1,
            QHeaderView.ResizeMode.Stretch,
        )
        header.setSectionResizeMode(
            4,
            QHeaderView.ResizeMode.Stretch,
        )

        self.setting_table.setMinimumHeight(500)

        self.checks = []
        self.inputs = []

        for i, (
            name,
            _command,
            kind,
            allowed,
        ) in enumerate(SETTINGS):

            check = QCheckBox()
            self.setting_table.setCellWidget(
                i,
                0,
                check,
            )
            self.checks.append(check)

            self.setting_table.setItem(
                i,
                1,
                QTableWidgetItem(name),
            )

            for col in (2, 3):
                self.setting_table.setItem(
                    i,
                    col,
                    QTableWidgetItem("—"),
                )

            if kind == "choice":
                entry = pick(allowed)
            else:
                entry = QLineEdit()

            self.setting_table.setCellWidget(
                i,
                4,
                entry,
            )
            self.inputs.append(entry)

        layout.addWidget(self.setting_table)

        layout.addWidget(
            QLabel(
                "Advanced SCPI remains available for additional "
                "settings. Set zero-check OFF for normal "
                "current acquisition."
            )
        )

        return page

    def _make_plots(self):
        page = QWidget()
        layout = QVBoxLayout(page)

        self.readouts = QLabel("No measurements yet")
        self.readouts.setStyleSheet(
            "color:#80e3ca;"
            "font-size:15px;"
            "font-weight:600"
        )
        layout.addWidget(self.readouts)

        layout.addWidget(
            QLabel(
                "Keithley currents (top) and USB-6001 temperatures "
                "(bottom) update independently after the common start."
            )
        )

        grid = QGridLayout()

        self.curves = {}
        self.plots = {}

        configurations = (
            (
                "keithley",
                0,
                "Current",
                ("Keithley 1", "Keithley 2"),
                ("#4ce3c7", "#f0bc70"),
            ),
            (
                "daq",
                1,
                "Temperature",
                ("TC1", "TC2"),
                ("#82b5ff", "#d6a3ff"),
            ),
        )

        for key, row, axis_label, names, colors in configurations:
            for i in (0, 1):
                plot = pg.PlotWidget()

                plot.setTitle(names[i])
                plot.setLabel(
                    "bottom",
                    "Elapsed time",
                    units="s",
                )
                plot.setLabel(
                    "left",
                    axis_label,
                    units="pA" if key == "keithley" else "°C",
                )

                plot.showGrid(
                    x=True,
                    y=True,
                    alpha=0.25,
                )
                plot.setMinimumHeight(215)

                self.plots[(key, i)] = plot
                self.curves[(key, i)] = plot.plot(
                    pen=pg.mkPen(colors[i], width=2)
                )

                grid.addWidget(plot, row, i)

        layout.addLayout(grid, 1)
        return page

    def _make_scpi(self):
        page = QWidget()
        layout = QVBoxLayout(page)

        layout.addWidget(
            QLabel(
                "Keithley SCPI console · available while "
                "connected and not acquiring."
            )
        )

        controls = QHBoxLayout()

        self.scpi_target = pick(
            ("Meter 1", "Meter 2", "Both")
        )

        self.scpi_input = QLineEdit()
        self.scpi_input.setPlaceholderText(
            "e.g. :SENS:CURR:NPLC?"
        )

        controls.addWidget(self.scpi_target)
        controls.addWidget(self.scpi_input, 1)

        controls.addWidget(
            btn(
                "Query",
                lambda: self._scpi(True),
            )
        )
        controls.addWidget(
            btn(
                "Write",
                lambda: self._scpi(False),
            )
        )

        layout.addLayout(controls)

        row = QHBoxLayout()

        shortcuts = (
            ("Identify", "*IDN?", True),
            ("Error Queue", ":SYST:ERR?", True),
            ("Zero Check OFF", ":SYST:ZCH OFF", False),
        )

        for name, command, is_query in shortcuts:
            row.addWidget(
                btn(
                    name,
                    lambda _=False, c=command, q=is_query:
                        self._scpi(q, c),
                )
            )

        layout.addLayout(row)

        self.console = QTextEdit()
        self.console.setReadOnly(True)
        layout.addWidget(self.console, 1)

        return page

    def _refresh_ports(self):
        try:
            from serial.tools.list_ports import comports

            ports = [
                port.device
                for port in comports()
            ]

            for box in (self.port1, self.port2):
                previous = box.currentText()

                box.clear()
                box.addItems(
                    ports or ["COM3", "COM4", "COM5"]
                )
                box.setCurrentText(previous)

            message = ", ".join(ports) or "none"

            self.statusBar().showMessage(
                f"Serial ports: {message}"
            )

        except Exception as exc:
            self.statusBar().showMessage(
                f"COM discovery: {exc}"
            )

        try:
            from usb6001.driver import available_devices

            names = available_devices()

            if names:
                previous = self.d_device.currentText()

                self.d_device.clear()
                self.d_device.addItems(names)

                if previous in names:
                    self.d_device.setCurrentText(previous)

        except Exception:
            # USB-6001 may not be installed on every workstation.
            pass

    def _selected(self):
        selected = []

        if int(self.k_count.currentText()) > 0:
            selected.append("keithley")

        if self.d_enabled.isChecked():
            selected.append("daq")

        return selected

    def _config(self, key):
        if key == "keithley":
            port1 = self.port1.currentText().strip()
            port2 = self.port2.currentText().strip()

            if not port1:
                raise ValueError(
                    "Select the Keithley 1 COM port"
                )

            if int(self.k_count.currentText()) == 2:
                if not port2 or port1.upper() == port2.upper():
                    raise ValueError(
                        "Choose two different Keithley COM ports"
                    )

            mode = (
                "dual"
                if self.k_count.currentText() == "2"
                else "single"
            )

            config = {
                "port1": port1,
                "port2": port2,
                "baud": int(self.baud.currentText()),
                "timeout": self.timeout.value(),
                "backend": self.backend.text().strip() or "@py",
                "parity": self.parity.currentText(),
                "stop_bits": int(self.stop_bits.currentText()),
                "flow": self.flow.currentText(),
                "read_term": self.read_term.currentText(),
                "write_term": self.write_term.currentText(),
            }

            return mode, config

        if self.ai1.currentText() == self.ai2.currentText():
            raise ValueError(
                "Select different AI channels for TC1 and TC2"
            )

        if self.vmin.value() >= self.vmax.value():
            raise ValueError(
                "DAQ minimum voltage must be below maximum voltage"
            )

        config = {
            "device": self.d_device.currentText().strip(),
            "ai1": int(self.ai1.currentText()),
            "ai2": int(self.ai2.currentText()),
            "samples": self.samples.value(),
            "vmin": self.vmin.value(),
            "vmax": self.vmax.value(),
        }

        for n in (1, 2):
            for tag in ("ref", "slope", "offset"):
                config[f"{tag}{n}"] = (
                    self.calibration[(n, tag)].value()
                )

        return "daq", config

    def _connect_all(self):
        selected = self._selected()

        if not selected:
            QMessageBox.information(
                self,
                "Instrument selection",
                "Choose at least one instrument.",
            )
            return

        for key in selected:
            self._connect(key)

    def _connect(self, key):
        if key in self.workers:
            self.statusBar().showMessage(
                f"{key} is already connected or connecting"
            )
            return

        try:
            if key not in self._selected():
                raise ValueError(
                    f"Enable {key} in the setup first"
                )

            mode, config = self._config(key)

            worker = DeviceWorker(
                key,
                mode,
                config,
            )

            worker.online.connect(self._on_online)
            worker.offline.connect(self._on_offline)
            worker.status.connect(self._on_status)
            worker.armed.connect(self._on_armed)
            worker.started_run.connect(self._on_started)
            worker.stopped_run.connect(self._on_stopped)
            worker.data.connect(self._on_data)
            worker.settings.connect(self._on_settings)
            worker.response.connect(self._on_response)
            worker.error.connect(self._on_error)
            worker.finished.connect(self._on_thread_finished)

            self.workers[key] = worker
            worker.start()

            self._update_ui()

        except Exception as exc:
            QMessageBox.warning(
                self,
                "Connection error",
                str(exc),
            )

    def _disconnect(self, key):
        worker = self.workers.get(key)

        if worker:
            if self.gate:
                self._stop_all()

            worker.send("disconnect")

            self.statusBar().showMessage(
                f"Disconnecting {key}..."
            )

    def _browse(self, field):
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Choose CSV file",
            field.text(),
            "CSV files (*.csv)",
        )

        if path:
            field.setText(path)

    def _start_all(self, checked=False, one=False):
        selected = self._selected()

        if not selected:
            QMessageBox.information(
                self,
                "Nothing selected",
                "Choose at least one instrument.",
            )
            return

        missing = [
            key
            for key in selected
            if key not in self.connected
        ]

        if missing:
            QMessageBox.warning(
                self,
                "Connect first",
                "Connect all selected instruments before starting: "
                + ", ".join(missing),
            )
            return

        if self.gate or self.running or self.participants:
            QMessageBox.warning(
                self,
                "Busy",
                "Stop the existing acquisition first.",
            )
            return

        paths = {}

        try:
            for key in selected:
                enabled = (
                    self.save_k.isChecked()
                    if key == "keithley"
                    else self.save_d.isChecked()
                )

                field = (
                    self.k_path
                    if key == "keithley"
                    else self.d_path
                )

                path = (
                    field.text().strip()
                    if enabled
                    else None
                )

                if enabled and not path:
                    raise ValueError(
                        f"Choose a CSV path for {key} "
                        "or disable its logging"
                    )

                paths[key] = path

            nonempty = [
                str(Path(path).resolve()).casefold()
                for path in paths.values()
                if path
            ]

            if len(nonempty) != len(set(nonempty)):
                raise ValueError(
                    "Keithley and DAQ must use different CSV files"
                )

        except Exception as exc:
            QMessageBox.warning(
                self,
                "CSV setup",
                str(exc),
            )
            return

        for key in selected:
            self._clear_charts(key)

        self.gate = StartGate()
        self.arming = set(selected)
        self.participants = set(selected)

        for key in selected:
            self.workers[key].send(
                "arm",
                gate=self.gate,
                interval=self.interval.value(),
                count=1 if one else self.count.value(),
                read_mode=self.mode.currentText(),
                prepare=self.prepare.isChecked(),
                csv_path=paths[key],
            )

        self.statusBar().showMessage(
            "Preparing all selected instruments "
            "for simultaneous start..."
        )
        self._update_ui()

    def _stop_all(self):
        if self.gate:
            self.gate.cancel()
            self.gate = None

        self.arming.clear()

        for worker in self.workers.values():
            worker.send("stop")

        self.statusBar().showMessage(
            "Stopping instruments "
            "(in-progress reads must finish)..."
        )
        self._update_ui()

    def _require_keithley(self):
        if "keithley" not in self.connected:
            QMessageBox.information(
                self,
                "Connect Keithley first",
                "In Setup & logging, choose 1 or 2 Keithleys "
                "and click Connect Keithley. Current-settings "
                "readback and Apply are available after connection.",
            )

            self.tabs.setCurrentIndex(0)
            return None

        if "keithley" in self.running or self.gate:
            QMessageBox.warning(
                self,
                "Acquisition active",
                "Stop acquisition before changing "
                "instrument settings.",
            )
            return None

        return self.workers["keithley"]

    def _request_settings(self, all_settings):
        worker = self._require_keithley()

        if worker:
            worker.send(
                "settings",
                names=None if all_settings else CORE_SETTINGS,
            )

            self.settings_note.setText(
                "Reading current values from the instrument..."
            )

    def _apply_settings(self):
        worker = self._require_keithley()

        if not worker:
            return

        changes = []

        for i, (name, _, _, _) in enumerate(SETTINGS):
            if self.checks[i].isChecked():
                widget = self.inputs[i]

                value = (
                    widget.currentText()
                    if isinstance(widget, QComboBox)
                    else widget.text().strip()
                )

                changes.append((name, value))

        if not changes:
            QMessageBox.information(
                self,
                "Nothing to apply",
                "Tick the Change? checkbox beside "
                "at least one setting.",
            )
            return

        self.console.append(
            f"Applying {len(changes)} setting(s)..."
        )

        worker.send(
            "apply",
            changes=changes,
            target=self.target.currentText(),
        )

        self.settings_note.setText(
            "Sending checked settings; "
            "instrument readback follows."
        )

    def _scpi(self, query, command=None):
        worker = self._require_keithley()

        if not worker:
            return

        text = (
            command
            if command is not None
            else self.scpi_input.text()
        ).strip()

        if not text:
            return

        if query and not text.endswith("?"):
            text += "?"

        if not query:
            confirm = QMessageBox.question(
                self,
                "Send SCPI",
                f"Write to {self.scpi_target.currentText()}:\n"
                f"{text}\n\nContinue?",
            )

            if confirm != QMessageBox.StandardButton.Yes:
                return

        self.console.append("> " + text)

        worker.send(
            "scpi",
            target=self.scpi_target.currentText(),
            command=text,
            query=query,
        )

    @Slot(str, object)
    def _on_online(self, key, identities):
        self.connected.add(key)

        self._set_status(
            key,
            "Connected: "
            + " | ".join(str(x) for x in identities),
        )
        self._update_ui()

    @Slot(str)
    def _on_offline(self, key):
        self.connected.discard(key)
        self.running.discard(key)
        self.arming.discard(key)
        self.participants.discard(key)

        if not self.participants:
            self.gate = None

        self._set_status(key, "Disconnected")
        self._update_ui()

    @Slot(str, str)
    def _on_status(self, key, message):
        self._set_status(key, message)
        self.statusBar().showMessage(
            f"{key}: {message}"
        )

    def _set_status(self, key, message):
        widget = (
            self.k_status
            if key == "keithley"
            else self.d_status
        )

        widget.setText(message)

    @Slot(str)
    def _on_armed(self, key):
        if key not in self.arming or not self.gate:
            return

        self.arming.remove(key)

        if not self.arming:
            self.gate.release()

            self.statusBar().showMessage(
                "Start All released — "
                "workers launching acquisition"
            )

    @Slot(str)
    def _on_started(self, key):
        self.running.add(key)
        self._update_ui()

    @Slot(str)
    def _on_stopped(self, key):
        self.running.discard(key)
        self.arming.discard(key)
        self.participants.discard(key)

        if not self.participants:
            self.gate = None

        self._update_ui()

    @Slot(str, object)
    def _on_data(self, key, result):
        data = self.chart_data[key]
        data["x"].append(result["elapsed"])

        for i, value in enumerate(result["values"]):
            data["ys"][i].append(value)

        self.last[key] = result
        self._draw()

    @Slot(object)
    def _on_settings(self, settings):
        for i, (
            name,
            _path,
            kind,
            choices,
        ) in enumerate(SETTINGS):

            for meter_index, column in (
                (0, 2),
                (1, 3),
            ):
                if meter_index < len(settings):
                    value = settings[meter_index].get(
                        name,
                        "Not read",
                    )
                else:
                    value = "—"

                self.setting_table.item(
                    i,
                    column,
                ).setText(str(value))

            if not self.checks[i].isChecked() and settings:
                existing = str(
                    settings[0].get(name, "")
                )

                widget = self.inputs[i]

                if kind == "choice":
                    normalized = {
                        "1": "ON",
                        "0": "OFF",
                    }.get(
                        existing.strip().upper(),
                        existing.strip().upper(),
                    )

                    if normalized in choices:
                        widget.setCurrentText(normalized)

                elif (
                    existing
                    and not existing.startswith("Unavailable")
                    and existing != "Not read"
                ):
                    widget.setText(existing)

        self.settings_note.setText(
            "Current values retrieved. Tick only the settings "
            "to change; then press Apply Checked Settings."
        )
        self._update_ui()

    @Slot(str)
    def _on_response(self, text):
        self.console.append(text)
        self.statusBar().showMessage(text)

    @Slot(str, str)
    def _on_error(self, key, message):
        if self.gate:
            self.gate.cancel()
            self.gate = None
            self.arming.clear()

            for worker in self.workers.values():
                worker.send("stop")

        self.statusBar().showMessage(
            f"{key}: {message}"
        )

        QMessageBox.warning(
            self,
            f"{key} error",
            message,
        )
        self._update_ui()

    @Slot()
    def _on_thread_finished(self):
        thread = self.sender()

        for key, worker in list(self.workers.items()):
            if worker is thread:
                self.workers.pop(key, None)
                break

        self._update_ui()

    def _clear_charts(self, key):
        data = self.chart_data[key]
        data["x"].clear()

        for values in data["ys"]:
            values.clear()

        self.last.pop(key, None)
        self._draw()

    def _change_history(self, history):
        for data in self.chart_data.values():
            data["x"] = deque(
                data["x"],
                maxlen=history,
            )

            data["ys"] = [
                deque(y, maxlen=history)
                for y in data["ys"]
            ]

        self._draw()

    def _draw(self, *_):
        current_factor = {
            "pA": 1e12,
            "nA": 1e9,
            "A": 1,
        }[self.unit.currentText()]

        output = []

        for key in ("keithley", "daq"):
            data = self.chart_data[key]

            factor = (
                current_factor
                if key == "keithley"
                else 1
            )

            for i in (0, 1):
                plot = self.plots[(key, i)]

                if key == "keithley":
                    axis_name = "Current"
                    axis_unit = self.unit.currentText()
                else:
                    axis_name = "Temperature"
                    axis_unit = "°C"

                plot.setLabel(
                    "left",
                    axis_name,
                    units=axis_unit,
                )

                self.curves[(key, i)].setData(
                    list(data["x"]),
                    [
                        value * factor
                        for value in data["ys"][i]
                    ],
                )

            result = self.last.get(key)

            if result:
                values = result["values"]

                unit = (
                    self.unit.currentText()
                    if key == "keithley"
                    else "°C"
                )

                title = (
                    "Keithley"
                    if key == "keithley"
                    else "Temperature"
                )

                shown = [
                    f"{value * factor:+.5g} {unit}"
                    for value in values
                ]

                output.append(
                    f"{title}: "
                    + "  |  ".join(shown)
                )

                if len(values) == 2:
                    difference = (
                        values[0] - values[1]
                    ) * factor

                    output.append(
                        f"Δ = {difference:+.5g} {unit}"
                    )

        self.readouts.setText(
            "     ·     ".join(output)
            or "No measurements yet"
        )

    def _update_ui(self, *_):
        count = int(self.k_count.currentText())

        k_connected = "keithley" in self.connected
        d_connected = "daq" in self.connected

        busy = bool(
            self.gate
            or self.running
            or self.arming
            or self.participants
        )

        self.port2.setEnabled(
            count == 2
            and "keithley" not in self.workers
            and not busy
        )

        for widget in (
            self.k_count,
            self.port1,
            self.baud,
            self.timeout,
            self.backend,
        ):
            widget.setEnabled(
                "keithley" not in self.workers
                and not busy
            )

        for widget in (
            self.parity,
            self.stop_bits,
            self.flow,
            self.read_term,
            self.write_term,
        ):
            widget.setEnabled(
                count == 1
                and "keithley" not in self.workers
                and not busy
            )

        daq_controls = (
            self.d_enabled,
            self.d_device,
            self.ai1,
            self.ai2,
            self.samples,
            self.vmin,
            self.vmax,
            *self.calibration.values(),
        )

        for widget in daq_controls:
            widget.setEnabled(
                "daq" not in self.workers
                and not busy
            )

        self.k_connect.setEnabled(
            count > 0
            and "keithley" not in self.workers
        )

        self.d_connect.setEnabled(
            self.d_enabled.isChecked()
            and "daq" not in self.workers
        )

        self.k_disconnect.setEnabled(
            "keithley" in self.workers
        )

        self.d_disconnect.setEnabled(
            "daq" in self.workers
        )

        self.connect_all.setEnabled(
            not busy and bool(self._selected())
        )

        # Leave Apply clickable when idle so it can explain
        # why an instrument is not available.
        self.apply_button.setEnabled(not busy)

        targets = (
            ("Meter 1", "Meter 2", "Both")
            if count == 2
            else ("Meter 1",)
        )

        for chooser in (self.target, self.scpi_target):
            previous = chooser.currentText()

            current = tuple(
                chooser.itemText(i)
                for i in range(chooser.count())
            )

            if current != targets:
                chooser.clear()
                chooser.addItems(targets)

                if previous in targets:
                    chooser.setCurrentText(previous)

        self.once_btn.setEnabled(not busy)
        self.start_btn.setEnabled(not busy)
        self.stop_btn.setEnabled(busy)

        self.plots[("keithley", 0)].setVisible(
            count > 0 or k_connected
        )

        self.plots[("keithley", 1)].setVisible(
            count == 2
            or (
                k_connected
                and self.workers["keithley"].mode == "dual"
            )
        )

        for i in (0, 1):
            self.plots[("daq", i)].setVisible(
                self.d_enabled.isChecked()
                or d_connected
            )

        if not k_connected:
            self.settings_note.setText(
                "Not connected: connect Keithley under "
                "Setup & logging to read or apply settings."
            )

    def closeEvent(self, event):
        if self.workers:
            event.ignore()

            if not self._close_pending:
                self._close_pending = True
                self._stop_all()

                for worker in self.workers.values():
                    worker.send("disconnect")

            # Let hardware reads finish before closing Qt.
            from PySide6.QtCore import QTimer

            QTimer.singleShot(250, self.close)

        else:
            event.accept()


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    window = LabConsole()
    window.show()

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

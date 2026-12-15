
"""InstrumentScripts Lab Console.

Supports:
    - Zero, one, or two Keithley 6485 picoammeters
    - NI USB-6001 with two thermocouple channels
    - Any combination of the above

Run:
    py instrument_gui.py

Uses the existing instrument_gui_backend.py and instrument drivers.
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

from PySide6.QtCore import QThread, QTimer, Signal, Slot
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from instrument_gui_backend import (
    InstrumentSession,
    CsvRecorder,
    SETTINGS,
)


CORE_SETTINGS = (
    "Auto range",
    "Current range (A)",
    "Integration (NPLC)",
    "Median filter",
    "Median rank",
    "Digital average",
    "Average count",
    "Autozero",
    "Zero check",
    "Zero correct",
)


STYLE = """
QWidget {
    background: #111827;
    color: #e7eef9;
    font: 10pt 'Segoe UI';
}

QMainWindow, QTabWidget::pane {
    background: #101725;
}

QGroupBox {
    border: 1px solid #34465d;
    border-radius: 9px;
    margin-top: 15px;
    padding: 13px 9px 9px;
    font-weight: 600;
}

QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 5px;
    color: #82dfcc;
}

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox,
QTextEdit, QTableWidget {
    background: #1c2a3d;
    color: #eaf1fb;
    border: 1px solid #3b5069;
    border-radius: 5px;
    padding: 5px;
}

QHeaderView::section {
    background: #23354a;
    border: none;
    padding: 7px;
}

QPushButton {
    background: #263c52;
    border: 1px solid #44617b;
    border-radius: 7px;
    padding: 9px 13px;
    font-weight: 600;
}

QPushButton:hover {
    background: #375974;
}

QPushButton:disabled {
    background: #1c2736;
    color: #7e8da2;
}

QPushButton#primary {
    background: #078b78;
    border-color: #13baa0;
    color: white;
}

QPushButton#primary:hover {
    background: #0aa88d;
}

QPushButton#danger {
    background: #713b43;
    border-color: #b65b69;
}

QTabBar::tab {
    background: #22354a;
    padding: 10px 16px;
    margin-right: 3px;
    border-radius: 5px;
}

QTabBar::tab:selected {
    background: #0d7769;
}
"""


def choose(values, editable=False):
    box = QComboBox()
    box.addItems([str(value) for value in values])
    box.setEditable(editable)
    return box


def button(title, action, primary=False):
    b = QPushButton(title)

    if primary:
        b.setObjectName("primary")

    b.clicked.connect(action)
    return b


def scrolling(widget):
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setWidget(widget)
    return area


class StartGate:
    """Coordinate software start requests across instrument workers."""

    def __init__(self):
        self.event = threading.Event()
        self.start_at = None
        self.cancelled = False

    def release(self):
        self.start_at = time.monotonic() + 0.25
        self.event.set()

    def cancel(self):
        self.cancelled = True
        self.event.set()


class InstrumentWorker(QThread):
    """Independent hardware worker for each instrument group."""

    connected = Signal(str, object)
    disconnected = Signal(str)
    status = Signal(str, str)

    armed = Signal(str)
    run_started = Signal(str)
    run_stopped = Signal(str)

    measured = Signal(str, object)
    configuration = Signal(object)
    response = Signal(str)
    error = Signal(str, str)

    def __init__(self, key, kind, config):
        super().__init__()

        self.key = key
        self.kind = kind
        self.config = config

        self.requests = queue.Queue()
        self.session = None
        self.csv = None

        self.active = False
        self.gate = None
        self.options = {}

        self.deadline = 0.0
        self.shutdown = False
        self.shared_start = None

    def send(self, action, **kwargs):
        self.requests.put((action, kwargs))

    def _stop(self):
        had_run = self.active or self.gate is not None

        self.active = False
        self.gate = None

        if self.csv is not None:
            try:
                self.csv.close()
            finally:
                self.csv = None

        if had_run:
            self.run_stopped.emit(self.key)
            self.status.emit(
                self.key,
                "Connected · idle",
            )

    def _settings(self, selected=None):
        """Retrieve Keithley settings without modifying them."""

        data = []

        for meter in self.session._meters():
            current = {}

            for name, command, _type, _allowed in SETTINGS:
                if selected is not None and name not in selected:
                    continue

                try:
                    inst = meter.instrument
                    previous_timeout = inst.timeout

                    inst.timeout = min(
                        previous_timeout,
                        1500,
                    )

                    try:
                        current[name] = meter.query(
                            command + "?"
                        ).strip()

                    finally:
                        inst.timeout = previous_timeout

                except Exception as exc:
                    current[name] = (
                        f"Unavailable ({type(exc).__name__})"
                    )

            data.append(current)

        self.configuration.emit(data)

    def _command(self, action, args):
        if action == "disconnect":
            self._stop()
            self.shutdown = True

        elif action == "stop":
            self._stop()

        elif action == "arm":
            if self.active or self.gate is not None:
                raise RuntimeError(
                    "Instrument is already running or armed"
                )

            self.options = args
            self.shared_start = None

            # Prepare the CSV before releasing the shared start.
            if args["csv"]:
                self.csv = CsvRecorder(
                    args["csv"],
                    self.session.csv_header,
                )

            if args["prepare"] and self.kind != "daq":
                self.session.prepare_trigger()

            self.gate = args["gate"]

            self.status.emit(
                self.key,
                "Armed · awaiting shared start",
            )
            self.armed.emit(self.key)

        elif action == "settings":
            if self.active or self.gate is not None:
                raise RuntimeError(
                    "Stop acquisition before reading settings"
                )

            if self.kind != "daq":
                self.status.emit(
                    self.key,
                    "Reading Keithley settings...",
                )

                self._settings(args.get("names"))

                self.status.emit(
                    self.key,
                    "Connected · idle",
                )

        elif action == "apply":
            if self.active or self.gate is not None:
                raise RuntimeError(
                    "Stop acquisition before changing settings"
                )

            for name, value in args["changes"]:
                message = self.session.apply_setting(
                    name,
                    value,
                    args["target"],
                )

                self.response.emit(message)

            self._settings(CORE_SETTINGS)

        elif action == "scpi":
            if self.active or self.gate is not None:
                raise RuntimeError(
                    "Stop acquisition before using SCPI"
                )

            replies = self.session.scpi(
                args["target"],
                args["text"],
                args["query"],
            )

            for i, reply in enumerate(replies, 1):
                self.response.emit(
                    f"Meter {i}: {reply}"
                )

        else:
            raise ValueError(
                f"Unknown worker command {action!r}"
            )

    def run(self):
        try:
            self.session = InstrumentSession(
                self.kind,
                self.config,
            )

            self.status.emit(
                self.key,
                "Connecting...",
            )

            identities = self.session.connect()

            self.connected.emit(
                self.key,
                identities,
            )

            self.status.emit(
                self.key,
                "Connected · idle",
            )

            if self.kind != "daq":
                self.send(
                    "settings",
                    names=CORE_SETTINGS,
                )

            while not self.shutdown:
                delay = 0.04

                if self.active:
                    delay = min(
                        delay,
                        max(
                            0,
                            self.deadline - time.monotonic(),
                        ),
                    )

                try:
                    action, args = self.requests.get(
                        timeout=delay
                    )

                except queue.Empty:
                    action = None
                    args = {}

                if action is not None:
                    try:
                        self._command(
                            action,
                            args,
                        )

                    except Exception as exc:
                        if self.gate is not None:
                            self.gate.cancel()

                        self._stop()

                        if action == "arm":
                            self.run_stopped.emit(self.key)

                        self.error.emit(
                            self.key,
                            f"{type(exc).__name__}: {exc}",
                        )

                gate = self.gate

                if gate is not None and gate.event.is_set():
                    if gate.cancelled:
                        self._stop()

                    elif time.monotonic() >= gate.start_at:
                        self.shared_start = gate.start_at

                        self.session.begin()
                        self.deadline = gate.start_at

                        self.gate = None
                        self.active = True

                        self.run_started.emit(self.key)

                        self.status.emit(
                            self.key,
                            "Acquiring",
                        )

                if (
                    self.active
                    and time.monotonic() >= self.deadline
                ):
                    try:
                        reading = self.session.read(
                            mode=self.options["read_mode"]
                        )

                        # Use a common elapsed-time origin
                        # across Keithley and DAQ plots.
                        reading["elapsed"] = (
                            time.monotonic()
                            - self.shared_start
                        )

                        if self.csv is not None:
                            self.csv.write(reading["row"])

                        self.measured.emit(
                            self.key,
                            reading,
                        )

                        limit = self.options["count"]

                        if (
                            limit
                            and reading["sample"] >= limit
                        ):
                            self._stop()

                        else:
                            self.deadline += (
                                self.options["interval"]
                            )

                            # Don't burst-read after a slow conversion.
                            if self.deadline < time.monotonic():
                                self.deadline = (
                                    time.monotonic()
                                    + self.options["interval"]
                                )

                    except Exception as exc:
                        self._stop()

                        self.error.emit(
                            self.key,
                            f"Acquisition failed: {exc}",
                        )

        except Exception as exc:
            self.error.emit(
                self.key,
                f"Connection failed: {exc}",
            )

        finally:
            self._stop()

            if self.session is not None:
                try:
                    self.session.close()

                except Exception as exc:
                    self.error.emit(
                        self.key,
                        f"Disconnect error: {exc}",
                    )

            self.disconnected.emit(self.key)


class LabConsole(QMainWindow):
    def __init__(self):
        super().__init__()

        self.setWindowTitle(
            "InstrumentScripts · Lab Console"
        )
        self.resize(1460, 930)

        pg.setConfigOptions(
            antialias=True,
            background="#162438",
            foreground="#dce8f6",
        )

        self.workers = {}
        self.online = set()
        self.running = set()
        self.arming = set()
        self.participants = set()

        self.gate = None
        self.closing = False
        self.last_readings = {}

        self.data = {
            key: {
                "x": deque(maxlen=400),
                "ys": [
                    deque(maxlen=400),
                    deque(maxlen=400),
                ],
            }
            for key in ("keithley", "daq")
        }

        self._build()

        self.setStyleSheet(STYLE)
        self._update_ui()

    def _build(self):
        container = QWidget()
        layout = QVBoxLayout(container)

        title = QLabel(
            "INSTRUMENTSCRIPTS  /  LAB CONSOLE"
        )

        title.setStyleSheet(
            "font-size:23px;"
            "font-weight:700;"
            "color:#8be6d2"
        )

        layout.addWidget(title)

        layout.addWidget(
            QLabel(
                "Select any combination of instruments, "
                "connect, configure, and use Read Once "
                "or Start Selected."
            )
        )

        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)

        self.setCentralWidget(container)

        self.setup_tab = self._setup_page()
        self.keithley_tab = self._settings_page()
        self.live_tab = self._live_page()
        self.scpi_tab = self._scpi_page()

        self.tabs.addTab(
            scrolling(self.setup_tab),
            "1 · Setup & logging",
        )

        self.tabs.addTab(
            self.keithley_tab,
            "2 · Keithley configuration",
        )

        self.tabs.addTab(
            self.live_tab,
            "3 · Live measurements",
        )

        self.tabs.addTab(
            self.scpi_tab,
            "4 · Advanced SCPI",
        )

        self.statusBar().showMessage(
            "Choose Keithley count (0–2) "
            "and/or Include USB-6001"
        )

    def _setup_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)

        device_row = QHBoxLayout()
        layout.addLayout(device_row)

        # Keithley connection configuration.
        kbox = QGroupBox(
            "Keithley 6485 · optional current acquisition"
        )

        kform = QFormLayout(kbox)

        self.k_count = choose([0, 1, 2])

        self.k_count.currentTextChanged.connect(
            self._update_ui
        )

        self.port1 = choose(
            ["COM3", "COM4", "COM5"],
            editable=True,
        )

        self.port2 = choose(
            ["COM4", "COM3", "COM5"],
            editable=True,
        )

        self.baud = choose([
            9600,
            19200,
            38400,
            57600,
            115200,
        ])

        self.timeout = QSpinBox()
        self.timeout.setRange(1000, 120000)
        self.timeout.setValue(10000)

        self.backend = QLineEdit("@py")
        self.parity = choose(["none", "odd", "even"])
        self.stop_bits = choose([1, 2])
        self.flow = choose(["none", "rtscts", "xonxoff"])
        self.read_term = choose(["LF", "CR", "CRLF"])
        self.write_term = choose(["LF", "CR", "CRLF"])

        kform.addRow(
            "Number of Keithleys (0 disables)",
            self.k_count,
        )

        kform.addRow("Meter 1 serial port", self.port1)
        kform.addRow("Meter 2 serial port", self.port2)
        kform.addRow("Baud rate", self.baud)
        kform.addRow("Timeout (ms)", self.timeout)
        kform.addRow("VISA backend", self.backend)

        kform.addRow("Parity (single meter)", self.parity)
        kform.addRow("Stop bits (single meter)", self.stop_bits)
        kform.addRow("Flow control (single meter)", self.flow)
        kform.addRow("Read termination (single meter)", self.read_term)
        kform.addRow("Write termination (single meter)", self.write_term)

        self.k_status = QLabel("Not connected")
        kform.addRow("Keithley status", self.k_status)

        k_actions = QHBoxLayout()

        self.k_connect = button(
            "Connect Keithley",
            lambda: self._connect("keithley"),
            True,
        )

        self.k_disconnect = button(
            "Disconnect",
            lambda: self._disconnect("keithley"),
        )

        k_actions.addWidget(self.k_connect)
        k_actions.addWidget(self.k_disconnect)
        kform.addRow(k_actions)

        device_row.addWidget(kbox, 1)

        # NI USB-6001 connection configuration.
        dbox = QGroupBox(
            "NI USB-6001 · optional thermocouple acquisition"
        )

        dform = QFormLayout(dbox)

        self.use_daq = QCheckBox("Include USB-6001")

        self.use_daq.toggled.connect(
            self._update_ui
        )

        self.d_device = choose(
            ["Dev1"],
            editable=True,
        )

        self.ai1 = choose(range(8))
        self.ai2 = choose(range(8))
        self.ai2.setCurrentText("1")

        self.show_tc1 = QCheckBox("Show TC1 plot")
        self.show_tc2 = QCheckBox("Show TC2 plot")

        self.show_tc1.setChecked(True)
        self.show_tc2.setChecked(True)

        self.show_tc1.toggled.connect(
            self._update_plots
        )

        self.show_tc2.toggled.connect(
            self._update_plots
        )

        self.samples = QSpinBox()
        self.samples.setRange(1, 10000)
        self.samples.setValue(10)

        self.vmin = QDoubleSpinBox()
        self.vmax = QDoubleSpinBox()

        for w in (self.vmin, self.vmax):
            w.setRange(-10.0, 10.0)
            w.setDecimals(3)

        self.vmin.setValue(-10.0)
        self.vmax.setValue(10.0)

        dform.addRow(self.use_daq)
        dform.addRow("DAQ device", self.d_device)
        dform.addRow("TC1 input", self.ai1)
        dform.addRow("TC2 input", self.ai2)

        dform.addRow(self.show_tc1)
        dform.addRow(self.show_tc2)

        dform.addRow(
            "Samples averaged / channel",
            self.samples,
        )

        dform.addRow("Input min voltage", self.vmin)
        dform.addRow("Input max voltage", self.vmax)

        self.cal = {}

        for number in (1, 2):
            parameters = (
                (
                    "ref",
                    "reference (V)",
                    1.25,
                    -10,
                    10,
                    5,
                ),
                (
                    "slope",
                    "sensitivity (V/°C)",
                    0.005,
                    0.000001,
                    1,
                    7,
                ),
                (
                    "offset",
                    "calibration offset (°C)",
                    0,
                    -500,
                    500,
                    3,
                ),
            )

            for key, description, default, low, high, places in parameters:
                w = QDoubleSpinBox()
                w.setRange(low, high)
                w.setDecimals(places)
                w.setValue(default)

                self.cal[(number, key)] = w

                dform.addRow(
                    f"TC{number} {description}",
                    w,
                )

        self.d_status = QLabel("Not connected")
        dform.addRow("DAQ status", self.d_status)

        d_actions = QHBoxLayout()

        self.d_connect = button(
            "Connect USB-6001",
            lambda: self._connect("daq"),
            True,
        )

        self.d_disconnect = button(
            "Disconnect",
            lambda: self._disconnect("daq"),
        )

        d_actions.addWidget(self.d_connect)
        d_actions.addWidget(self.d_disconnect)
        dform.addRow(d_actions)

        device_row.addWidget(dbox, 1)

        # Instrument discovery and connection.
        row = QHBoxLayout()

        row.addWidget(
            button(
                "Refresh devices",
                self._refresh_devices,
            )
        )

        self.connect_all = button(
            "Connect Selected",
            self._connect_selected,
            True,
        )

        row.addWidget(self.connect_all)
        row.addStretch()

        layout.addLayout(row)

        # Shared acquisition settings.
        options = QGroupBox(
            "Shared acquisition options"
        )

        f = QFormLayout(options)

        self.interval = QDoubleSpinBox()
        self.interval.setRange(0.05, 3600)
        self.interval.setDecimals(2)
        self.interval.setValue(0.5)
        self.interval.setSuffix(" s")

        self.max_count = QSpinBox()
        self.max_count.setRange(0, 10000000)
        self.max_count.setSpecialValueText("Unlimited")

        self.history = QSpinBox()
        self.history.setRange(20, 50000)
        self.history.setValue(400)

        self.history.valueChanged.connect(
            self._change_history
        )

        self.units = choose(["pA", "nA", "A"])

        self.units.currentTextChanged.connect(
            self._redraw
        )

        self.read_mode = choose(["fresh", "latest"])

        self.prepare = QCheckBox(
            "Prepare immediate trigger (Keithley only)"
        )
        self.prepare.setChecked(True)

        f.addRow("Requested interval", self.interval)
        f.addRow("Number of readings (0=unlimited)", self.max_count)
        f.addRow("Plot history", self.history)
        f.addRow("Keithley display unit", self.units)
        f.addRow("Keithley read mode", self.read_mode)
        f.addRow(self.prepare)

        layout.addWidget(options)

        # CSV output.
        logging = QGroupBox(
            "CSV recording · independent files per instrument group"
        )

        f = QFormLayout(logging)

        stamp = datetime.now().strftime(
            "%Y%m%d_%H%M%S"
        )

        self.log_k = QCheckBox(
            "Save Keithley readings"
        )

        self.log_d = QCheckBox(
            "Save thermocouple readings"
        )

        self.log_k.setChecked(True)
        self.log_d.setChecked(True)

        self.csv_k = QLineEdit(
            f"logs/current_{stamp}.csv"
        )

        self.csv_d = QLineEdit(
            f"logs/temperatures_{stamp}.csv"
        )

        for enabled, edit in (
            (self.log_k, self.csv_k),
            (self.log_d, self.csv_d),
        ):
            line = QHBoxLayout()

            line.addWidget(enabled)
            line.addWidget(edit, 1)

            line.addWidget(
                button(
                    "Browse...",
                    lambda _=False, w=edit: self._browse(w),
                )
            )

            f.addRow(line)

        f.addRow(
            QLabel(
                "Files are appended; existing CSV headers "
                "must match. Use a new name for each experiment."
            )
        )

        layout.addWidget(logging)

        # Shared acquisition controls.
        controls = QHBoxLayout()

        self.read_setup = button(
            "Read Selected Once",
            lambda: self._start(one=True),
        )

        self.start_setup = button(
            "▶ Start Selected",
            self._start,
            True,
        )

        self.stop_setup = button(
            "■ Stop All",
            self._stop,
        )
        self.stop_setup.setObjectName("danger")

        controls.addWidget(self.read_setup)
        controls.addWidget(self.start_setup)
        controls.addWidget(self.stop_setup)

        layout.addLayout(controls)

        layout.addWidget(
            QLabel(
                "For thermocouples only: set Keithleys to 0, "
                "check Include USB-6001, connect, then Start Selected."
            )
        )

        layout.addStretch()
        return page

    def _settings_page(self):
        page = QWidget()
        l = QVBoxLayout(page)

        l.addWidget(
            QLabel(
                "Read current Keithley settings, check only "
                "the rows to change, then Apply."
            )
        )

        actions = QHBoxLayout()

        actions.addWidget(
            button(
                "Read Current Settings",
                lambda: self._read_settings(False),
            )
        )

        actions.addWidget(
            button(
                "Read All Settings (slower)",
                lambda: self._read_settings(True),
            )
        )

        actions.addWidget(QLabel("Apply to:"))

        self.apply_target = choose([
            "Meter 1",
            "Meter 2",
            "Both",
        ])

        actions.addWidget(self.apply_target)

        actions.addWidget(
            button(
                "Apply Checked Settings",
                self._apply,
                True,
            )
        )

        actions.addStretch()
        l.addLayout(actions)

        self.settings_message = QLabel(
            "Connect a Keithley first. "
            "For DAQ-only operation, use Setup & logging."
        )

        l.addWidget(self.settings_message)

        self.settings_table = QTableWidget(
            len(SETTINGS),
            5,
        )

        self.settings_table.setHorizontalHeaderLabels([
            "Change?",
            "Setting",
            "Meter 1",
            "Meter 2",
            "Requested value",
        ])

        header = self.settings_table.horizontalHeader()

        header.setSectionResizeMode(
            1,
            QHeaderView.ResizeMode.Stretch,
        )

        header.setSectionResizeMode(
            4,
            QHeaderView.ResizeMode.Stretch,
        )

        self.settings_table.setMinimumHeight(480)

        self.setting_checks = []
        self.setting_fields = []

        for i, (
            name,
            _cmd,
            kind,
            possible,
        ) in enumerate(SETTINGS):
            checked = QCheckBox()

            self.setting_checks.append(checked)

            self.settings_table.setCellWidget(
                i,
                0,
                checked,
            )

            self.settings_table.setItem(
                i,
                1,
                QTableWidgetItem(name),
            )

            for col in (2, 3):
                self.settings_table.setItem(
                    i,
                    col,
                    QTableWidgetItem("—"),
                )

            if kind == "choice":
                field = choose(possible)
            else:
                field = QLineEdit()

            self.settings_table.setCellWidget(
                i,
                4,
                field,
            )

            self.setting_fields.append(field)

        l.addWidget(self.settings_table)

        return page

    def _live_page(self):
        page = QWidget()
        l = QVBoxLayout(page)

        # These controls work for DAQ-only, Keithley-only,
        # and combined acquisition.
        row = QHBoxLayout()

        self.read_live = button(
            "Read Selected Once",
            lambda: self._start(one=True),
        )

        self.start_live = button(
            "▶ Start Selected",
            self._start,
            True,
        )

        self.stop_live = button(
            "■ Stop All",
            self._stop,
        )
        self.stop_live.setObjectName("danger")

        row.addWidget(self.read_live)
        row.addWidget(self.start_live)
        row.addWidget(self.stop_live)
        row.addStretch()

        l.addLayout(row)

        self.current_values = QLabel(
            "No measurements yet"
        )

        self.current_values.setStyleSheet(
            "color:#87e4d3;"
            "font-size:15px;"
            "font-weight:600"
        )

        self.current_values.setWordWrap(True)
        l.addWidget(self.current_values)

        self.plot_grid = QGridLayout()

        self.plots = {}
        self.curves = {}

        colors = {
            "k1": "#63e2ce",
            "k2": "#f8bb7a",
            "tc1": "#85b5ff",
            "tc2": "#d6a1ff",
        }

        titles = {
            "k1": "Keithley 1",
            "k2": "Keithley 2",
            "tc1": "Thermocouple 1",
            "tc2": "Thermocouple 2",
        }

        for initial_index, name in enumerate(
            ("k1", "k2", "tc1", "tc2")
        ):
            plot = pg.PlotWidget()
            plot.setTitle(titles[name])
            plot.setMinimumHeight(250)

            plot.showGrid(
                x=True,
                y=True,
                alpha=0.25,
            )

            plot.setLabel(
                "bottom",
                "Elapsed time",
                units="s",
            )

            if name.startswith("k"):
                plot.setLabel(
                    "left",
                    "Current",
                    units="pA",
                )

                # Prevent confusing labels such as mpA.
                plot.getAxis("left").enableAutoSIPrefix(
                    False
                )

            else:
                plot.setLabel(
                    "left",
                    "Temperature",
                    units="°C",
                )

            self.plots[name] = plot

            self.curves[name] = plot.plot(
                pen=pg.mkPen(
                    colors[name],
                    width=2,
                )
            )

            self.plot_grid.addWidget(
                plot,
                initial_index // 2,
                initial_index % 2,
            )

        l.addLayout(self.plot_grid, 1)

        self._update_plots()
        return page

    def _scpi_page(self):
        page = QWidget()
        l = QVBoxLayout(page)

        l.addWidget(
            QLabel(
                "Advanced Keithley SCPI. "
                "Stop acquisition before changing settings."
            )
        )

        row = QHBoxLayout()

        self.scpi_target = choose([
            "Meter 1",
            "Meter 2",
            "Both",
        ])

        self.scpi_text = QLineEdit()
        self.scpi_text.setPlaceholderText(
            ":SENS:CURR:RANG?"
        )

        row.addWidget(self.scpi_target)
        row.addWidget(self.scpi_text, 1)

        row.addWidget(
            button(
                "Query",
                lambda: self._scpi(True),
            )
        )

        row.addWidget(
            button(
                "Write",
                lambda: self._scpi(False),
            )
        )

        l.addLayout(row)

        self.scpi_history = QTextEdit()
        self.scpi_history.setReadOnly(True)

        l.addWidget(self.scpi_history, 1)

        return page

    def _selected(self):
        result = []

        if int(self.k_count.currentText()) > 0:
            result.append("keithley")

        if self.use_daq.isChecked():
            result.append("daq")

        return result

    def _configuration(self, key):
        if key == "keithley":
            port1 = self.port1.currentText().strip()
            port2 = self.port2.currentText().strip()

            if not port1:
                raise ValueError(
                    "Choose the first Keithley port"
                )

            count = int(self.k_count.currentText())

            if count == 2:
                if (
                    not port2
                    or port1.upper() == port2.upper()
                ):
                    raise ValueError(
                        "Choose two different COM ports"
                    )

            kind = (
                "dual"
                if count == 2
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

            return kind, config

        # USB-6001 configuration.
        if (
            self.ai1.currentText()
            == self.ai2.currentText()
        ):
            raise ValueError(
                "Select different channels for TC1 and TC2"
            )

        if self.vmin.value() >= self.vmax.value():
            raise ValueError(
                "DAQ min voltage must be less than max voltage"
            )

        cfg = {
            "device": self.d_device.currentText().strip(),
            "ai1": int(self.ai1.currentText()),
            "ai2": int(self.ai2.currentText()),
            "samples": self.samples.value(),
            "vmin": self.vmin.value(),
            "vmax": self.vmax.value(),
        }

        if not cfg["device"]:
            raise ValueError(
                "Choose a DAQ device"
            )

        for n in (1, 2):
            for attr in (
                "ref",
                "slope",
                "offset",
            ):
                cfg[f"{attr}{n}"] = (
                    self.cal[(n, attr)].value()
                )

        return "daq", cfg

    def _refresh_devices(self):
        try:
            from serial.tools.list_ports import comports

            names = [
                p.device
                for p in comports()
            ]

            for field in (
                self.port1,
                self.port2,
            ):
                current = field.currentText()

                field.clear()
                field.addItems(
                    names
                    or ["COM3", "COM4", "COM5"]
                )
                field.setCurrentText(current)

        except Exception as exc:
            self.statusBar().showMessage(
                f"Serial discovery: {exc}"
            )

        try:
            from usb6001.driver import available_devices

            names = available_devices()

            if names:
                current = self.d_device.currentText()

                self.d_device.clear()
                self.d_device.addItems(names)

                if current in names:
                    self.d_device.setCurrentText(current)

        except Exception as exc:
            self.statusBar().showMessage(
                f"NI DAQ discovery unavailable: {exc}"
            )

    def _connect_selected(self):
        if not self._selected():
            QMessageBox.information(
                self,
                "Select instruments",
                "Select at least one instrument first.",
            )
            return

        for key in self._selected():
            if key not in self.workers:
                self._connect(key)

    def _connect(self, key):
        if key in self.workers:
            return

        if key not in self._selected():
            QMessageBox.information(
                self,
                "Enable instrument",
                "Enable this instrument in Setup first.",
            )
            return

        try:
            kind, cfg = self._configuration(key)

            w = InstrumentWorker(
                key,
                kind,
                cfg,
            )

            w.connected.connect(self._connected)
            w.disconnected.connect(self._disconnected)
            w.status.connect(self._status)

            w.armed.connect(self._armed)
            w.run_started.connect(self._run_started)
            w.run_stopped.connect(self._run_stopped)

            w.measured.connect(self._measured)
            w.configuration.connect(self._configuration_read)
            w.response.connect(self._response)
            w.error.connect(self._error)
            w.finished.connect(self._finished)

            self.workers[key] = w
            w.start()

            self._update_ui()

        except Exception as exc:
            QMessageBox.warning(
                self,
                "Connection error",
                str(exc),
            )

    def _disconnect(self, key):
        if key in self.workers:
            if self.participants:
                self._stop()

            self.workers[key].send("disconnect")

    def _browse(self, field):
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Choose CSV file",
            field.text(),
            "CSV (*.csv)",
        )

        if path:
            field.setText(path)

    def _start(self, _checked=False, one=False):
        selected = self._selected()

        if not selected:
            QMessageBox.information(
                self,
                "No instruments",
                "Choose at least one instrument in Setup.",
            )
            return

        missing = [
            key
            for key in selected
            if key not in self.online
        ]

        if missing:
            QMessageBox.warning(
                self,
                "Connect first",
                "Connect selected instruments: "
                + ", ".join(missing),
            )

            self.tabs.setCurrentIndex(0)
            return

        if self.participants or self.gate:
            return

        try:
            paths = {}

            for key in selected:
                if key == "keithley":
                    enabled = self.log_k
                    field = self.csv_k
                else:
                    enabled = self.log_d
                    field = self.csv_d

                path = (
                    field.text().strip()
                    if enabled.isChecked()
                    else None
                )

                if enabled.isChecked() and not path:
                    raise ValueError(
                        f"Select a CSV filename for {key} "
                        "or disable its logging"
                    )

                paths[key] = path

            absolute = [
                str(Path(p).resolve()).casefold()
                for p in paths.values()
                if p
            ]

            if len(absolute) != len(set(absolute)):
                raise ValueError(
                    "Keithley and DAQ must use different "
                    "CSV filenames"
                )

        except Exception as exc:
            QMessageBox.warning(
                self,
                "CSV configuration",
                str(exc),
            )
            return

        # Clear the previous graphs for the selected instruments.
        for key in selected:
            self._clear_data(key)

        self.gate = StartGate()
        self.arming = set(selected)
        self.participants = set(selected)

        for key in selected:
            self.workers[key].send(
                "arm",
                gate=self.gate,
                csv=paths[key],
                interval=self.interval.value(),
                count=1 if one else self.max_count.value(),
                read_mode=self.read_mode.currentText(),
                prepare=self.prepare.isChecked(),
            )

        self.tabs.setCurrentWidget(
            self.live_tab
        )

        self.statusBar().showMessage(
            "Preparing selected instruments "
            "for a shared software start..."
        )

        self._update_ui()

    def _stop(self):
        if self.gate is not None:
            self.gate.cancel()
            self.gate = None

        self.arming.clear()

        for key in tuple(self.participants):
            if key in self.workers:
                self.workers[key].send("stop")

        self.statusBar().showMessage(
            "Stopping; completing any in-progress "
            "readings and closing CSV files..."
        )

        self._update_ui()

    def _keithley_worker(self):
        if "keithley" not in self.online:
            QMessageBox.information(
                self,
                "Keithley not connected",
                "Connect the Keithley first in Setup & logging.",
            )

            self.tabs.setCurrentIndex(0)
            return None

        if self.participants:
            QMessageBox.warning(
                self,
                "Busy",
                "Stop acquisition before changing Keithley settings.",
            )
            return None

        return self.workers["keithley"]

    def _read_settings(self, all_settings):
        w = self._keithley_worker()

        if w is not None:
            w.send(
                "settings",
                names=None if all_settings else CORE_SETTINGS,
            )

            self.settings_message.setText(
                "Reading instrument settings..."
            )

    def _apply(self):
        w = self._keithley_worker()

        if w is None:
            return

        changes = []

        for i, (
            name,
            _cmd,
            _kind,
            _allowed,
        ) in enumerate(SETTINGS):
            if self.setting_checks[i].isChecked():
                field = self.setting_fields[i]

                if isinstance(field, QComboBox):
                    value = field.currentText()
                else:
                    value = field.text().strip()

                changes.append((name, value))

        if not changes:
            QMessageBox.information(
                self,
                "Nothing selected",
                "Check the Change? box beside "
                "each setting to apply.",
            )
            return

        w.send(
            "apply",
            changes=changes,
            target=self.apply_target.currentText(),
        )

        self.settings_message.setText(
            "Applying checked settings; "
            "readback will follow..."
        )

    def _scpi(self, query):
        w = self._keithley_worker()

        if w is None:
            return

        text = self.scpi_text.text().strip()

        if not text:
            return

        if query and not text.endswith("?"):
            text += "?"

        if not query:
            answer = QMessageBox.question(
                self,
                "Confirm SCPI write",
                f"Send command:\n{text}\n\nContinue?",
            )

            if answer != QMessageBox.StandardButton.Yes:
                return

        self.scpi_history.append(
            "> " + text
        )

        w.send(
            "scpi",
            text=text,
            query=query,
            target=self.scpi_target.currentText(),
        )

    @Slot(str, object)
    def _connected(self, key, identities):
        self.online.add(key)

        self._status(
            key,
            "Connected: "
            + " | ".join(map(str, identities)),
        )

        self._update_ui()

    @Slot(str)
    def _disconnected(self, key):
        self.online.discard(key)
        self.running.discard(key)
        self.arming.discard(key)
        self.participants.discard(key)

        if not self.participants:
            self.gate = None

        self._status(
            key,
            "Disconnected",
        )

        self._update_ui()

    @Slot(str, str)
    def _status(self, key, message):
        if key == "keithley":
            widget = self.k_status
        else:
            widget = self.d_status

        widget.setText(message)

        self.statusBar().showMessage(
            f"{key}: {message}"
        )

    @Slot(str)
    def _armed(self, key):
        if self.gate is None:
            return

        if key not in self.arming:
            return

        self.arming.discard(key)

        if not self.arming:
            self.gate.release()

            self.statusBar().showMessage(
                "All instruments armed; "
                "shared start released"
            )

    @Slot(str)
    def _run_started(self, key):
        self.running.add(key)
        self._update_ui()

    @Slot(str)
    def _run_stopped(self, key):
        self.running.discard(key)
        self.arming.discard(key)
        self.participants.discard(key)

        if not self.participants:
            self.gate = None

        self._update_ui()

    @Slot(str, object)
    def _measured(self, key, measurement):
        data = self.data[key]

        data["x"].append(
            measurement["elapsed"]
        )

        for i, val in enumerate(
            measurement["values"]
        ):
            data["ys"][i].append(val)

        self.last_readings[key] = measurement
        self._redraw()

    @Slot(object)
    def _configuration_read(self, snapshots):
        for i, (
            name,
            _cmd,
            kind,
            allowed,
        ) in enumerate(SETTINGS):
            for meter, col in (
                (0, 2),
                (1, 3),
            ):
                if meter < len(snapshots):
                    value = snapshots[meter].get(
                        name,
                        "Not read",
                    )
                else:
                    value = "—"

                self.settings_table.item(
                    i,
                    col,
                ).setText(str(value))

            if (
                not self.setting_checks[i].isChecked()
                and snapshots
            ):
                value = str(
                    snapshots[0].get(name, "")
                )

                field = self.setting_fields[i]

                if kind == "choice":
                    normalized = {
                        "0": "OFF",
                        "1": "ON",
                    }.get(
                        value.upper(),
                        value.upper(),
                    )

                    if normalized in allowed:
                        field.setCurrentText(normalized)

                elif value and not value.startswith("Unavailable"):
                    field.setText(value)

        self.settings_message.setText(
            "Settings read. Check rows to change, "
            "then Apply Checked Settings."
        )

    @Slot(str)
    def _response(self, message):
        self.scpi_history.append(message)
        self.statusBar().showMessage(message)

    @Slot(str, str)
    def _error(self, key, message):
        # Stop the other group if a coordinated run fails.
        if self.participants:
            self._stop()

        self.statusBar().showMessage(
            f"{key}: {message}"
        )

        QMessageBox.warning(
            self,
            f"{key} error",
            message,
        )

    @Slot()
    def _finished(self):
        finished = self.sender()

        for key, worker in list(self.workers.items()):
            if worker is finished:
                self.workers.pop(key, None)
                break

        self._update_ui()

        if self.closing and not self.workers:
            QTimer.singleShot(
                0,
                self.close,
            )

    def _clear_data(self, key):
        self.data[key]["x"].clear()

        for y in self.data[key]["ys"]:
            y.clear()

        self.last_readings.pop(
            key,
            None,
        )

        self._redraw()

    def _change_history(self, count):
        for data in self.data.values():
            data["x"] = deque(
                data["x"],
                maxlen=count,
            )

            data["ys"] = [
                deque(y, maxlen=count)
                for y in data["ys"]
            ]

        self._redraw()

    def _visible_plot_names(self):
        names = []

        k_count = int(
            self.k_count.currentText()
        )

        if (
            k_count >= 1
            or "keithley" in self.online
        ):
            names.append("k1")

        if (
            k_count == 2
            or (
                "keithley" in self.online
                and self.workers["keithley"].kind == "dual"
            )
        ):
            names.append("k2")

        if (
            self.use_daq.isChecked()
            or "daq" in self.online
        ):
            if self.show_tc1.isChecked():
                names.append("tc1")

            if self.show_tc2.isChecked():
                names.append("tc2")

        return names

    def _update_plots(self, *_):
        if not hasattr(self, "plot_grid"):
            return

        # Rebuild the plot grid from the selected channels.
        while self.plot_grid.count():
            self.plot_grid.takeAt(0)

        names = self._visible_plot_names()

        for idx, name in enumerate(names):
            self.plots[name].setVisible(True)

            if len(names) == 1:
                self.plot_grid.addWidget(
                    self.plots[name],
                    0,
                    0,
                    1,
                    2,
                )

            else:
                self.plot_grid.addWidget(
                    self.plots[name],
                    idx // 2,
                    idx % 2,
                )

        for name, plot in self.plots.items():
            if name not in names:
                plot.setVisible(False)

        if not names:
            self.current_values.setText(
                "Select at least one instrument "
                "in Setup & logging"
            )

    def _redraw(self, *_):
        if not hasattr(self, "plots"):
            return

        scale = {
            "pA": 1e12,
            "nA": 1e9,
            "A": 1.0,
        }[self.units.currentText()]

        display = []

        groups = (
            (
                "keithley",
                ("k1", "k2"),
                scale,
                self.units.currentText(),
            ),
            (
                "daq",
                ("tc1", "tc2"),
                1.0,
                "°C",
            ),
        )

        for group, labels, factor, units in groups:
            data = self.data[group]

            for i, name in enumerate(labels):
                plot = self.plots[name]

                plot.setLabel(
                    "left",
                    (
                        "Current"
                        if group == "keithley"
                        else "Temperature"
                    ),
                    units=units,
                )

                self.curves[name].setData(
                    list(data["x"]),
                    [
                        v * factor
                        for v in data["ys"][i]
                    ],
                )

            if group in self.last_readings:
                values = self.last_readings[group]["values"]

                for i, val in enumerate(values):
                    display.append(
                        f"{labels[i].upper()}: "
                        f"{val * factor:.6g} {units}"
                    )

                if len(values) > 1:
                    delta = (
                        values[0] - values[1]
                    ) * factor

                    display.append(
                        f"Δ{group}: "
                        f"{delta:+.6g} {units}"
                    )

        if display:
            self.current_values.setText(
                "     |     ".join(display)
            )

        else:
            self.current_values.setText(
                "No measurements yet"
            )

    def _update_ui(self, *_):
        if not hasattr(self, "start_setup"):
            return

        k_count = int(
            self.k_count.currentText()
        )

        busy = bool(self.participants)

        # Keithley connection fields.
        for w in (
            self.k_count,
            self.port1,
            self.baud,
            self.timeout,
            self.backend,
            self.parity,
            self.stop_bits,
            self.flow,
            self.read_term,
            self.write_term,
        ):
            w.setEnabled(
                "keithley" not in self.workers
                and not busy
            )

        self.port2.setEnabled(
            k_count == 2
            and "keithley" not in self.workers
            and not busy
        )

        for w in (
            self.parity,
            self.stop_bits,
            self.flow,
            self.read_term,
            self.write_term,
        ):
            w.setEnabled(
                k_count == 1
                and "keithley" not in self.workers
                and not busy
            )

        # DAQ connection and calibration fields.
        for w in (
            self.use_daq,
            self.d_device,
            self.ai1,
            self.ai2,
            self.samples,
            self.vmin,
            self.vmax,
            *self.cal.values(),
        ):
            w.setEnabled(
                "daq" not in self.workers
                and not busy
            )

        self.k_connect.setEnabled(
            k_count > 0
            and "keithley" not in self.workers
            and not busy
        )

        self.k_disconnect.setEnabled(
            "keithley" in self.workers
        )

        self.d_connect.setEnabled(
            self.use_daq.isChecked()
            and "daq" not in self.workers
            and not busy
        )

        self.d_disconnect.setEnabled(
            "daq" in self.workers
        )

        self.connect_all.setEnabled(
            bool(self._selected())
            and not busy
        )

        can_run = bool(self._selected()) and not busy

        for w in (
            self.read_setup,
            self.start_setup,
            self.read_live,
            self.start_live,
        ):
            w.setEnabled(can_run)

        for w in (
            self.stop_setup,
            self.stop_live,
        ):
            w.setEnabled(busy)

        # Only offer Meter 2/Both when two Keithleys are selected.
        if k_count == 2:
            targets = [
                "Meter 1",
                "Meter 2",
                "Both",
            ]
        else:
            targets = ["Meter 1"]

        for box in (
            self.apply_target,
            self.scpi_target,
        ):
            existing = [
                box.itemText(i)
                for i in range(box.count())
            ]

            if existing != targets:
                old = box.currentText()
                box.clear()
                box.addItems(targets)

                if old in targets:
                    box.setCurrentText(old)

        self._update_plots()

    def closeEvent(self, event):
        if not self.workers:
            event.accept()
            return

        event.ignore()

        if self.closing:
            return

        self.closing = True

        # Cancel any pending shared start.
        self._stop()

        self.statusBar().showMessage(
            "Closing CSV files and "
            "disconnecting instruments..."
        )

        # Hardware workers finish in-progress reads,
        # flush and close CSV files, then disconnect.
        for worker in self.workers.values():
            worker.send("disconnect")


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    window = LabConsole()
    window.show()

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

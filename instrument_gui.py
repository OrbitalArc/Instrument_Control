
"""InstrumentScripts desktop UI.

Launch:
    py instrument_gui.py

Uses:
    keithley6485.driver.Keithley6485
    keithley6485.dual.DualKeithley
    usb6001.driver.USB6001Thermocouples

All instrument I/O runs outside the GUI thread.
"""

from __future__ import annotations

import queue
import sys
import time

from collections import deque
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QSettings, QThread, Qt, Signal, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
    QHeaderView,
)

import pyqtgraph as pg

from instrument_gui_backend import (
    InstrumentSession,
    CsvRecorder,
    SETTINGS,
)


STYLE = """
QWidget {
    background:#111827;
    color:#e5edf9;
    font:10pt 'Segoe UI';
}

QMainWindow, QTabWidget::pane {
    background:#101725;
}

QGroupBox {
    border:1px solid #344255;
    border-radius:10px;
    margin-top:14px;
    padding:13px 10px 9px;
    font-weight:600;
}

QGroupBox::title {
    subcontrol-origin:margin;
    left:12px;
    padding:0 5px;
    color:#8be6d2;
}

QLineEdit, QSpinBox, QDoubleSpinBox,
QComboBox, QTextEdit, QTableWidget {
    border:1px solid #344255;
    border-radius:6px;
    background:#1c293a;
    padding:5px;
    selection-background-color:#126f66;
}

QTableWidget {
    gridline-color:#344255;
}

QHeaderView::section {
    background:#21334a;
    padding:7px;
    border:none;
}

QPushButton {
    background:#27394f;
    padding:9px 14px;
    border:1px solid #41536b;
    border-radius:7px;
    font-weight:600;
}

QPushButton:hover {
    background:#36506c;
}

QPushButton:disabled {
    color:#718096;
    background:#192434;
}

QPushButton#primary {
    background:#0d8d79;
    border-color:#13b89c;
    color:white;
}

QPushButton#primary:hover {
    background:#0ca78d;
}

QPushButton#danger {
    background:#763a45;
    border-color:#ae5868;
}

QTabBar::tab {
    padding:11px 16px;
    background:#202f43;
    border-radius:5px;
    margin-right:3px;
}

QTabBar::tab:selected {
    background:#0d7668;
}

QScrollBar:vertical {
    width:12px;
    background:#192333;
}

QScrollBar::handle:vertical {
    background:#43566e;
    border-radius:5px;
}
"""


def label(text, size=10, color=None):
    item = QLabel(text)
    item.setWordWrap(True)

    style = f"font-size:{size}pt;"

    if color:
        style += f"color:{color};"

    item.setStyleSheet(style)
    return item


def button(text, handler, primary=False):
    obj = QPushButton(text)

    if primary:
        obj.setObjectName("primary")

    obj.clicked.connect(handler)
    return obj


def combo(values, editable=False):
    widget = QComboBox()
    widget.addItems([str(v) for v in values])
    widget.setEditable(editable)
    return widget


def form_row(form, text, widget):
    form.addRow(text, widget)
    return widget


def scroll(widget):
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setWidget(widget)
    return area


class AcquisitionThread(QThread):
    """Owns all instrument I/O and acquisition state."""

    online = Signal(object)
    offline = Signal()
    state = Signal(str)
    snapshot = Signal(object)
    reading = Signal(object)
    stopped = Signal()
    response = Signal(str)
    failure = Signal(str)

    def __init__(self, kind, config):
        super().__init__()

        self.kind = kind
        self.config = config
        self.commands = queue.Queue()

        self.session = None
        self.recorder = None
        self.running = False

        self.interval = 1.0
        self.next_due = 0.0
        self.max_count = 0
        self.mode = "fresh"
        self.shutting_down = False

    def request(self, op, **kwargs):
        self.commands.put((op, kwargs))

    def _close_log(self):
        if self.recorder is not None:
            self.recorder.close()
            self.recorder = None

    def _stop(self):
        was_running = self.running
        self.running = False
        self._close_log()

        if was_running:
            self.stopped.emit()
            self.state.emit("Connected • idle")

    def _read_once(self, path=None):
        sample = self.session.read(mode=self.mode)

        if self.recorder:
            self.recorder.write(sample["row"])

        elif path:
            temp = CsvRecorder(
                path,
                self.session.csv_header,
            )

            try:
                temp.write(sample["row"])
            finally:
                temp.close()

        self.reading.emit(sample)

        if (
            self.running
            and self.max_count
            and sample["sample"] >= self.max_count
        ):
            self._stop()

    def _handle(self, op, data):
        if op == "disconnect":
            self._stop()
            self.shutting_down = True

        elif op == "stop":
            self._stop()

        elif op == "start":
            if self.running:
                return

            self.mode = data["mode"]
            self.session.begin()

            if data["prepare"]:
                self.session.prepare_trigger()

            if data.get("path"):
                self.recorder = CsvRecorder(
                    data["path"],
                    self.session.csv_header,
                )

            self.max_count = int(data["count"])
            self.interval = float(data["interval"])
            self.next_due = time.monotonic()
            self.running = True

            self.state.emit(
                "Recording" if self.recorder else "Acquiring"
            )

        elif op == "read":
            if self.running:
                return

            self.mode = data["mode"]
            self.session.begin()

            if data["prepare"]:
                self.session.prepare_trigger()

            self._read_once(data.get("path"))

        elif op == "snapshot":
            self.snapshot.emit(
                self.session.snapshot()
            )

        elif op == "apply":
            for lbl, value in data["changes"]:
                message = self.session.apply_setting(
                    lbl,
                    value,
                    data["target"],
                )
                self.response.emit(message)

            self.snapshot.emit(
                self.session.snapshot()
            )

        elif op == "scpi":
            outputs = self.session.scpi(
                data["target"],
                data["command"],
                data["query"],
            )

            for i, answer in enumerate(outputs, 1):
                self.response.emit(
                    f"Reply {i}: {answer}"
                )

            if not data["query"]:
                self.snapshot.emit(
                    self.session.snapshot()
                )

        elif op == "prepare":
            self.session.prepare_trigger()
            self.response.emit(
                "Immediate trigger configured"
            )

        else:
            raise ValueError(
                f"Unknown request: {op}"
            )

    def run(self):
        try:
            self.session = InstrumentSession(
                self.kind,
                self.config,
            )

            self.state.emit(
                "Connecting to hardware..."
            )

            identity = self.session.connect()
            self.online.emit(identity)

            self.state.emit(
                "Connected • reading configuration"
            )

            if self.kind != "daq":
                self.snapshot.emit(
                    self.session.snapshot()
                )

            self.state.emit("Connected • idle")

            while not self.shutting_down:
                timeout = 0.12

                if self.running:
                    timeout = max(
                        0.0,
                        min(
                            0.12,
                            self.next_due - time.monotonic(),
                        ),
                    )

                try:
                    op, data = self.commands.get(
                        timeout=timeout
                    )

                    try:
                        self._handle(op, data)

                    except Exception as exc:
                        self._stop()
                        self.failure.emit(
                            f"{type(exc).__name__}: {exc}"
                        )

                except queue.Empty:
                    pass

                if (
                    self.running
                    and time.monotonic() >= self.next_due
                ):
                    try:
                        self._read_once()
                        self.next_due += self.interval

                        # Avoid burst-reading to catch up
                        # after a slow instrument query.
                        if self.next_due < time.monotonic():
                            self.next_due = (
                                time.monotonic()
                                + self.interval
                            )

                    except Exception as exc:
                        self._stop()
                        self.failure.emit(
                            "Acquisition failed: "
                            f"{type(exc).__name__}: {exc}"
                        )

        except Exception as exc:
            self.failure.emit(
                "Connection failed: "
                f"{type(exc).__name__}: {exc}"
            )

        finally:
            try:
                self._stop()

                if self.session:
                    self.session.close()

            finally:
                self.offline.emit()


class MainWindow(QMainWindow):

    def __init__(self):
        super().__init__()

        pg.setConfigOptions(
            antialias=True,
            background="#132033",
            foreground="#c2d4e8",
        )

        self.setWindowTitle(
            "InstrumentScripts · Lab Console"
        )
        self.resize(1390, 890)

        self.preferences = QSettings(
            "InstrumentScripts",
            "LabConsole",
        )

        self.thread = None
        self.connected = False
        self.streaming = False
        self.mode = "single"

        self.pending_home = False
        self.closing = False

        self.x = deque(maxlen=300)
        self.y = [
            deque(maxlen=300),
            deque(maxlen=300),
        ]
        self.last = None

        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)

        self.home = self._make_home()
        self.workspace = self._make_workspace()

        self.stack.addWidget(self.home)
        self.stack.addWidget(self.workspace)
        self.stack.setCurrentIndex(0)

        self.statusBar().showMessage(
            "Ready • select an instrument"
        )

        self.setStyleSheet(STYLE)

    def _make_home(self):
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(
            65, 55, 65, 55
        )

        outer.addStretch()

        outer.addWidget(
            label(
                "INSTRUMENTSCRIPTS",
                27,
                "#8be6d2",
            )
        )

        outer.addWidget(
            label(
                "Lab acquisition console",
                17,
                "#e9f3ff",
            )
        )

        outer.addWidget(
            label(
                "Choose an instrument to configure, "
                "measure, plot, and record.",
                11,
                "#a0aec0",
            )
        )

        outer.addSpacing(30)
        choices = QHBoxLayout()

        options = [
            (
                "Keithley 6485",
                "One or two picoammeters · "
                "SCPI · pA / nA",
                "single",
            ),
            (
                "NI USB-6001",
                "Two amplified thermocouples · °C",
                "daq",
            ),
        ]

        for name, subtitle, mode in options:
            card = QGroupBox(name)
            v = QVBoxLayout(card)

            v.addWidget(label(subtitle, 11))
            v.addSpacing(15)

            v.addWidget(
                button(
                    "Open instrument setup",
                    lambda _=False, m=mode: self.choose(m),
                    True,
                )
            )

            choices.addWidget(card)

        outer.addLayout(choices)

        outer.addWidget(
            label(
                "Existing Python drivers and "
                "command-line tools remain available.",
                10,
                "#9aa9be",
            )
        )

        outer.addStretch(2)
        return page

    def _make_workspace(self):
        page = QWidget()
        whole = QVBoxLayout(page)
        whole.setContentsMargins(
            16, 12, 16, 12
        )

        header = QHBoxLayout()

        header.addWidget(
            button(
                "← Instruments",
                self.go_home,
            )
        )

        self.heading = label(
            "",
            19,
            "#8be6d2",
        )
        header.addWidget(self.heading, 1)

        self.connection_state = label(
            "Disconnected",
            10,
            "#e3a3a3",
        )
        header.addWidget(
            self.connection_state
        )

        whole.addLayout(header)

        self.tabs = QTabWidget()
        whole.addWidget(self.tabs)

        self.setup_page = self._make_setup()
        self.settings_page = self._make_keithley_settings()
        self.daq_page = self._make_daq_settings()
        self.plot_page = self._make_live()
        self.scpi_page = self._make_scpi()

        self.tabs.addTab(
            scroll(self.setup_page),
            "1 · Setup & logging",
        )

        self.tabs.addTab(
            scroll(self.settings_page),
            "2 · Keithley configuration",
        )

        self.tabs.addTab(
            scroll(self.daq_page),
            "2 · DAQ configuration",
        )

        self.tabs.addTab(
            self.plot_page,
            "3 · Live measurements",
        )

        self.tabs.addTab(
            self.scpi_page,
            "Advanced · SCPI",
        )

        return page

    def _make_setup(self):
        page = QWidget()
        l = QVBoxLayout(page)

        instruments = QGroupBox(
            "Instrument connection"
        )
        form = QFormLayout(instruments)
        self.connection_form = form

        self.meter_count = combo(["1", "2"])
        self.meter_count.currentTextChanged.connect(
            self._meter_count_changed
        )

        self.port1 = combo(
            ["COM3", "COM4"],
            editable=True,
        )

        self.port2 = combo(
            ["COM4", "COM5"],
            editable=True,
        )

        self.device = combo(
            ["Dev1"],
            editable=True,
        )

        self.baud = combo([
            "9600", "19200", "38400",
            "57600", "115200",
        ])

        self.timeout = QSpinBox()
        self.timeout.setRange(1000, 120000)
        self.timeout.setValue(10000)

        self.backend = QLineEdit("@py")
        self.parity = combo([
            "none", "even", "odd",
        ])
        self.stop_bits = combo(["1", "2"])
        self.flow = combo([
            "none", "rtscts", "xonxoff",
        ])
        self.read_term = combo([
            "LF", "CR", "CRLF",
        ])
        self.write_term = combo([
            "LF", "CR", "CRLF",
        ])

        form_row(
            form, "Keithley count", self.meter_count
        )
        form_row(
            form, "Meter 1 port", self.port1
        )
        form_row(
            form, "Meter 2 port", self.port2
        )
        form_row(
            form, "DAQ device", self.device
        )
        form_row(
            form, "Baud rate", self.baud
        )
        form_row(
            form, "Timeout (ms)", self.timeout
        )
        form_row(
            form, "VISA backend", self.backend
        )
        form_row(
            form, "Parity", self.parity
        )
        form_row(
            form, "Stop bits", self.stop_bits
        )
        form_row(
            form, "Flow control", self.flow
        )
        form_row(
            form, "Read termination", self.read_term
        )
        form_row(
            form, "Write termination", self.write_term
        )

        self.detect = button(
            "Refresh detected devices",
            self.refresh_devices,
        )
        form.addRow(self.detect)

        self.dual_note = label(
            "Dual mode uses your existing "
            "keithley6485.dual module. "
            "Its connection options are baud, "
            "timeout, and backend; other serial "
            "options apply to single mode.",
            9,
            "#a0aec0",
        )
        form.addRow(self.dual_note)

        conn_buttons = QHBoxLayout()

        self.connect_btn = button(
            "Connect & read settings",
            self.connect_device,
            True,
        )

        self.disconnect_btn = button(
            "Disconnect",
            self.disconnect_device,
        )

        conn_buttons.addWidget(self.connect_btn)
        conn_buttons.addWidget(self.disconnect_btn)
        form.addRow(conn_buttons)

        self.id_label = label(
            "Not connected",
            9,
            "#a8c0ce",
        )
        form.addRow(self.id_label)

        l.addWidget(instruments)

        capture = QGroupBox("Acquisition")
        f = QFormLayout(capture)
        self.acquisition_form = f

        self.interval = QDoubleSpinBox()
        self.interval.setRange(0.05, 3600)
        self.interval.setDecimals(2)
        self.interval.setValue(0.5)
        self.interval.setSuffix(" s")

        self.count = QSpinBox()
        self.count.setRange(0, 100000000)
        self.count.setValue(0)
        self.count.setSpecialValueText(
            "Unlimited"
        )

        self.history = QSpinBox()
        self.history.setRange(20, 50000)
        self.history.setValue(300)
        self.history.valueChanged.connect(
            self._resize_history
        )

        self.unit = combo(["pA", "nA", "A"])
        self.unit.currentTextChanged.connect(
            self._draw
        )

        self.read_mode = combo([
            "fresh",
            "latest",
        ])

        self.prepare = QCheckBox(
            "Configure immediate triggering "
            "before each run"
        )
        self.prepare.setChecked(True)

        form_row(
            f,
            "Sample interval",
            self.interval,
        )
        form_row(
            f,
            "Measurement count",
            self.count,
        )
        form_row(
            f,
            "Visible plot history",
            self.history,
        )
        form_row(
            f,
            "Current display unit",
            self.unit,
        )
        form_row(
            f,
            "Keithley read mode",
            self.read_mode,
        )

        f.addRow(self.prepare)
        l.addWidget(capture)

        output = QGroupBox(
            "Data recording"
        )
        out = QFormLayout(output)

        self.log_enabled = QCheckBox(
            "Save measurements to CSV"
        )
        self.log_enabled.setChecked(True)

        self.path = QLineEdit()

        browse = button(
            "Browse...",
            self.browse_csv,
        )

        path_row = QHBoxLayout()
        path_row.addWidget(self.path, 1)
        path_row.addWidget(browse)

        out.addRow(self.log_enabled)
        out.addRow("CSV path", path_row)

        out.addRow(
            label(
                "Files are appended, never overwritten. "
                "Existing CSV headers must match. "
                "Choose a new filename for every experiment.",
                9,
                "#b7c5d9",
            )
        )

        l.addWidget(output)

        controls = QHBoxLayout()

        self.read_btn = button(
            "Take one reading",
            self.read_single,
        )

        self.start_btn = button(
            "▶ Start live acquisition",
            self.start_acquisition,
            True,
        )

        self.stop_btn = button(
            "■ Stop",
            self.stop_acquisition,
        )
        self.stop_btn.setObjectName("danger")

        controls.addWidget(self.read_btn)
        controls.addWidget(self.start_btn)
        controls.addWidget(self.stop_btn)

        l.addLayout(controls)

        self.help_line = label(
            "Connect, review the instrument configuration, "
            "then start acquisition.",
            9,
            "#9daec2",
        )

        l.addWidget(self.help_line)
        l.addStretch()

        return page

    def _make_keithley_settings(self):
        page = QWidget()
        lay = QVBoxLayout(page)

        lay.addWidget(
            label(
                "Read back actual instrument values. "
                "Check only the settings you want to change, "
                "then apply them to Meter 1, Meter 2, or both.",
                10,
            )
        )

        actions = QHBoxLayout()

        self.refresh_settings = button(
            "Read current settings",
            lambda: self.send("snapshot"),
        )

        self.target = combo([
            "Both",
            "Meter 1",
            "Meter 2",
        ])

        self.apply_btn = button(
            "Apply checked settings",
            self.apply_settings,
            True,
        )

        actions.addWidget(
            self.refresh_settings
        )
        actions.addWidget(
            label("Apply to:")
        )
        actions.addWidget(self.target)
        actions.addWidget(self.apply_btn)
        actions.addStretch()

        lay.addLayout(actions)

        self.setting_table = QTableWidget(
            len(SETTINGS),
            5,
        )

        self.setting_table.setHorizontalHeaderLabels([
            "Apply",
            "Setting",
            "Meter 1",
            "Meter 2",
            "New value",
        ])

        header = self.setting_table.horizontalHeader()

        header.setSectionResizeMode(
            1,
            QHeaderView.ResizeMode.Stretch,
        )
        header.setSectionResizeMode(
            4,
            QHeaderView.ResizeMode.Stretch,
        )

        self.setting_table.setMinimumHeight(580)

        self.setting_checks = []
        self.setting_edits = []

        for row, (
            name,
            _,
            kind,
            options,
        ) in enumerate(SETTINGS):

            chk = QCheckBox()

            self.setting_table.setCellWidget(
                row,
                0,
                chk,
            )
            self.setting_checks.append(chk)

            self.setting_table.setItem(
                row,
                1,
                QTableWidgetItem(name),
            )

            for col in (2, 3):
                self.setting_table.setItem(
                    row,
                    col,
                    QTableWidgetItem("—"),
                )

            if kind == "choice":
                value = combo(options)
            else:
                value = QLineEdit()
                value.setPlaceholderText(
                    "Enter value"
                )

            self.setting_edits.append(value)

            self.setting_table.setCellWidget(
                row,
                4,
                value,
            )

        lay.addWidget(self.setting_table)

        quick = QGroupBox("Utilities")
        v = QHBoxLayout(quick)

        v.addWidget(
            button(
                "Prepare immediate trigger",
                lambda: self.send("prepare"),
            )
        )

        v.addWidget(
            button(
                "Refresh",
                lambda: self.send("snapshot"),
            )
        )

        lay.addWidget(quick)

        lay.addWidget(
            label(
                "Zero check ON disconnects the normal "
                "measurement path; turn it OFF to measure. "
                "Advanced settings beyond this table are "
                "available in the SCPI tab. Avoid changing "
                "settings during acquisition.",
                9,
                "#e4bd84",
            )
        )

        return page

    def _make_daq_settings(self):
        page = QWidget()
        lay = QVBoxLayout(page)

        lay.addWidget(
            label(
                "NI USB-6001 • two AD8495 amplified "
                "thermocouple inputs. Configure channels "
                "and calibration before connecting.",
                11,
            )
        )

        settings = QGroupBox(
            "DAQ input and calibration"
        )
        form = QFormLayout(settings)

        self.ai1 = combo(range(8))
        self.ai2 = combo(range(8))
        self.ai2.setCurrentText("1")

        self.samples = QSpinBox()
        self.samples.setRange(1, 10000)
        self.samples.setValue(10)

        self.vmin = QDoubleSpinBox()
        self.vmin.setRange(-10, 9.9)
        self.vmin.setValue(-10)
        self.vmin.setDecimals(3)

        self.vmax = QDoubleSpinBox()
        self.vmax.setRange(-9.9, 10)
        self.vmax.setValue(10)
        self.vmax.setDecimals(3)

        form_row(
            form, "Thermocouple 1 / AI", self.ai1
        )
        form_row(
            form, "Thermocouple 2 / AI", self.ai2
        )
        form_row(
            form,
            "Samples averaged / channel",
            self.samples,
        )
        form_row(
            form, "DAQ minimum voltage", self.vmin
        )
        form_row(
            form, "DAQ maximum voltage", self.vmax
        )

        self.cal = {}

        for number in (1, 2):
            parameters = [
                (
                    "ref",
                    "Reference voltage (V)",
                    1.25,
                    -10,
                    10,
                    5,
                ),
                (
                    "slope",
                    "Sensitivity (V/°C)",
                    0.005,
                    0.000001,
                    1,
                    7,
                ),
                (
                    "offset",
                    "Temperature correction (°C)",
                    0,
                    -500,
                    500,
                    3,
                ),
            ]

            for (
                field,
                title,
                default,
                low,
                high,
                digits,
            ) in parameters:

                w = QDoubleSpinBox()
                w.setRange(low, high)
                w.setDecimals(digits)
                w.setValue(default)

                self.cal[(number, field)] = w

                form_row(
                    form,
                    f"TC{number} • {title}",
                    w,
                )

        lay.addWidget(settings)

        lay.addWidget(
            label(
                "Temperature = (Vout − Vref) / sensitivity "
                "+ correction. The 1.25 V reference is "
                "appropriate only if your breakout actually "
                "generates it. USB-6001 inputs are RSE and "
                "not isolated; do not connect them to "
                "energized surfaces.",
                10,
                "#e4bd84",
            )
        )

        lay.addWidget(
            label(
                "These are software and NI-DAQmx task "
                "settings, not a stored configuration "
                "inside the USB-6001. Disconnect/reconnect "
                "to apply changes.",
                9,
                "#a6bacf",
            )
        )

        lay.addStretch()
        return page

    def _make_live(self):
        page = QWidget()
        layout = QVBoxLayout(page)

        bar = QHBoxLayout()

        self.readouts = [
            label(
                "Channel 1: —",
                17,
                "#8be6d2",
            ),
            label(
                "Channel 2: —",
                17,
                "#89b8ff",
            ),
        ]

        bar.addWidget(
            self.readouts[0],
            1,
        )
        bar.addWidget(
            self.readouts[1],
            1,
        )

        self.delta = label(
            "Difference: —",
            11,
        )
        bar.addWidget(self.delta)

        layout.addLayout(bar)

        charts = QHBoxLayout()

        self.charts = []
        self.curves = []

        colors = (
            "#4edac0",
            "#83a9ff",
        )

        for color in colors:
            p = pg.PlotWidget()

            p.showGrid(
                x=True,
                y=True,
                alpha=0.3,
            )

            p.setLabel(
                "bottom",
                "Elapsed time",
                units="s",
            )

            p.setLabel(
                "left",
                "Current",
                units="pA",
            )

            curve = p.plot(
                pen=pg.mkPen(
                    color,
                    width=2,
                )
            )

            self.charts.append(p)
            self.curves.append(curve)

            charts.addWidget(p, 1)

        layout.addLayout(
            charts,
            1,
        )

        foot = QHBoxLayout()

        self.sample_counter = label(
            "Samples: 0",
            10,
        )

        self.last_timestamp = label(
            "Last reading: —",
            9,
            "#aebcd0",
        )

        foot.addWidget(
            self.sample_counter
        )
        foot.addStretch()
        foot.addWidget(
            self.last_timestamp
        )

        layout.addLayout(foot)
        return page

    def _make_scpi(self):
        page = QWidget()
        layout = QVBoxLayout(page)

        layout.addWidget(
            label(
                "Advanced SCPI terminal • full Keithley "
                "command access. Commands are sent only "
                "to the selected meter(s).",
                11,
            )
        )

        row = QHBoxLayout()

        self.scpi_target = combo([
            "Meter 1",
            "Meter 2",
            "Both",
        ])

        self.scpi_text = QLineEdit()
        self.scpi_text.setPlaceholderText(
            "Example: :SENS:CURR:NPLC?"
        )

        row.addWidget(self.scpi_target)
        row.addWidget(
            self.scpi_text,
            1,
        )

        row.addWidget(
            button(
                "Query ?",
                lambda: self.run_scpi(True),
                True,
            )
        )

        row.addWidget(
            button(
                "Write",
                lambda: self.run_scpi(False),
            )
        )

        layout.addLayout(row)

        commands = QHBoxLayout()

        shortcuts = [
            (
                "Identify",
                "*IDN?",
                True,
            ),
            (
                "Errors",
                ":SYST:ERR?",
                True,
            ),
            (
                "Clear status",
                "*CLS",
                False,
            ),
            (
                "Zero check OFF",
                ":SYST:ZCH OFF",
                False,
            ),
        ]

        for title, command, query in shortcuts:
            commands.addWidget(
                button(
                    title,
                    lambda _=False, c=command, q=query:
                        self.run_scpi(q, c),
                )
            )

        layout.addLayout(commands)

        self.scpi_log = QTextEdit()
        self.scpi_log.setReadOnly(True)

        layout.addWidget(
            self.scpi_log,
            1,
        )

        layout.addWidget(
            label(
                "Expert tool: raw SCPI can reset triggers, "
                "turn on zero check, or alter an experiment. "
                "Disabled while acquiring. See the Keithley "
                "6485 programming manual for the full "
                "command set.",
                9,
                "#e4bd84",
            )
        )

        return page

    def choose(self, kind):
        self.mode = kind

        if kind != "daq":
            self.heading.setText(
                "Keithley 6485 · Picoammeter"
            )
        else:
            self.heading.setText(
                "NI USB-6001 · Thermocouples"
            )

        self.meter_count.setCurrentText("1")

        self.tabs.setTabVisible(
            1,
            kind != "daq",
        )
        self.tabs.setTabVisible(
            2,
            kind == "daq",
        )
        self.tabs.setTabVisible(
            4,
            kind != "daq",
        )

        self._mode_fields()

        self.path.setText(
            self._default_path()
        )

        self.stack.setCurrentWidget(
            self.workspace
        )
        self.tabs.setCurrentIndex(0)

        self._update_controls()
        self.refresh_devices()

    def _default_path(self):
        stamp = datetime.now().strftime(
            "%Y%m%d_%H%M%S"
        )

        if self.mode == "daq":
            name = "temperature"
        elif self.meter_count.currentText() == "2":
            name = "dual_current"
        else:
            name = "current"

        return str(
            Path("logs")
            / f"{name}_{stamp}.csv"
        )

    def _meter_count_changed(self):
        if self.mode != "daq":
            self.mode = (
                "dual"
                if self.meter_count.currentText() == "2"
                else "single"
            )

            self.path.setText(
                self._default_path()
            )

            self._mode_fields()
            self._update_controls()

    def _mode_fields(self):
        keithley = self.mode != "daq"
        dual = self.mode == "dual"

        for w in (
            self.meter_count,
            self.port1,
            self.baud,
            self.timeout,
            self.backend,
        ):
            w.setVisible(keithley)

        self.port2.setVisible(dual)
        self.device.setVisible(not keithley)

        for w in (
            self.parity,
            self.stop_bits,
            self.flow,
            self.read_term,
            self.write_term,
        ):
            w.setVisible(
                keithley and not dual
            )

        self.dual_note.setVisible(dual)

        # Hide form labels along with their fields.
        visibility = [
            (self.meter_count, keithley),
            (self.port1, keithley),
            (self.port2, dual),
            (self.device, not keithley),
            (self.baud, keithley),
            (self.timeout, keithley),
            (self.backend, keithley),
            (self.parity, keithley and not dual),
            (self.stop_bits, keithley and not dual),
            (self.flow, keithley and not dual),
            (self.read_term, keithley and not dual),
            (self.write_term, keithley and not dual),
            (self.unit, keithley),
            (self.read_mode, keithley),
        ]

        for widget, visible in visibility:
            if widget in (
                self.unit,
                self.read_mode,
            ):
                form = self.acquisition_form
            else:
                form = self.connection_form

            field_label = form.labelForField(
                widget
            )

            if field_label is not None:
                field_label.setVisible(visible)

        for w in (
            self.unit,
            self.read_mode,
            self.prepare,
        ):
            w.setVisible(keithley)

        self.charts[1].setVisible(
            self.mode != "single"
        )

        self.readouts[1].setVisible(
            self.mode != "single"
        )

        self.target.setCurrentText(
            "Both" if dual else "Meter 1"
        )
        self.target.setEnabled(dual)

        self.scpi_target.setCurrentText(
            "Both" if dual else "Meter 1"
        )
        self.scpi_target.setEnabled(dual)

        self._refresh_chart_titles()

    def _refresh_chart_titles(self):
        if self.mode == "daq":
            names = ("TC1", "TC2")
        else:
            names = (
                "Keithley 1",
                "Keithley 2",
            )

        for i, chart in enumerate(self.charts):
            chart.setTitle(names[i])

    def refresh_devices(self):
        if self.mode == "daq":
            try:
                from usb6001.driver import available_devices

                names = available_devices()

                if names:
                    old = self.device.currentText()
                    self.device.clear()
                    self.device.addItems(names)

                    if old in names:
                        self.device.setCurrentText(old)

                self.statusBar().showMessage(
                    "Detected DAQ: "
                    + (
                        ", ".join(names)
                        if names
                        else "none"
                    )
                )

            except Exception as exc:
                self.statusBar().showMessage(
                    f"DAQ discovery failed: {exc}"
                )

        else:
            try:
                from serial.tools import list_ports

                ports = [
                    p.device
                    for p in list_ports.comports()
                ]

                for widget in (
                    self.port1,
                    self.port2,
                ):
                    current = widget.currentText()

                    widget.clear()
                    widget.addItems(
                        ports
                        or ["COM3", "COM4", "COM5"]
                    )
                    widget.setCurrentText(current)

                self.statusBar().showMessage(
                    "Serial ports: "
                    + (
                        ", ".join(ports)
                        or "none detected"
                    )
                )

            except Exception as exc:
                self.statusBar().showMessage(
                    f"Serial scan failed: {exc}"
                )

    def _config(self):
        if self.mode == "daq":
            if (
                self.ai1.currentText()
                == self.ai2.currentText()
            ):
                raise ValueError(
                    "Select two different AI channels"
                )

            if (
                self.vmin.value()
                >= self.vmax.value()
            ):
                raise ValueError(
                    "DAQ minimum voltage must be "
                    "less than maximum"
                )

            c = {
                "device": self.device.currentText().strip(),
                "ai1": int(self.ai1.currentText()),
                "ai2": int(self.ai2.currentText()),
                "samples": self.samples.value(),
                "vmin": self.vmin.value(),
                "vmax": self.vmax.value(),
            }

            for n in (1, 2):
                for key in (
                    "ref",
                    "slope",
                    "offset",
                ):
                    c[f"{key}{n}"] = (
                        self.cal[(n, key)].value()
                    )

            return c

        port1 = (
            self.port1.currentText()
            .strip()
            .upper()
        )

        port2 = (
            self.port2.currentText()
            .strip()
            .upper()
        )

        if (
            self.mode == "dual"
            and port1 == port2
        ):
            raise ValueError(
                "The two Keithleys must use "
                "different COM ports"
            )

        return {
            "port1": port1,
            "port2": port2,
            "baud": int(self.baud.currentText()),
            "timeout": self.timeout.value(),
            "backend": (
                self.backend.text().strip()
                or "@py"
            ),
            "parity": self.parity.currentText(),
            "stop_bits": int(
                self.stop_bits.currentText()
            ),
            "flow": self.flow.currentText(),
            "read_term": self.read_term.currentText(),
            "write_term": self.write_term.currentText(),
        }

    def connect_device(self):
        if self.thread:
            return

        try:
            cfg = self._config()

            self.thread = AcquisitionThread(
                self.mode,
                cfg,
            )

            self.thread.online.connect(
                self._online
            )
            self.thread.offline.connect(
                self._offline
            )
            self.thread.state.connect(
                self._status
            )
            self.thread.snapshot.connect(
                self._snapshot
            )
            self.thread.reading.connect(
                self._reading
            )
            self.thread.stopped.connect(
                self._stopped
            )
            self.thread.failure.connect(
                self._failure
            )
            self.thread.response.connect(
                self._response
            )
            self.thread.finished.connect(
                self._finished
            )

            self.thread.start()

            self.connection_state.setText(
                "Connecting…"
            )

            self._update_controls()

        except Exception as exc:
            self.thread = None

            QMessageBox.warning(
                self,
                "Connection",
                str(exc),
            )

    def _online(self, identity):
        self.connected = True

        self.id_label.setText(
            "\n".join(identity)
        )

        self.connection_state.setText(
            "● Connected"
        )
        self.connection_state.setStyleSheet(
            "color:#8be6d2;"
        )

        self._update_controls()

    def _offline(self):
        self.connected = False
        self.streaming = False

        self.connection_state.setText(
            "Disconnected"
        )
        self.connection_state.setStyleSheet(
            "color:#e3a3a3;"
        )

        self._update_controls()

    def _finished(self):
        self.thread = None
        self._update_controls()

        if self.pending_home:
            self.pending_home = False
            self.stack.setCurrentWidget(
                self.home
            )

        if self.closing:
            QTimer.singleShot(
                0,
                self.close,
            )

    def _status(self, text):
        self.statusBar().showMessage(text)

        if text in (
            "Recording",
            "Acquiring",
        ):
            self.streaming = True

        self._update_controls()

    def _stopped(self):
        self.streaming = False
        self._update_controls()

    def _failure(self, text):
        self.streaming = False
        self._update_controls()

        self.statusBar().showMessage(text)

        QMessageBox.warning(
            self,
            "Instrument error",
            text,
        )

    def disconnect_device(self):
        if self.thread:
            self.thread.request("disconnect")
            self.connection_state.setText(
                "Disconnecting…"
            )

    def go_home(self):
        if self.thread:
            self.pending_home = True
            self.disconnect_device()
        else:
            self.stack.setCurrentWidget(
                self.home
            )

    def send(self, op, **data):
        if (
            self.thread
            and self.connected
            and not self.streaming
        ):
            self.thread.request(
                op,
                **data,
            )

    def _log_path(self):
        if not self.log_enabled.isChecked():
            return None

        path = self.path.text().strip()

        if not path:
            raise ValueError(
                "Select a CSV file, or uncheck logging"
            )

        return path

    def read_single(self):
        try:
            self._clear_graph()

            self.send(
                "read",
                mode=self.read_mode.currentText(),
                prepare=self.prepare.isChecked(),
                path=self._log_path(),
            )

            self.tabs.setCurrentWidget(
                self.plot_page
            )

        except Exception as exc:
            QMessageBox.warning(
                self,
                "Recording",
                str(exc),
            )

    def start_acquisition(self):
        try:
            path = self._log_path()
            self._clear_graph()

            if (
                self.thread
                and self.connected
                and not self.streaming
            ):
                self.thread.request(
                    "start",
                    mode=self.read_mode.currentText(),
                    prepare=self.prepare.isChecked(),
                    interval=self.interval.value(),
                    count=self.count.value(),
                    path=path,
                )

                self.streaming = True
                self._update_controls()

                self.tabs.setCurrentWidget(
                    self.plot_page
                )

        except Exception as exc:
            QMessageBox.warning(
                self,
                "Recording",
                str(exc),
            )

    def stop_acquisition(self):
        if self.thread:
            self.thread.request("stop")

            self.statusBar().showMessage(
                "Stopping after current "
                "hardware read..."
            )

    def _snapshot(self, snapshots):
        for row, (
            name,
            _,
            kind,
            choices,
        ) in enumerate(SETTINGS):

            chk = self.setting_checks[row]

            for col in (2, 3):
                if col - 2 < len(snapshots):
                    value = snapshots[
                        col - 2
                    ].get(name, "—")
                else:
                    value = "—"

                self.setting_table.item(
                    row,
                    col,
                ).setText(str(value))

            if (
                not chk.isChecked()
                and snapshots
            ):
                current = snapshots[0].get(
                    name,
                    "",
                )

                widget = self.setting_edits[row]

                if kind == "choice":
                    val = str(
                        current
                    ).strip().upper()

                    if val == "1":
                        val = "ON"
                    elif val == "0":
                        val = "OFF"

                    if val in choices:
                        widget.setCurrentText(val)

                elif not str(current).startswith(
                    "Unavailable"
                ):
                    widget.setText(str(current))

        self.statusBar().showMessage(
            "Instrument configuration retrieved"
        )

    def apply_settings(self):
        changes = []

        for row, (
            name,
            _,
            _,
            _,
        ) in enumerate(SETTINGS):

            if self.setting_checks[row].isChecked():
                widget = self.setting_edits[row]

                if isinstance(widget, QComboBox):
                    value = widget.currentText()
                else:
                    value = widget.text()

                changes.append(
                    (name, value)
                )

        if not changes:
            QMessageBox.information(
                self,
                "Configuration",
                "Check one or more settings to apply.",
            )
            return

        sensitive = (
            "Zero check",
            "Zero correct",
            "Current range (A)",
        )

        if any(
            name in sensitive
            for name, _ in changes
        ):
            result = QMessageBox.question(
                self,
                "Confirm measurement configuration",
                "These settings may affect the "
                "measurement baseline or enable "
                "zero check. Apply?",
            )

            if (
                result
                != QMessageBox.StandardButton.Yes
            ):
                return

        self.send(
            "apply",
            changes=changes,
            target=self.target.currentText(),
        )

        for chk in self.setting_checks:
            chk.setChecked(False)

    def run_scpi(self, query, text=None):
        command = (
            text
            if text is not None
            else self.scpi_text.text()
        ).strip()

        if not command:
            return

        if (
            not query
            and command.upper().startswith(
                (
                    "*RST",
                    ":SYST:ZCOR:ACQ",
                )
            )
        ):
            answer = QMessageBox.question(
                self,
                "Confirm SCPI",
                f"Send command '{command}'?",
            )

            if (
                answer
                != QMessageBox.StandardButton.Yes
            ):
                return

        if (
            query
            and not command.endswith("?")
        ):
            command += "?"

        self.scpi_log.append(
            f"> {command}"
        )

        self.send(
            "scpi",
            target=self.scpi_target.currentText(),
            command=command,
            query=query,
        )

    def _response(self, text):
        self.scpi_log.append(text)

        self.statusBar().showMessage(
            text[:200]
        )

    def browse_csv(self):
        file, _ = QFileDialog.getSaveFileName(
            self,
            "Choose CSV log",
            self.path.text(),
            "CSV files (*.csv)",
        )

        if file:
            self.path.setText(file)

    def _clear_graph(self):
        self.x.clear()

        for y in self.y:
            y.clear()

        for curve in self.curves:
            curve.setData([], [])

        self.last = None

        self.sample_counter.setText(
            "Samples: 0"
        )

        self.last_timestamp.setText(
            "Last reading: —"
        )

    def _resize_history(self, value):
        self.x = deque(
            self.x,
            maxlen=value,
        )

        self.y = [
            deque(a, maxlen=value)
            for a in self.y
        ]

        self._draw()

    def _reading(self, sample):
        self.last = sample

        x = sample["elapsed"]
        self.x.append(x)

        for i, value in enumerate(
            sample["values"]
        ):
            self.y[i].append(value)

        self.sample_counter.setText(
            f"Samples: {sample['sample']}"
        )

        self.last_timestamp.setText(
            "Last reading: "
            + sample["times"][0]
        )

        self._draw()

    def _draw(self, *_):
        if self.last is None:
            return

        if self.mode == "daq":
            unit = "°C"
            factor = 1.0
        else:
            unit = self.unit.currentText()

            factor = {
                "pA": 1e12,
                "nA": 1e9,
                "A": 1,
            }[unit]

        for i, chart in enumerate(
            self.charts
        ):
            chart.setLabel(
                "left",
                (
                    "Temperature"
                    if self.mode == "daq"
                    else "Current"
                ),
                units=unit,
            )

            self.curves[i].setData(
                list(self.x),
                [
                    v * factor
                    for v in self.y[i]
                ],
            )

        values = self.last["values"]

        for i, value in enumerate(values):
            shown = value * factor

            prefix = (
                "TC"
                if self.mode == "daq"
                else "K"
            )

            self.readouts[i].setText(
                f"{prefix}{i+1}: "
                f"{shown:,.5g} {unit}"
            )

        if len(values) > 1:
            delta = (
                values[0] - values[1]
            ) * factor

            self.delta.setText(
                f"Δ (1 − 2): {delta:+,.5g} {unit}"
            )
        else:
            self.delta.setText("")

    def _update_controls(self):
        online = (
            self.connected
            and self.thread is not None
        )

        idle = online and not self.streaming

        self.connect_btn.setEnabled(
            self.thread is None
        )
        self.disconnect_btn.setEnabled(
            self.thread is not None
        )

        self.start_btn.setEnabled(idle)
        self.read_btn.setEnabled(idle)
        self.stop_btn.setEnabled(
            self.streaming
        )

        self.refresh_settings.setEnabled(idle)
        self.apply_btn.setEnabled(idle)
        self.scpi_text.setEnabled(idle)

        self.scpi_target.setEnabled(
            idle and self.mode == "dual"
        )

        connection_controls = (
            "meter_count",
            "port1",
            "port2",
            "device",
            "baud",
            "timeout",
            "backend",
            "parity",
            "flow",
            "stop_bits",
            "read_term",
            "write_term",
        )

        for name in connection_controls:
            getattr(
                self,
                name,
            ).setEnabled(
                self.thread is None
            )

        self.detect.setEnabled(
            self.thread is None
        )

        daq_controls = [
            self.ai1,
            self.ai2,
            self.samples,
            self.vmin,
            self.vmax,
            *self.cal.values(),
        ]

        for w in daq_controls:
            w.setEnabled(
                self.thread is None
            )

    def closeEvent(self, event):
        if (
            self.thread
            and self.thread.isRunning()
        ):
            self.closing = True
            self.disconnect_device()
            event.ignore()
        else:
            event.accept()


def main():
    app = QApplication(sys.argv)

    app.setApplicationName(
        "InstrumentScripts Lab Console"
    )
    app.setStyle("Fusion")

    window = MainWindow()
    window.show()

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

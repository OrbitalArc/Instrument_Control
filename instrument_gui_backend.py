
"""InstrumentScripts GUI: independent Keithley 6485 and NI USB-6001 acquisition.

Run from the project directory:
    py instrument_gui.py

Dependencies: PySide6, pyqtgraph, nidaqmx, and existing keithley6485 package.
No dependency on instrument_gui_backend.py.
"""

from __future__ import annotations

import csv
import sys
import threading
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

import pyqtgraph as pg
from PySide6.QtCore import QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout,
    QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMainWindow,
    QMessageBox, QPlainTextEdit, QPushButton, QSpinBox, QTabWidget,
    QVBoxLayout, QWidget,
)


def make_button(label, callback):
    button = QPushButton(label)
    button.clicked.connect(callback)
    return button


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def csv_writer(path, header):
    """Open append-only CSV, refusing a mismatched existing header."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    if path.exists() and path.stat().st_size:
        with path.open("r", newline="", encoding="utf-8") as file:
            old = next(csv.reader(file), [])
        if old != header:
            raise ValueError(
                f"CSV header mismatch in {path}. Choose a new filename."
            )

    file = path.open("a", newline="", encoding="utf-8")
    writer = csv.writer(file)

    if file.tell() == 0:
        writer.writerow(header)
        file.flush()

    return file, writer


class StartGate:
    """Software-coordinated start. Not hardware synchronization."""

    def __init__(self, total):
        self.total = total
        self.ready = 0
        self.begin = None
        self.cancelled = False
        self.cv = threading.Condition()

    def arrive(self, stop_event):
        with self.cv:
            self.ready += 1

            if self.ready == self.total:
                self.begin = time.monotonic() + 0.25
                self.cv.notify_all()

            while self.begin is None and not self.cancelled:
                if stop_event.is_set():
                    return None
                self.cv.wait(timeout=0.1)

            return (
                None
                if self.cancelled or stop_event.is_set()
                else self.begin
            )

    def cancel(self):
        with self.cv:
            self.cancelled = True
            self.cv.notify_all()


class AcquisitionWorker(QThread):
    reading = Signal(str, dict)
    status = Signal(str, str)
    failed = Signal(str, str)

    def __init__(self, key, cfg, gate):
        super().__init__()
        self.key = key
        self.cfg = cfg
        self.gate = gate
        self.stop_event = threading.Event()

    def request_stop(self):
        self.stop_event.set()
        self.gate.cancel()

    def _read_daq(self, task):
        n = self.cfg["samples"]

        # A fresh finite acquisition prevents reading stale buffered data.
        task.start()
        try:
            values = task.read(
                number_of_samples_per_channel=n,
                timeout=5.0,
            )
        finally:
            task.stop()

        if n == 1:
            voltages = [float(v) for v in values]
        else:
            voltages = [
                sum(channel) / len(channel)
                for channel in values
            ]

        if len(voltages) != 2:
            raise RuntimeError(
                "DAQ did not return two analog-input channels"
            )

        temps = [
            (
                (voltages[i] - self.cfg[f"reference{i + 1}"])
                / self.cfg["sensitivity"]
                + self.cfg[f"offset{i + 1}"]
            )
            for i in range(2)
        ]

        return {"volts": voltages, "temps": temps}

    def run(self):
        file = None

        try:
            from contextlib import ExitStack

            with ExitStack() as stack:
                if self.cfg["csv"]:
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

                    file, writer = csv_writer(
                        self.cfg["csv"],
                        header,
                    )
                    stack.callback(file.close)

                self.status.emit(
                    self.key,
                    "Initializing hardware...",
                )

                if self.key == "daq":
                    import nidaqmx
                    from nidaqmx.constants import (
                        AcquisitionType,
                        TerminalConfiguration,
                    )

                    task = stack.enter_context(nidaqmx.Task())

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
                        rate=self.cfg["sample_rate"],
                        sample_mode=AcquisitionType.FINITE,
                        samps_per_chan=self.cfg["samples"],
                    )

                else:
                    from keithley6485.driver import Keithley6485

                    meter = stack.enter_context(
                        Keithley6485(self.cfg["port"])
                    )

                    if self.cfg["prepare_trigger"]:
                        meter.prepare_immediate_reading()

                self.status.emit(self.key, "Ready")

                origin = self.gate.arrive(self.stop_event)
                if origin is None:
                    return

                self.status.emit(self.key, "Acquiring")
                cycle = 0
                next_due = origin

                while not self.stop_event.is_set():
                    wait = next_due - time.monotonic()

                    if wait > 0 and self.stop_event.wait(wait):
                        break

                    if self.stop_event.is_set():
                        break

                    if self.key == "daq":
                        result = self._read_daq(task)
                    else:
                        m = meter.read_current(mode="fresh")
                        result = {
                            "current_a": float(m.amperes),
                            "raw": str(getattr(m, "raw", "")),
                        }

                    timestamp = utc_now()
                    elapsed = time.monotonic() - origin

                    result.update(
                        timestamp=timestamp,
                        elapsed=elapsed,
                    )

                    if file is not None:
                        if self.key == "daq":
                            v = result["volts"]
                            t = result["temps"]

                            writer.writerow([
                                timestamp,
                                elapsed,
                                *v,
                                *t,
                                t[0] - t[1],
                            ])
                        else:
                            writer.writerow([
                                timestamp,
                                elapsed,
                                result["current_a"],
                                result["raw"],
                            ])

                        file.flush()

                    self.reading.emit(self.key, result)
                    cycle += 1

                    if (
                        self.cfg["count"]
                        and cycle >= self.cfg["count"]
                    ):
                        break

                    # Skip missed intervals instead of burst-reading.
                    next_due = max(
                        next_due + self.cfg["interval"],
                        time.monotonic() + 0.001,
                    )

        except Exception as exc:
            self.gate.cancel()
            self.failed.emit(
                self.key,
                f"{type(exc).__name__}: {exc}",
            )

        finally:
            self.status.emit(self.key, "Stopped")


class KeithleyCommandWorker(QThread):
    result = Signal(str)
    failed = Signal(str)

    def __init__(self, ports, commands):
        super().__init__()
        self.ports = ports
        self.commands = commands

    def run(self):
        try:
            from keithley6485.driver import Keithley6485

            for label, port in self.ports:
                with Keithley6485(port) as meter:
                    for command in self.commands:
                        if command.endswith("?"):
                            result = str(
                                meter.query(command)
                            ).strip()

                            self.result.emit(
                                f"{label} {command} -> {result}"
                            )
                        else:
                            meter.write(command)
                            self.result.emit(
                                f"{label} {command} [sent]"
                            )

        except Exception as exc:
            self.failed.emit(
                f"{type(exc).__name__}: {exc}"
            )


class LabConsole(QMainWindow):
    PLOT_NAMES = {
        "k1": "Keithley 1",
        "k2": "Keithley 2",
        "tc1": "Thermocouple 1",
        "tc2": "Thermocouple 2",
    }

    COLORS = {
        "k1": "#5bdacb",
        "k2": "#f3b669",
        "tc1": "#7db4ff",
        "tc2": "#d59df7",
    }

    def __init__(self):
        super().__init__()

        self.setWindowTitle(
            "InstrumentScripts — Lab Console"
        )
        self.resize(1280, 840)

        self.workers = {}
        self.gate = None
        self.command_worker = None
        self.closing = False
        self.detected_daq = {}
        self.latest = {}

        self.series = {
            key: (
                deque(maxlen=500),
                deque(maxlen=500),
            )
            for key in self.PLOT_NAMES
        }

        self._build()
        self._refresh_ui()

        QTimer.singleShot(250, self.refresh_daq)

        self.scan_timer = QTimer(self)
        self.scan_timer.timeout.connect(self.refresh_daq)
        self.scan_timer.start(15000)

    def _build(self):
        root = QWidget()
        layout = QVBoxLayout(root)
        self.setCentralWidget(root)

        title = QLabel(
            "InstrumentScripts  |  Laboratory Acquisition"
        )
        title.setStyleSheet(
            "font-size: 20pt; font-weight: 600"
        )
        layout.addWidget(title)

        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)

        # -----------------------------------------------------
        # SETUP TAB
        # -----------------------------------------------------

        self.setup = QWidget()
        self.tabs.addTab(
            self.setup,
            "Setup & instruments",
        )

        s = QVBoxLayout(self.setup)

        devices = QGroupBox(
            "Choose exactly which instruments collect samples"
        )
        grid = QGridLayout(devices)

        grid.addWidget(QLabel("Collect?"), 0, 0)
        grid.addWidget(QLabel("Instrument"), 0, 1)
        grid.addWidget(QLabel("Port / device"), 0, 2)
        grid.addWidget(QLabel("Status"), 0, 3)

        self.select = {}
        self.port = {}
        self.indicators = {}

        for row, key in enumerate(
            ("k1", "k2", "daq"),
            1,
        ):
            check = QCheckBox()
            self.select[key] = check

            check.toggled.connect(self._refresh_ui)
            grid.addWidget(check, row, 0)

            instrument_name = (
                "NI USB-6001"
                if key == "daq"
                else self.PLOT_NAMES[key] + " 6485"
            )

            grid.addWidget(
                QLabel(instrument_name),
                row,
                1,
            )

            default_port = (
                "Dev1"
                if key == "daq"
                else "COM3"
                if key == "k1"
                else "COM4"
            )

            edit = QLineEdit(default_port)
            self.port[key] = edit
            grid.addWidget(edit, row, 2)

            status = QLabel(
                "Not checked"
                if key == "daq"
                else "Idle"
            )
            self.indicators[key] = status
            grid.addWidget(status, row, 3)

            if key != "daq":
                grid.addWidget(
                    make_button(
                        "Identify",
                        lambda _checked=False, k=key:
                            self.identify(k),
                    ),
                    row,
                    4,
                )
            else:
                grid.addWidget(
                    make_button(
                        "Scan for devices",
                        self.refresh_daq,
                    ),
                    row,
                    4,
                )

        s.addWidget(devices)

        s.addWidget(
            QLabel(
                "Detected NI devices are not sampled "
                "unless 'Collect' is checked."
            )
        )

        # -----------------------------------------------------
        # USB-6001 SETTINGS
        # -----------------------------------------------------

        daq_options = QGroupBox(
            "USB-6001 thermocouple settings (AD8495, RSE)"
        )
        df = QFormLayout(daq_options)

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
        self.rate.setSuffix(" samples/s/channel")

        self.reference1 = QDoubleSpinBox()
        self.reference1.setRange(-10, 10)
        self.reference1.setDecimals(4)
        self.reference1.setValue(1.25)

        self.reference2 = QDoubleSpinBox()
        self.reference2.setRange(-10, 10)
        self.reference2.setDecimals(4)
        self.reference2.setValue(1.25)

        self.sensitivity = QDoubleSpinBox()
        self.sensitivity.setRange(0.000001, 1)
        self.sensitivity.setDecimals(6)
        self.sensitivity.setValue(0.005)

        self.offset1 = QDoubleSpinBox()
        self.offset1.setRange(-500, 500)
        self.offset1.setDecimals(3)

        self.offset2 = QDoubleSpinBox()
        self.offset2.setRange(-500, 500)
        self.offset2.setDecimals(3)

        for label, field in (
            ("TC1 channel (ai)", self.ai1),
            ("TC2 channel (ai)", self.ai2),
            ("Samples per measurement", self.samples),
            ("Sample rate", self.rate),
            ("TC1 reference (V)", self.reference1),
            ("TC2 reference (V)", self.reference2),
            ("Sensitivity (V/°C)", self.sensitivity),
            ("TC1 offset (°C)", self.offset1),
            ("TC2 offset (°C)", self.offset2),
        ):
            df.addRow(label, field)

        s.addWidget(daq_options)

        # -----------------------------------------------------
        # ACQUISITION & LOGGING
        # -----------------------------------------------------

        acquisition = QGroupBox(
            "Acquisition & CSV logging"
        )
        f = QFormLayout(acquisition)

        self.interval = QDoubleSpinBox()
        self.interval.setRange(0.05, 3600)
        self.interval.setDecimals(2)
        self.interval.setValue(0.5)
        self.interval.setSuffix(" s")

        self.count = QSpinBox()
        self.count.setRange(0, 1000000)
        self.count.setSpecialValueText("Unlimited")

        self.unit = QComboBox()
        self.unit.addItems(["pA", "nA", "A"])
        self.unit.currentTextChanged.connect(
            self._redraw
        )

        self.prepare = QCheckBox(
            "Prepare Keithley immediate trigger"
        )
        self.prepare.setChecked(True)

        f.addRow("Interval", self.interval)
        f.addRow(
            "Samples per instrument (0=unlimited)",
            self.count,
        )
        f.addRow("Current graph units", self.unit)
        f.addRow(self.prepare)

        self.logs = {}
        self.files = {}

        stamp = datetime.now().strftime(
            "%Y%m%d_%H%M%S"
        )

        for key, prefix in (
            ("k1", "keithley1"),
            ("k2", "keithley2"),
            ("daq", "thermocouples"),
        ):
            row = QHBoxLayout()

            log = QCheckBox("Save CSV")
            log.setChecked(True)

            path = QLineEdit(
                f"logs/{prefix}_{stamp}.csv"
            )

            self.logs[key] = log
            self.files[key] = path

            row.addWidget(log)
            row.addWidget(path)

            label = (
                "Thermocouple 1 + TC2"
                if key == "daq"
                else self.PLOT_NAMES[key]
            )

            f.addRow(label, row)

        s.addWidget(acquisition)

        controls = QHBoxLayout()

        self.once = make_button(
            "Read Selected Once",
            lambda: self._start(True),
        )
        self.start = make_button(
            "Start Selected",
            lambda: self._start(False),
        )
        self.stop = make_button(
            "Stop All",
            self._stop,
        )

        controls.addWidget(self.once)
        controls.addWidget(self.start)
        controls.addWidget(self.stop)

        s.addLayout(controls)
        s.addStretch()

        # -----------------------------------------------------
        # LIVE GRAPHS TAB
        # -----------------------------------------------------

        live = QWidget()
        self.tabs.addTab(live, "Live graphs")

        vl = QVBoxLayout(live)
        actions = QHBoxLayout()

        self.live_once = make_button(
            "Read Selected Once",
            lambda: self._start(True),
        )
        self.live_start = make_button(
            "Start Selected",
            lambda: self._start(False),
        )
        self.live_stop = make_button(
            "Stop All",
            self._stop,
        )

        for widget in (
            self.live_once,
            self.live_start,
            self.live_stop,
        ):
            actions.addWidget(widget)

        actions.addStretch()
        vl.addLayout(actions)

        self.values = QLabel("No readings yet")
        self.values.setWordWrap(True)
        vl.addWidget(self.values)

        self.plots_layout = QGridLayout()
        vl.addLayout(self.plots_layout, 1)

        self.plots = {}
        self.curves = {}

        pg.setConfigOptions(
            antialias=True,
            background="#172334",
            foreground="#e4ecf5",
        )

        for key, name in self.PLOT_NAMES.items():
            p = pg.PlotWidget(title=name)
            p.setMinimumHeight(240)
            p.showGrid(x=True, y=True, alpha=0.25)
            p.setLabel(
                "bottom",
                "Elapsed time",
                units="s",
            )

            self.plots[key] = p
            self.curves[key] = p.plot(
                pen=pg.mkPen(
                    self.COLORS[key],
                    width=2,
                )
            )

        self._show_plots()

        # -----------------------------------------------------
        # KEITHLEY CONFIGURATION / SCPI
        # -----------------------------------------------------

        config = QWidget()
        self.tabs.addTab(
            config,
            "Keithley settings / SCPI",
        )
        cl = QVBoxLayout(config)
        form = QFormLayout()

        self.target = QComboBox()
        self.target.addItems([
            "Keithley 1",
            "Keithley 2",
            "Both Keithleys",
        ])
        form.addRow("Target meter", self.target)

        self.options = {}

        definitions = [
            (
                "Auto range",
                ":SENS:CURR:RANG:AUTO",
                "bool",
                True,
            ),
            (
                "Current range (A)",
                ":SENS:CURR:RANG",
                "float",
                "2e-8",
            ),
            (
                "NPLC",
                ":SENS:CURR:NPLC",
                "float",
                "6",
            ),
            (
                "Median filter",
                ":SENS:MED:STAT",
                "bool",
                False,
            ),
            (
                "Median rank",
                ":SENS:MED:RANK",
                "int",
                "2",
            ),
            (
                "Digital average",
                ":SENS:AVER:STAT",
                "bool",
                False,
            ),
            (
                "Average count",
                ":SENS:AVER:COUN",
                "int",
                "5",
            ),
            (
                "Average type",
                ":SENS:AVER:TCON",
                "choice",
                "MOV",
            ),
        ]

        for name, cmd, kind, default in definitions:
            row = QHBoxLayout()
            enabled = QCheckBox("Change")

            if kind == "bool":
                field = QComboBox()
                field.addItems(["OFF", "ON"])
                field.setCurrentText(
                    "ON" if default else "OFF"
                )

            elif kind == "choice":
                field = QComboBox()
                field.addItems(["MOV", "REP"])
                field.setCurrentText(default)

            else:
                field = QLineEdit(str(default))

            row.addWidget(enabled)
            row.addWidget(field, 1)
            form.addRow(name, row)

            self.options[name] = (
                enabled,
                field,
                cmd,
                kind,
            )

        cl.addLayout(form)

        config_controls = QHBoxLayout()

        config_controls.addWidget(
            make_button(
                "Read Settings",
                self.read_settings,
            )
        )
        config_controls.addWidget(
            make_button(
                "Apply Checked Settings",
                self.apply_settings,
            )
        )

        cl.addLayout(config_controls)

        scpi = QHBoxLayout()

        self.scpi = QLineEdit()
        self.scpi.setPlaceholderText(
            ":SENS:CURR:RANG?"
        )

        scpi.addWidget(self.scpi, 1)
        scpi.addWidget(
            make_button("Query", self.query_scpi)
        )
        scpi.addWidget(
            make_button("Write", self.write_scpi)
        )

        cl.addLayout(scpi)

        self.command_log = QPlainTextEdit()
        self.command_log.setReadOnly(True)
        cl.addWidget(self.command_log, 1)

        self.statusBar().showMessage(
            "Choose instruments and start acquisition"
        )

    # ---------------------------------------------------------
    # DEVICE DISCOVERY
    # ---------------------------------------------------------

    def refresh_daq(self):
        if self.workers or self.closing:
            return

        try:
            import nidaqmx

            self.detected_daq = {
                d.name: d.product_type
                for d in nidaqmx.system.System.local().devices
            }

            device = self.port["daq"].text().strip()

            if device in self.detected_daq:
                self.indicators["daq"].setText(
                    f"Detected: {self.detected_daq[device]}"
                )
            else:
                names = ", ".join(self.detected_daq)

                self.indicators["daq"].setText(
                    "Not detected"
                    + (f" ({names})" if names else "")
                )

        except Exception as exc:
            self.detected_daq = {}
            self.indicators["daq"].setText(
                f"Detection error: {exc}"
            )

    def _selected(self):
        return [
            key
            for key in ("k1", "k2", "daq")
            if self.select[key].isChecked()
        ]

    # ---------------------------------------------------------
    # UI ENABLE / DISABLE
    # ---------------------------------------------------------

    def _refresh_ui(self, *_):
        if not hasattr(self, "start"):
            return

        busy = bool(self.workers) or self.closing

        for key in self.select:
            self.select[key].setEnabled(not busy)
            self.port[key].setEnabled(not busy)
            self.files[key].setEnabled(not busy)
            self.logs[key].setEnabled(not busy)

        for field in (
            self.ai1,
            self.ai2,
            self.samples,
            self.rate,
            self.reference1,
            self.reference2,
            self.sensitivity,
            self.offset1,
            self.offset2,
            self.interval,
            self.count,
            self.prepare,
        ):
            field.setEnabled(not busy)

        has_selection = bool(self._selected())

        for field in (
            self.once,
            self.start,
            self.live_once,
            self.live_start,
        ):
            field.setEnabled(
                has_selection and not busy
            )

        for field in (
            self.stop,
            self.live_stop,
        ):
            field.setEnabled(
                bool(self.workers)
            )

        self._show_plots()

    def _show_plots(self):
        if not hasattr(self, "plots_layout"):
            return

        while self.plots_layout.count():
            self.plots_layout.takeAt(0)

        visible = []

        if self.select["k1"].isChecked():
            visible.append("k1")

        if self.select["k2"].isChecked():
            visible.append("k2")

        if self.select["daq"].isChecked():
            visible.extend(("tc1", "tc2"))

        for key, plot in self.plots.items():
            plot.setVisible(key in visible)

        for idx, key in enumerate(visible):
            self.plots_layout.addWidget(
                self.plots[key],
                idx // 2,
                idx % 2,
                1,
                2 if len(visible) == 1 else 1,
            )

    # ---------------------------------------------------------
    # BUILD ACQUISITION CONFIGURATION
    # ---------------------------------------------------------

    def _cfg(self, key, once):
        path = (
            self.files[key].text().strip()
            if self.logs[key].isChecked()
            else ""
        )

        if self.logs[key].isChecked() and not path:
            raise ValueError(
                f"CSV logging for {key} is on "
                "but no filename was given"
            )

        cfg = {
            "csv": path,
            "interval": self.interval.value(),
            "count": 1 if once else self.count.value(),
        }

        if key == "daq":
            if self.ai1.value() == self.ai2.value():
                raise ValueError(
                    "TC1 and TC2 must use different AI channels"
                )

            cfg.update(
                device=self.port[key].text().strip(),
                ai1=self.ai1.value(),
                ai2=self.ai2.value(),
                samples=self.samples.value(),
                sample_rate=self.rate.value(),
                reference1=self.reference1.value(),
                reference2=self.reference2.value(),
                offset1=self.offset1.value(),
                offset2=self.offset2.value(),
                sensitivity=self.sensitivity.value(),
            )

        else:
            cfg.update(
                port=self.port[key].text().strip(),
                prepare_trigger=self.prepare.isChecked(),
            )

        return cfg

    # ---------------------------------------------------------
    # ACQUISITION CONTROL
    # ---------------------------------------------------------

    def _start(self, once=False):
        if self.workers or self.closing:
            return

        if self.command_worker is not None:
            QMessageBox.information(
                self,
                "Busy",
                "Finish the Keithley configuration "
                "command first",
            )
            return

        chosen = self._selected()

        if not chosen:
            return

        try:
            cfgs = {
                key: self._cfg(key, once)
                for key in chosen
            }

            if not all(
                self.port[key].text().strip()
                for key in chosen
            ):
                raise ValueError(
                    "An enabled instrument has "
                    "no port/device name"
                )

            if (
                "k1" in chosen
                and "k2" in chosen
                and cfgs["k1"]["port"].upper()
                == cfgs["k2"]["port"].upper()
            ):
                raise ValueError(
                    "The Keithleys must use different COM ports"
                )

            paths = [
                str(Path(c["csv"]).resolve()).lower()
                for c in cfgs.values()
                if c["csv"]
            ]

            if len(paths) != len(set(paths)):
                raise ValueError(
                    "Each selected instrument must use "
                    "a distinct CSV file"
                )

            if "daq" in chosen:
                self.refresh_daq()
                device = cfgs["daq"]["device"]

                if device not in self.detected_daq:
                    raise ValueError(
                        f"DAQ {device} not detected by NI-DAQmx"
                    )

        except Exception as exc:
            QMessageBox.warning(
                self,
                "Configuration error",
                str(exc),
            )
            return

        for key in ("k1", "k2", "tc1", "tc2"):
            self.series[key][0].clear()
            self.series[key][1].clear()

        self.latest.clear()
        self._redraw()

        self.gate = StartGate(len(chosen))

        for key in chosen:
            worker = AcquisitionWorker(
                key,
                cfgs[key],
                self.gate,
            )
            self.workers[key] = worker

            worker.reading.connect(self._reading)
            worker.status.connect(self._worker_status)
            worker.failed.connect(self._worker_failed)

            worker.finished.connect(
                lambda k=key: self._worker_finished(k)
            )

        for worker in self.workers.values():
            worker.start()

        self.tabs.setCurrentIndex(1)
        self._refresh_ui()

    def _stop(self):
        if self.gate is not None:
            self.gate.cancel()

        for worker in self.workers.values():
            worker.request_stop()

        self.statusBar().showMessage(
            "Stopping acquisitions and closing CSV files..."
        )

    # ---------------------------------------------------------
    # PLOT UPDATES
    # ---------------------------------------------------------

    def _reading(self, key, reading):
        t = reading["elapsed"]

        if key == "daq":
            self.series["tc1"][0].append(t)
            self.series["tc1"][1].append(
                reading["temps"][0]
            )

            self.series["tc2"][0].append(t)
            self.series["tc2"][1].append(
                reading["temps"][1]
            )

            self.latest["tc1"] = reading["temps"][0]
            self.latest["tc2"] = reading["temps"][1]

        else:
            self.series[key][0].append(t)
            self.series[key][1].append(
                reading["current_a"]
            )

            self.latest[key] = reading["current_a"]

        self._redraw()

    def _redraw(self, *_):
        if not hasattr(self, "curves"):
            return

        scale = {
            "pA": 1e12,
            "nA": 1e9,
            "A": 1,
        }[self.unit.currentText()]

        summary = []

        for key in self.PLOT_NAMES:
            x, y = self.series[key]
            current = key.startswith("k")

            factor = scale if current else 1
            unit = (
                self.unit.currentText()
                if current
                else "°C"
            )

            p = self.plots[key]

            p.setLabel(
                "left",
                "Current" if current else "Temperature",
                units=unit,
            )

            if current:
                p.getAxis("left").enableAutoSIPrefix(
                    False
                )

            self.curves[key].setData(
                list(x),
                [v * factor for v in y],
            )

            if key in self.latest:
                summary.append(
                    f"{self.PLOT_NAMES[key]}: "
                    f"{self.latest[key] * factor:.6g} {unit}"
                )

        self.values.setText(
            "     |     ".join(summary)
            if summary
            else "No measurements yet"
        )

    # ---------------------------------------------------------
    # WORKER EVENTS
    # ---------------------------------------------------------

    def _worker_status(self, key, status):
        self.indicators[key].setText(status)

        self.statusBar().showMessage(
            f"{key}: {status}"
        )

    def _worker_failed(self, key, message):
        self._stop()

        if not self.closing:
            QMessageBox.warning(
                self,
                f"{key} acquisition error",
                message,
            )

    def _worker_finished(self, key):
        self.workers.pop(key, None)

        if not self.workers:
            self.gate = None

            self.statusBar().showMessage(
                "Acquisition stopped; CSV files closed"
            )

            if self.closing:
                QTimer.singleShot(0, self.close)

        self._refresh_ui()

    # ---------------------------------------------------------
    # KEITHLEY CONFIGURATION
    # ---------------------------------------------------------

    def _config_target(self):
        if self.target.currentIndex() == 2:
            return "both"

        return (
            "k1"
            if self.target.currentIndex() == 0
            else "k2"
        )

    def identify(self, key):
        self._commands(key, ["*IDN?"])

    def _commands(self, key, commands):
        if self.workers:
            QMessageBox.warning(
                self,
                "Busy",
                "Stop acquisition before sending SCPI commands",
            )
            return

        if self.command_worker is not None:
            QMessageBox.information(
                self,
                "Busy",
                "A Keithley command is still executing",
            )
            return

        names = (
            ("k1", "k2")
            if key == "both"
            else (key,)
        )

        ports = [
            (
                name.upper(),
                self.port[name].text().strip(),
            )
            for name in names
        ]

        if not all(port for _, port in ports):
            QMessageBox.warning(
                self,
                "No port",
                "Enter every selected Keithley COM port",
            )
            return

        if (
            len(set(port.upper() for _, port in ports))
            != len(ports)
        ):
            QMessageBox.warning(
                self,
                "Duplicate ports",
                "Keithleys need distinct COM ports",
            )
            return

        w = KeithleyCommandWorker(
            ports,
            commands,
        )
        self.command_worker = w

        self.command_log.appendPlainText(
            "--- " + ", ".join(
                p for _, p in ports
            ) + " ---"
        )

        w.result.connect(
            self.command_log.appendPlainText
        )

        w.failed.connect(
            lambda m: self.command_log.appendPlainText(
                "ERROR: " + m
            )
        )

        w.finished.connect(
            self._command_finished
        )
        w.start()

    def _command_finished(self):
        self.command_worker = None

        if self.closing and not self.workers:
            QTimer.singleShot(0, self.close)

    def read_settings(self):
        commands = [
            cmd + "?"
            for _, _, cmd, _ in self.options.values()
        ]

        self._commands(
            self._config_target(),
            commands,
        )

    def apply_settings(self):
        commands = []

        for enabled, field, command, kind in (
            self.options.values()
        ):
            if not enabled.isChecked():
                continue

            value = (
                field.currentText()
                if isinstance(field, QComboBox)
                else field.text().strip()
            )

            if not value:
                QMessageBox.warning(
                    self,
                    "Invalid setting",
                    f"Blank value for {command}",
                )
                return

            if kind == "float":
                try:
                    float(value)
                except ValueError:
                    QMessageBox.warning(
                        self,
                        "Invalid setting",
                        f"Enter a number for {command}",
                    )
                    return

            if kind == "int":
                try:
                    int(value)
                except ValueError:
                    QMessageBox.warning(
                        self,
                        "Invalid setting",
                        f"Enter an integer for {command}",
                    )
                    return

            commands.append(
                f"{command} {value}"
            )

        if not commands:
            QMessageBox.information(
                self,
                "No changes",
                "Check Change beside each setting to apply",
            )
            return

        self._commands(
            self._config_target(),
            commands + [":SYST:ERR?"],
        )

    def query_scpi(self):
        text = self.scpi.text().strip()

        if not text:
            return

        if not text.endswith("?"):
            text += "?"

        self._commands(
            self._config_target(),
            [text],
        )

    def write_scpi(self):
        text = self.scpi.text().strip()

        if not text or text.endswith("?"):
            QMessageBox.warning(
                self,
                "SCPI",
                "Enter a SCPI write command (no '?')",
            )
            return

        answer = QMessageBox.question(
            self,
            "Confirm SCPI write",
            f"Send {text!r}?",
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        self._commands(
            self._config_target(),
            [text, ":SYST:ERR?"],
        )

    # ---------------------------------------------------------
    # GRACEFUL SHUTDOWN
    # ---------------------------------------------------------

    def closeEvent(self, event):
        if (
            not self.workers
            and self.command_worker is None
        ):
            event.accept()
            return

        event.ignore()

        if not self.closing:
            self.closing = True
            self._stop()

            self.statusBar().showMessage(
                "Closing: waiting for hardware reads to finish..."
            )


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    window = LabConsole()
    window.show()

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

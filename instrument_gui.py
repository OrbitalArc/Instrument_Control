
"""InstrumentScripts desktop dashboard — Keithley 6485 and NI USB-6001.

Run from the InstrumentScripts repository root:
    py instrument_gui.py

Uses the existing keithley6485.driver.Keithley6485 class, plus nidaqmx.
No import of instrument_gui_backend.py.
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
from PySide6.QtCore import QThread, QTimer, Qt, Signal
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDoubleSpinBox,
    QFormLayout, QFrame, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QFileDialog,
    QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit, QPushButton,
    QScrollArea, QSpinBox, QVBoxLayout, QWidget,
)

THEME = """
QWidget { background:#0d1421; color:#e9f1fa; font:10pt 'Segoe UI'; }
QMainWindow, QDialog { background:#0b1220; }
QFrame#panel, QGroupBox { background:#162235; border:1px solid #2b4056;
    border-radius:12px; }
QGroupBox { margin-top:15px; padding:17px 12px 12px; font-weight:600; }
QGroupBox::title { subcontrol-origin:margin; left:14px; padding:0 5px;
    color:#9fd4e2; }
QFrame#hero { background:#132536; border:1px solid #285065;
    border-radius:14px; }
QLabel#headline { font: bold 23pt 'Segoe UI'; color:#f3f7ff; }
QLabel#subtitle { color:#9eb4c8; }
QLabel#metric { font: bold 12pt 'Segoe UI'; color:#8de0d1; }
QLabel#section { font:bold 12pt 'Segoe UI'; color:#e9f2fd; }
QLabel#muted { color:#98abc1; }
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit {
    background:#0e1a2a; border:1px solid #354b63; border-radius:7px;
    padding:7px; selection-background-color:#187a8d; }
QLineEdit:focus, QComboBox:focus, QSpinBox:focus { border:1px solid #42bcb1; }
QPushButton { background:#233952; border:1px solid #3a536c; border-radius:8px;
    padding:9px 14px; font-weight:600; }
QPushButton:hover { background:#345271; }
QPushButton:disabled { background:#172233; color:#63758b; border-color:#29384c; }
QPushButton#primary { background:#0b897b; color:white; border:1px solid #20bcac; }
QPushButton#primary:hover { background:#0ca090; }
QPushButton#danger { background:#57303e; border:1px solid #ae5967; }
QCheckBox { spacing:9px; }
QCheckBox::indicator { width:17px; height:17px; }
QScrollArea { border:0; background:transparent; }
"""

CHANNELS = {"k1": "Keithley 1", "k2": "Keithley 2",
            "tc1": "Thermocouple 1", "tc2": "Thermocouple 2"}
COLORS = {"k1": "#64ddce", "k2": "#efaf65",
          "tc1": "#82b7ff", "tc2": "#cca4fa"}

# (label, SCPI command, type, default, choices or None, section)
SETTINGS = [
    ("Autorange", ":SENS:CURR:RANG:AUTO", "choice", "OFF", ("OFF", "ON"), "Range & integration"),
    ("Fixed current range (A)", ":SENS:CURR:RANG", "float", "2e-8", None, "Range & integration"),
    ("Integration time (NPLC)", ":SENS:CURR:NPLC", "float", "6", None, "Range & integration"),
    ("Median filter", ":SENS:MED:STAT", "choice", "OFF", ("OFF", "ON"), "Filtering"),
    ("Median rank (1–5)", ":SENS:MED:RANK", "int", "2", None, "Filtering"),
    ("Digital average", ":SENS:AVER:STAT", "choice", "OFF", ("OFF", "ON"), "Filtering"),
    ("Average count", ":SENS:AVER:COUN", "int", "5", None, "Filtering"),
    ("Average type", ":SENS:AVER:TCON", "choice", "MOV", ("MOV", "REP"), "Filtering"),
    ("Advanced filter", ":SENS:AVER:ADV:STAT", "choice", "OFF", ("OFF", "ON"), "Filtering"),
    ("Advanced noise tolerance (%)", ":SENS:AVER:ADV:NTOL", "float", "30", None, "Filtering"),
    ("Autozero", ":SYST:AZER:STAT", "choice", "ON", ("OFF", "ON"), "Zero & display"),
    ("Zero check", ":SYST:ZCH:STAT", "choice", "OFF", ("OFF", "ON"), "Zero & display"),
    ("Zero correction", ":SYST:ZCOR:STAT", "choice", "OFF", ("OFF", "ON"), "Zero & display"),
    ("Display enabled", ":DISP:ENAB", "choice", "ON", ("OFF", "ON"), "Zero & display"),
    ("Trigger delay (s)", ":TRIG:DEL", "float", "0", None, "Trigger"),
    ("Trigger count", ":TRIG:COUN", "int", "1", None, "Trigger"),
]


def label(text, style="muted"):
    w = QLabel(text)
    w.setObjectName(style)
    w.setWordWrap(True)
    return w


def button(text, callback, style=None):
    w = QPushButton(text)
    if style:
        w.setObjectName(style)
    w.clicked.connect(callback)
    return w


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def open_csv(path, header):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists() and p.stat().st_size > 0:
        with p.open("r", newline="", encoding="utf-8") as f:
            old = next(csv.reader(f), [])
        if old != header:
            raise ValueError(f"Existing CSV has a different header: {p}")
    f = p.open("a", newline="", encoding="utf-8")
    writer = csv.writer(f)
    if f.tell() == 0:
        writer.writerow(header)
        f.flush()
    return f, writer


class StartGate:
    def __init__(self, total):
        self.total = total
        self.ready = 0
        self.start_at = None
        self.cancelled = False
        self.cv = threading.Condition()

    def arrive(self, cancel):
        with self.cv:
            self.ready += 1
            if self.ready == self.total:
                self.start_at = time.monotonic() + 0.2
                self.cv.notify_all()
            while self.start_at is None and not self.cancelled:
                if cancel.is_set():
                    return None
                self.cv.wait(0.1)
            if self.cancelled or cancel.is_set():
                return None
            return self.start_at

    def stop(self):
        with self.cv:
            self.cancelled = True
            self.cv.notify_all()


class SampleWorker(QThread):
    measured = Signal(str, object)
    state = Signal(str, str)
    problem = Signal(str, str)

    def __init__(self, key, cfg, gate, one_shot=False):
        super().__init__()
        self.key, self.cfg, self.gate = key, cfg, gate
        self.one_shot = one_shot
        self.cancel = threading.Event()

    def stop(self):
        self.cancel.set()
        self.gate.stop()

    def _daq_read(self, task):
        n = self.cfg["samples"]
        task.start()
        try:
            raw = task.read(number_of_samples_per_channel=n, timeout=5.0)
        finally:
            task.stop()
        if n == 1:
            v = [float(a) for a in raw]
        else:
            v = [sum(channel) / len(channel) for channel in raw]
        if len(v) != 2:
            raise RuntimeError("Expected AI0 and AI1 readings")
        t = [((v[i] - self.cfg[f"reference{i+1}"]) /
              self.cfg["sensitivity"] + self.cfg[f"offset{i+1}"])
             for i in range(2)]
        return {"volts": v, "temps": t}

    def run(self):
        try:
            from contextlib import ExitStack
            with ExitStack() as stack:
                writer, file = None, None
                if not self.one_shot and self.cfg["csv"]:
                    header = (["timestamp_utc", "elapsed_s", "tc1_volts", "tc2_volts",
                               "tc1_c", "tc2_c", "delta_c"] if self.key == "daq"
                              else ["timestamp_utc", "elapsed_s", "current_a", "raw"])
                    file, writer = open_csv(self.cfg["csv"], header)
                    stack.callback(file.close)

                self.state.emit(self.key, "Initializing")
                if self.key == "daq":
                    import nidaqmx
                    from nidaqmx.constants import AcquisitionType, TerminalConfiguration
                    task = stack.enter_context(nidaqmx.Task())
                    for ch in (self.cfg["ai1"], self.cfg["ai2"]):
                        task.ai_channels.add_ai_voltage_chan(
                            f'{self.cfg["device"]}/ai{ch}',
                            terminal_config=TerminalConfiguration.RSE,
                            min_val=-10.0, max_val=10.0)
                    task.timing.cfg_samp_clk_timing(
                        rate=self.cfg["rate"],
                        sample_mode=AcquisitionType.FINITE,
                        samps_per_chan=self.cfg["samples"])
                else:
                    from keithley6485.driver import Keithley6485
                    meter = stack.enter_context(Keithley6485(self.cfg["port"]))
                    if self.cfg["prepare"]:
                        meter.prepare_immediate_reading()

                self.state.emit(self.key, "Ready")
                origin = self.gate.arrive(self.cancel)
                if origin is None:
                    return
                self.state.emit(self.key, "Sampling")
                next_due = origin
                cycles = 0
                while not self.cancel.is_set():
                    delay = next_due - time.monotonic()
                    if delay > 0 and self.cancel.wait(delay):
                        break
                    if self.cancel.is_set():
                        break
                    if self.key == "daq":
                        result = self._daq_read(task)
                    else:
                        m = meter.read_current(mode="fresh")
                        result = {"current_a": float(m.amperes),
                                  "raw": str(getattr(m, "raw", ""))}
                    result.update(timestamp=utc_now(),
                                  elapsed=time.monotonic() - origin)
                    if writer:
                        if self.key == "daq":
                            v, t = result["volts"], result["temps"]
                            writer.writerow([result["timestamp"], result["elapsed"],
                                             *v, *t, t[0] - t[1]])
                        else:
                            writer.writerow([result["timestamp"], result["elapsed"],
                                             result["current_a"], result["raw"]])
                        file.flush()
                    self.measured.emit(self.key, result)
                    cycles += 1
                    if self.one_shot or (self.cfg["count"] and cycles >= self.cfg["count"]):
                        break
                    next_due = max(next_due + self.cfg["interval"],
                                   time.monotonic() + 0.001)
        except Exception as exc:
            self.gate.stop()
            self.problem.emit(self.key, f"{type(exc).__name__}: {exc}")
        finally:
            self.state.emit(self.key, "Idle")


class CommandWorker(QThread):
    output = Signal(str)
    readback = Signal(str, str, str)  # meter, setting label, reply
    problem = Signal(str)

    def __init__(self, ports, operation, commands):
        super().__init__()
        self.ports = ports
        self.operation = operation
        self.commands = commands  # list[(label, scpi)] for read/apply

    def run(self):
        try:
            from keithley6485.driver import Keithley6485
            for name, port in self.ports:
                with Keithley6485(port) as meter:
                    self.output.emit(f"--- {name} ({port}) ---")
                    for label_, command in self.commands:
                        try:
                            if self.operation == "read" or command.endswith("?"):
                                answer = str(meter.query(command)).strip()
                                self.output.emit(f"{label_}: {answer}")
                                if self.operation == "read":
                                    self.readback.emit(name, label_, answer)
                            else:
                                meter.write(command)
                                self.output.emit(f"Sent {command}")
                        except Exception as exc:
                            self.output.emit(f"{label_}: ERROR - {exc}")
                    if self.operation != "read":
                        try:
                            self.output.emit("Error queue: " + str(meter.query(":SYST:ERR?")).strip())
                        except Exception as exc:
                            self.output.emit(f"Could not query error queue: {exc}")
        except Exception as exc:
            self.problem.emit(f"{type(exc).__name__}: {exc}")


class SnapshotDialog(QDialog):
    def __init__(self, main, chosen):
        super().__init__(main)
        self.main = main
        self.chosen = chosen
        self.results = {}
        self.setWindowTitle("Read selected instruments once")
        self.resize(590, 360)
        self.setModal(True)
        l = QVBoxLayout(self)
        l.setSpacing(14)
        l.addWidget(label("Single measurement check", "section"))
        l.addWidget(label("No graphs are changed and no CSV is written. Each selected device takes one reading."))
        self.rows = {}
        for key in chosen:
            panel = QFrame()
            panel.setObjectName("panel")
            row = QHBoxLayout(panel)
            row.addWidget(label("NI USB-6001" if key == "daq" else CHANNELS[key], "section"))
            output = QLabel("Measuring…")
            output.setWordWrap(True)
            output.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            row.addWidget(output, 1)
            l.addWidget(panel)
            self.rows[key] = output
        l.addStretch()
        actions = QHBoxLayout()
        actions.addStretch()
        actions.addWidget(button("Copy values", self.copy_values))
        actions.addWidget(button("Close", self.close))
        l.addLayout(actions)

    def set_result(self, key, result):
        if key == "daq":
            t, v = result["temps"], result["volts"]
            self.rows[key].setText(f"TC1: {t[0]:.3f} °C ({v[0]:.5f} V)\n"
                                    f"TC2: {t[1]:.3f} °C ({v[1]:.5f} V)")
            self.results[key] = f"TC1={t[0]:.6g} °C, TC2={t[1]:.6g} °C"
        else:
            a = result["current_a"]
            self.rows[key].setText(f"{a * 1e12:.6g} pA\n{a:.6e} A")
            self.results[key] = f"{CHANNELS[key]}={a:.6e} A"

    def set_error(self, key, message):
        if key in self.rows:
            self.rows[key].setText("Error: " + message)
        self.results[key] = f"{key}: ERROR {message}"

    def copy_values(self):
        QApplication.clipboard().setText("\n".join(
            self.results.get(k, f"{k}: still measuring") for k in self.chosen))

    def closeEvent(self, event):
        if self.main.mode == "snapshot" and self.main.workers:
            self.main.stop_acquisition()
        event.accept()


class KeithleyConfigDialog(QDialog):
    def __init__(self, main, initial="k1"):
        super().__init__(main)
        self.main = main
        self.worker = None
        self.rows = {}
        self.setWindowTitle("Configure Keithley 6485")
        self.resize(970, 790)
        l = QVBoxLayout(self)
        l.setSpacing(12)
        l.addWidget(label("Keithley 6485 configuration", "section"))
        l.addWidget(label("Read back existing settings or apply only the checked changes. No settings are modified when this window opens."))

        head = QHBoxLayout()
        head.addWidget(label("Target"))
        self.target = QComboBox()
        self.target.addItem("Keithley 1", "k1")
        self.target.addItem("Keithley 2", "k2")
        self.target.addItem("Both Keithleys", "both")
        self.target.setCurrentIndex({"k1":0, "k2":1, "both":2}[initial])
        head.addWidget(self.target)
        head.addStretch()
        head.addWidget(button("Read all settings", self.read_settings))
        l.addLayout(head)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        il = QVBoxLayout(inner)
        il.setSpacing(12)
        previous = None
        group_grid = None
        for name, scpi, typ, default, choices, section in SETTINGS:
            if section != previous:
                grp = QGroupBox(section)
                group_grid = QGridLayout(grp)
                group_grid.setColumnStretch(2, 2)
                group_grid.addWidget(label("Change"), 0, 0)
                group_grid.addWidget(label("Setting"), 0, 1)
                group_grid.addWidget(label("Requested value"), 0, 2)
                group_grid.addWidget(label("Instrument readback"), 0, 3)
                il.addWidget(grp)
                previous = section
                row_index = 1
            box = QCheckBox()
            field = QComboBox() if typ == "choice" else QLineEdit(str(default))
            if typ == "choice":
                field.addItems(choices)
                field.setCurrentText(default)
            current = label("Not read")
            current.setMinimumWidth(200)
            group_grid.addWidget(box, row_index, 0)
            group_grid.addWidget(QLabel(name), row_index, 1)
            group_grid.addWidget(field, row_index, 2)
            group_grid.addWidget(current, row_index, 3)
            self.rows[name] = (box, field, current, scpi, typ)
            row_index += 1
        il.addStretch()
        scroll.setWidget(inner)
        l.addWidget(scroll, 1)

        scpi_grp = QGroupBox("Advanced SCPI console")
        sf = QVBoxLayout(scpi_grp)
        scpi_row = QHBoxLayout()
        self.scpi_input = QLineEdit()
        self.scpi_input.setPlaceholderText(":SENS:CURR:RANG?")
        scpi_row.addWidget(self.scpi_input, 1)
        scpi_row.addWidget(button("Query", self.scpi_query))
        scpi_row.addWidget(button("Write", self.scpi_write))
        sf.addLayout(scpi_row)
        self.console = QPlainTextEdit()
        self.console.setReadOnly(True)
        self.console.setMaximumHeight(118)
        sf.addWidget(self.console)
        l.addWidget(scpi_grp)

        footer = QHBoxLayout()
        footer.addWidget(button("Acquire zero correction…", self.acquire_zero))
        footer.addStretch()
        self.apply_btn = button("Apply checked settings", self.apply, "primary")
        footer.addWidget(self.apply_btn)
        footer.addWidget(button("Close", self.close))
        l.addLayout(footer)

    def _ports(self):
        target = self.target.currentData()
        keys = ("k1", "k2") if target == "both" else (target,)
        entries = [(CHANNELS[k], self.main.port[k].text().strip()) for k in keys]
        if not all(p for _, p in entries):
            raise ValueError("Set the COM port for each targeted Keithley")
        if len(set(p.upper() for _, p in entries)) != len(entries):
            raise ValueError("The two Keithleys cannot share a COM port")
        return entries

    def _send(self, operation, cmds):
        if self.worker is not None or self.main.workers:
            QMessageBox.information(self, "Busy", "Finish the current command or acquisition first.")
            return
        try:
            ports = self._ports()
        except Exception as exc:
            QMessageBox.warning(self, "Port configuration", str(exc))
            return
        self.worker = CommandWorker(ports, operation, cmds)
        self.main.configuration_busy = True
        self.worker.output.connect(self.console.appendPlainText)
        self.worker.readback.connect(self._readback)
        self.worker.problem.connect(lambda error: self.console.appendPlainText("ERROR: " + error))
        self.worker.finished.connect(self._finished)
        self.apply_btn.setEnabled(False)
        self.worker.start()

    def _finished(self):
        self.worker = None
        self.main.configuration_busy = False
        self.apply_btn.setEnabled(True)

    def _readback(self, meter, name, value):
        if name not in self.rows:
            return
        output = self.rows[name][2]
        previous = output.text()
        if self.target.currentData() != "both":
            output.setText(value)
        elif previous == "Not read":
            output.setText(f"{meter}: {value}")
        else:
            output.setText(previous + f" | {meter}: {value}")

    def read_settings(self):
        for _, _, readback, _, _ in self.rows.values():
            readback.setText("Not read")
        self._send("read", [(name, scpi + "?") for name, scpi, *_ in SETTINGS])

    def apply(self):
        cmds = []
        for name, (checked, field, _, cmd, typ) in self.rows.items():
            if not checked.isChecked():
                continue
            value = field.currentText() if isinstance(field, QComboBox) else field.text().strip()
            if typ == "float":
                try:
                    v = float(value)
                    if not (float("-inf") < v < float("inf")):
                        raise ValueError()
                except ValueError:
                    QMessageBox.warning(self, "Invalid value", f"{name} requires a finite number")
                    return
            if typ == "int":
                try:
                    int(value)
                except ValueError:
                    QMessageBox.warning(self, "Invalid value", f"{name} requires an integer")
                    return
            if name == "Median rank (1–5)" and not (1 <= int(value) <= 5):
                QMessageBox.warning(self, "Invalid rank", "Median rank must be 1–5")
                return
            cmds.append((name, f"{cmd} {value}"))
        if not cmds:
            QMessageBox.information(self, "No changes", "Check the rows you want to modify.")
            return
        if any(n in ("Zero check", "Zero correction") for n, _ in cmds):
            if QMessageBox.question(self, "Zero-state changes", "Zero-check/correction changes can affect live readings. Continue?") != QMessageBox.StandardButton.Yes:
                return
        self._send("write", cmds)

    def scpi_query(self):
        scpi = self.scpi_input.text().strip()
        if not scpi:
            return
        if not scpi.endswith("?"):
            scpi += "?"
        self._send("read_raw", [(scpi, scpi)])

    def scpi_write(self):
        scpi = self.scpi_input.text().strip()
        if not scpi or scpi.endswith("?"):
            QMessageBox.warning(self, "Invalid SCPI", "Enter a write command without '?'.")
            return
        if QMessageBox.question(self, "Confirm SCPI write", f"Send {scpi!r} to selected meter(s)?") == QMessageBox.StandardButton.Yes:
            self._send("write", [(scpi, scpi)])

    def acquire_zero(self):
        if QMessageBox.question(self, "Acquire zero correction", "This assumes inputs are properly zeroed, zero check is ON, and zero correction is OFF. Acquire a new zero correction value?") == QMessageBox.StandardButton.Yes:
            self._send("write", [("Acquire zero correction", ":SYST:ZCOR:ACQ")])

    def closeEvent(self, event):
        if self.worker is not None:
            QMessageBox.information(self, "Command in progress", "Finish the instrument command before closing this dialog.")
            event.ignore()
        else:
            event.accept()


class Dashboard(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("InstrumentScripts | Lab Console")
        self.resize(1450, 900)
        self.setMinimumSize(1080, 680)
        self.workers = {}
        self.gate = None
        self.mode = None
        self.snapshot_dialog = None
        self.config_dialog = None
        self.configuration_busy = False
        self.closing = False
        self.latest = {}
        self.traces = {key: (deque(maxlen=500), deque(maxlen=500)) for key in CHANNELS}
        pg.setConfigOptions(background="#122134", foreground="#b9cfdf", antialias=True)
        self.build_ui()
        self.setStyleSheet(THEME)
        self.refresh_ui()
        QTimer.singleShot(300, self.detect_daq)
        self.detect_timer = QTimer(self)
        self.detect_timer.timeout.connect(self.detect_daq)
        self.detect_timer.start(15000)

    def build_ui(self):
        root = QWidget()
        outer = QVBoxLayout(root)
        outer.setContentsMargins(22, 20, 22, 16)
        outer.setSpacing(15)
        self.setCentralWidget(root)

        hero = QFrame()
        hero.setObjectName("hero")
        hr = QHBoxLayout(hero)
        hr.setContentsMargins(19, 15, 19, 15)
        hb = QVBoxLayout()
        hb.addWidget(label("InstrumentScripts", "headline"))
        hb.addWidget(label("Multi-instrument acquisition  ·  Keithley 6485  ·  NI USB-6001", "subtitle"))
        hr.addLayout(hb, 1)
        self.top_status = label("IDLE", "metric")
        hr.addWidget(self.top_status)
        outer.addWidget(hero)

        body = QHBoxLayout()
        body.setSpacing(16)
        outer.addLayout(body, 1)

        sidebar = QWidget()
        sl = QVBoxLayout(sidebar)
        sl.setContentsMargins(0, 0, 5, 0)
        sl.setSpacing(12)
        side_scroll = QScrollArea()
        side_scroll.setWidgetResizable(True)
        side_scroll.setFixedWidth(420)
        side_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        side_scroll.setWidget(sidebar)
        body.addWidget(side_scroll)

        selector = QFrame()
        selector.setObjectName("panel")
        sel = QVBoxLayout(selector)
        sel.setContentsMargins(16, 15, 16, 15)
        sel.setSpacing(10)
        sel.addWidget(label("Instruments", "section"))
        sel.addWidget(label("Check only the devices you want to measure. Detection alone never starts sampling."))
        self.select, self.port, self.status_labels = {}, {}, {}
        for key, name, default in (("k1", "Keithley 6485 · 1", "COM3"),
                                   ("k2", "Keithley 6485 · 2", "COM4"),
                                   ("daq", "NI USB-6001 · Thermocouples", "Dev1")):
            sub = QFrame()
            sub.setObjectName("panel")
            sub.setStyleSheet("QFrame#panel {background:#1c2d42; border-radius:9px;}")
            subl = QVBoxLayout(sub)
            subl.setContentsMargins(11, 9, 11, 9)
            top = QHBoxLayout()
            check = QCheckBox(name)
            check.toggled.connect(self.refresh_ui)
            self.select[key] = check
            top.addWidget(check, 1)
            if key != "daq":
                top.addWidget(button("Configure", lambda _=False, k=key: self.configure(k)))
            else:
                top.addWidget(button("Detect", self.detect_daq))
            subl.addLayout(top)
            low = QHBoxLayout()
            port = QLineEdit(default)
            port.setMaximumWidth(110)
            self.port[key] = port
            low.addWidget(port)
            state = label("Idle" if key != "daq" else "Checking…")
            self.status_labels[key] = state
            low.addWidget(state, 1)
            subl.addLayout(low)
            sel.addWidget(sub)
        sel.addWidget(button("Configure both Keithleys…", lambda: self.configure("both")))
        sl.addWidget(selector)

        acquisition = QFrame()
        acquisition.setObjectName("panel")
        ac = QVBoxLayout(acquisition)
        ac.setContentsMargins(16, 14, 16, 14)
        ac.addWidget(label("Acquisition", "section"))
        af = QFormLayout()
        self.interval = QDoubleSpinBox()
        self.interval.setRange(.05, 3600)
        self.interval.setDecimals(2)
        self.interval.setValue(.5)
        self.interval.setSuffix(" s")
        self.count = QSpinBox()
        self.count.setRange(0, 1000000)
        self.count.setSpecialValueText("Unlimited")
        self.units = QComboBox()
        self.units.addItems(["pA", "nA", "A"])
        self.units.currentTextChanged.connect(self.redraw)
        self.prepare = QCheckBox("Prepare immediate Keithley readings")
        self.prepare.setChecked(True)
        af.addRow("Interval", self.interval)
        af.addRow("Samples (0=∞)", self.count)
        af.addRow("Current unit", self.units)
        ac.addLayout(af)
        ac.addWidget(self.prepare)
        sl.addWidget(acquisition)

        # Collapsible advanced DAQ calibration to keep main controls uncluttered.
        self.daq_group = QGroupBox("USB-6001 channel setup")
        self.daq_group.setCheckable(True)
        self.daq_group.setChecked(False)
        df = QFormLayout(self.daq_group)
        self.ai1 = QSpinBox(); self.ai1.setRange(0, 7)
        self.ai2 = QSpinBox(); self.ai2.setRange(0, 7); self.ai2.setValue(1)
        self.samples = QSpinBox(); self.samples.setRange(2, 1000); self.samples.setValue(10)
        self.rate = QDoubleSpinBox(); self.rate.setRange(10, 10000); self.rate.setValue(1000)
        self.rate.setSuffix(" Hz/channel")
        self.refs = []
        self.offsets = []
        for i in range(2):
            w = QDoubleSpinBox(); w.setRange(-10, 10); w.setDecimals(4); w.setValue(1.25)
            self.refs.append(w)
            o = QDoubleSpinBox(); o.setRange(-500, 500); o.setDecimals(3)
            self.offsets.append(o)
        self.sensitivity = QDoubleSpinBox()
        self.sensitivity.setDecimals(6); self.sensitivity.setRange(.000001, 1); self.sensitivity.setValue(.005)
        for n, w in (("TC1 AI", self.ai1), ("TC2 AI", self.ai2),
                     ("Samples/reading", self.samples), ("Sample rate", self.rate),
                     ("TC1 reference V", self.refs[0]), ("TC2 reference V", self.refs[1]),
                     ("Sensitivity V/°C", self.sensitivity),
                     ("TC1 offset °C", self.offsets[0]), ("TC2 offset °C", self.offsets[1])):
            df.addRow(n, w)
        sl.addWidget(self.daq_group)

        logging = QFrame()
        logging.setObjectName("panel")
        lg = QVBoxLayout(logging)
        lg.setContentsMargins(16, 12, 16, 12)
        lg.addWidget(label("CSV recording", "section"))
        self.log, self.csv_path = {}, {}
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        for key, friendly in (("k1", "Keithley 1"), ("k2", "Keithley 2"), ("daq", "Temperatures")):
            r = QHBoxLayout()
            check = QCheckBox(friendly)
            check.setChecked(True)
            self.log[key] = check
            field = QLineEdit(f"logs/{key}_{stamp}.csv")
            field.setToolTip("CSV appended when streaming; never written by Read Once")
            self.csv_path[key] = field
            r.addWidget(check)
            r.addWidget(field, 1)
            r.addWidget(button("…", lambda _=False, k=key: self.browse_csv(k)))
            lg.addLayout(r)
        lg.addWidget(label("Read Once never records data; Start Selected uses enabled CSV files."))
        sl.addWidget(logging)
        sl.addStretch()

        main = QWidget()
        ml = QVBoxLayout(main)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(14)
        body.addWidget(main, 1)
        toolbar = QFrame(); toolbar.setObjectName("panel")
        tr = QHBoxLayout(toolbar)
        tr.setContentsMargins(14, 11, 14, 11)
        tr.addWidget(label("Live measurements", "section"), 1)
        self.once = button("Read selected once", lambda: self.start_acquisition(True))
        self.start = button("▶ Start selected", lambda: self.start_acquisition(False), "primary")
        self.stop_btn = button("■ Stop all", self.stop_acquisition, "danger")
        tr.addWidget(self.once)
        tr.addWidget(self.start)
        tr.addWidget(self.stop_btn)
        ml.addWidget(toolbar)
        self.readouts = QFrame(); self.readouts.setObjectName("panel")
        rr = QHBoxLayout(self.readouts)
        rr.setContentsMargins(16, 11, 16, 11)
        self.readout_labels = {}
        for key in CHANNELS:
            out = label("—", "metric")
            self.readout_labels[key] = out
            rr.addWidget(out, 1)
        ml.addWidget(self.readouts)
        self.graph_panel = QFrame(); self.graph_panel.setObjectName("panel")
        graphs = QVBoxLayout(self.graph_panel)
        graphs.setContentsMargins(12, 12, 12, 12)
        self.graph_grid = QGridLayout()
        self.graph_grid.setSpacing(11)
        graphs.addLayout(self.graph_grid, 1)
        self.empty = label("Choose an instrument on the left to display its live graph.")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        graphs.addWidget(self.empty)
        ml.addWidget(self.graph_panel, 1)
        self.plots, self.curves = {}, {}
        for key, name in CHANNELS.items():
            plot = pg.PlotWidget(title=name)
            plot.setMinimumHeight(190)
            plot.showGrid(x=True, y=True, alpha=.2)
            plot.setLabel("bottom", "Elapsed time", units="s")
            plot.getAxis("left").enableAutoSIPrefix(False)
            self.plots[key] = plot
            self.curves[key] = plot.plot(pen=pg.mkPen(COLORS[key], width=2))
        self.statusBar().showMessage("Ready — choose instruments, then Read once or Start")

    def browse_csv(self, key):
        path, _ = QFileDialog.getSaveFileName(
            self, "Save instrument data", self.csv_path[key].text(), "CSV (*.csv)")
        if path:
            self.csv_path[key].setText(path)

    def selected(self):
        return [k for k in ("k1", "k2", "daq") if self.select[k].isChecked()]

    def refresh_ui(self, *_):
        busy = bool(self.workers) or self.closing
        for key in self.select:
            self.select[key].setEnabled(not busy)
            self.port[key].setEnabled(not busy)
            self.log[key].setEnabled(not busy)
            self.csv_path[key].setEnabled(not busy)
        for w in (self.interval, self.count, self.prepare,
                  self.ai1, self.ai2, self.samples, self.rate, *self.refs,
                  *self.offsets, self.sensitivity):
            w.setEnabled(not busy)
        for w in (self.once, self.start):
            w.setEnabled(bool(self.selected()) and not busy and not self.configuration_busy)
        self.stop_btn.setEnabled(busy)
        self.top_status.setText("ACQUIRING" if busy else "READY")
        self.rebuild_graphs()

    def rebuild_graphs(self):
        while self.graph_grid.count():
            self.graph_grid.takeAt(0)
        names = []
        if self.select["k1"].isChecked(): names.append("k1")
        if self.select["k2"].isChecked(): names.append("k2")
        if self.select["daq"].isChecked(): names.extend(("tc1", "tc2"))
        self.empty.setVisible(not names)
        for key, plot in self.plots.items():
            plot.setVisible(key in names)
            self.readout_labels[key].setVisible(key in names)
        for i, key in enumerate(names):
            self.graph_grid.addWidget(self.plots[key], i // 2, i % 2,
                                      1, 2 if len(names) == 1 else 1)
        for i in range(2):
            self.graph_grid.setColumnStretch(i, 1)

    def detect_daq(self):
        if self.workers or self.closing:
            return
        try:
            import nidaqmx
            found = {d.name: d.product_type for d in nidaqmx.system.System.local().devices}
            desired = self.port["daq"].text().strip()
            msg = f"Detected · {found[desired]}" if desired in found else "Not detected"
            self.status_labels["daq"].setText(msg)
        except Exception as exc:
            self.status_labels["daq"].setText(f"Detection error: {exc}")

    def cfg(self, key, once):
        dest = self.csv_path[key].text().strip() if self.log[key].isChecked() and not once else ""
        if self.log[key].isChecked() and not once and not dest:
            raise ValueError(f"CSV path missing for {key}")
        result = {"interval": self.interval.value(), "count": 1 if once else self.count.value(),
                  "csv": dest}
        if key == "daq":
            if self.ai1.value() == self.ai2.value():
                raise ValueError("TC1 and TC2 must be on separate analog inputs")
            result.update(device=self.port[key].text().strip(), ai1=self.ai1.value(),
                          ai2=self.ai2.value(), samples=self.samples.value(),
                          rate=self.rate.value(), reference1=self.refs[0].value(),
                          reference2=self.refs[1].value(), offset1=self.offsets[0].value(),
                          offset2=self.offsets[1].value(), sensitivity=self.sensitivity.value())
        else:
            result.update(port=self.port[key].text().strip(), prepare=self.prepare.isChecked())
        if not (result.get("port") or result.get("device")):
            raise ValueError(f"Enter an instrument port/device for {key}")
        return result

    def start_acquisition(self, once=False):
        if self.workers or self.configuration_busy or self.closing:
            return
        chosen = self.selected()
        if not chosen:
            return
        try:
            cfg = {key: self.cfg(key, once) for key in chosen}
            if "k1" in cfg and "k2" in cfg and cfg["k1"]["port"].upper() == cfg["k2"]["port"].upper():
                raise ValueError("Select different COM ports for the two Keithleys")
            paths = [str(Path(c["csv"]).resolve()).casefold() for c in cfg.values() if c["csv"]]
            if len(paths) != len(set(paths)):
                raise ValueError("Each instrument must write to a separate CSV file")
            if "daq" in cfg:
                import nidaqmx
                devices = {d.name for d in nidaqmx.system.System.local().devices}
                if cfg["daq"]["device"] not in devices:
                    raise ValueError("Selected NI DAQ device is not currently detected")
        except Exception as exc:
            QMessageBox.warning(self, "Invalid acquisition setup", str(exc))
            return

        self.gate = StartGate(len(chosen))
        self.mode = "snapshot" if once else "stream"
        if once:
            self.snapshot_dialog = SnapshotDialog(self, chosen)
            self.snapshot_dialog.show()
        else:
            self.snapshot_dialog = None
            for key in self.traces:
                self.traces[key][0].clear()
                self.traces[key][1].clear()
            self.latest.clear()
            self.redraw()
        for key in chosen:
            worker = SampleWorker(key, cfg[key], self.gate, once)
            worker.measured.connect(self.on_measurement)
            worker.state.connect(self.on_state)
            worker.problem.connect(self.on_problem)
            worker.finished.connect(lambda k=key: self.on_finished(k))
            self.workers[key] = worker
        for worker in self.workers.values():
            worker.start()
        self.refresh_ui()

    def stop_acquisition(self):
        if self.gate:
            self.gate.stop()
        for worker in tuple(self.workers.values()):
            worker.stop()
        self.statusBar().showMessage("Stopping after the current hardware read; flushing CSV…")

    def on_measurement(self, key, data):
        if self.mode == "snapshot":
            if self.snapshot_dialog is not None:
                self.snapshot_dialog.set_result(key, data)
            return
        elapsed = data["elapsed"]
        if key == "daq":
            for i, label_ in enumerate(("tc1", "tc2")):
                self.traces[label_][0].append(elapsed)
                self.traces[label_][1].append(data["temps"][i])
                self.latest[label_] = data["temps"][i]
        else:
            self.traces[key][0].append(elapsed)
            self.traces[key][1].append(data["current_a"])
            self.latest[key] = data["current_a"]
        self.redraw()

    def redraw(self, *_):
        unit = self.units.currentText()
        scale = {"pA": 1e12, "nA": 1e9, "A": 1}[unit]
        for key, plot in self.plots.items():
            current = key in ("k1", "k2")
            factor = scale if current else 1
            suffix = unit if current else "°C"
            plot.setLabel("left", "Current" if current else "Temperature", units=suffix)
            t, values = self.traces[key]
            self.curves[key].setData(list(t), [v * factor for v in values])
            self.readout_labels[key].setText(
                f"{CHANNELS[key]}\n{self.latest[key] * factor:.6g} {suffix}"
                if key in self.latest else f"{CHANNELS[key]}\n—")

    def on_state(self, key, state):
        self.status_labels[key].setText(state)
        self.statusBar().showMessage(f"{CHANNELS.get(key, 'USB-6001')}: {state}")

    def on_problem(self, key, message):
        self.stop_acquisition()
        if self.mode == "snapshot" and self.snapshot_dialog is not None:
            self.snapshot_dialog.set_error(key, message)
        elif not self.closing:
            QMessageBox.warning(self, "Instrument error", f"{key}: {message}")

    def on_finished(self, key):
        self.workers.pop(key, None)
        if not self.workers:
            if self.mode == "snapshot" and self.snapshot_dialog is not None:
                for instrument in self.snapshot_dialog.chosen:
                    if instrument not in self.snapshot_dialog.results:
                        self.snapshot_dialog.set_error(instrument, "No reading (cancelled or stopped)")
            self.gate = None
            self.mode = None
            if self.closing:
                QTimer.singleShot(0, self.close)
            else:
                self.statusBar().showMessage("Acquisition complete; hardware and CSV released")
                self.detect_daq()
        self.refresh_ui()

    def configure(self, key="k1"):
        if self.workers or self.closing:
            QMessageBox.information(self, "Acquisition in progress", "Stop acquisition before configuring a Keithley")
            return
        if self.config_dialog is not None and self.config_dialog.isVisible():
            self.config_dialog.raise_()
            self.config_dialog.activateWindow()
            return
        self.config_dialog = KeithleyConfigDialog(self, key)
        self.config_dialog.show()

    def closeEvent(self, event):
        if not self.workers and not self.configuration_busy:
            event.accept()
            return
        event.ignore()
        if not self.closing:
            self.closing = True
            self.stop_acquisition()
            self.statusBar().showMessage("Shutting down instrument sessions and CSV files…")
        if self.configuration_busy and not self.workers:
            # The configuration dialog owns its worker; retry on completion.
            QTimer.singleShot(300, self.close)


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    gui = Dashboard()
    gui.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

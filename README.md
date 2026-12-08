
# InstrumentScripts

**Laboratory Instrument Control, Data Acquisition, and Visualization**

InstrumentScripts is a Python-based laboratory instrumentation platform for controlling, configuring, monitoring, and recording measurements from scientific instruments.

The project provides a graphical desktop application, reusable instrument drivers, command-line utilities, real-time plotting, and CSV data logging.

It is designed for both engineers who need advanced instrument control and laboratory personnel who prefer a straightforward graphical interface.

## Supported Instruments

| Instrument | Connection | Measurements |
|---|---|---|
| Keithley 6485 Picoammeter | RS-232 / PyVISA | Current (A, nA, pA) |
| Dual Keithley 6485 | Two independent RS-232 ports | Two current channels and their difference |
| NI USB-6001 DAQ | USB / NI-DAQmx | Two amplified thermocouple channels |

### Key Features

- Modern graphical desktop interface
- Single- and dual-instrument acquisition
- Instrument discovery and connection management
- Automatic Keithley configuration readback
- Advanced instrument settings and SCPI control
- Individual measurements and continuous acquisition
- Real-time current and temperature plots
- Side-by-side dual-Keithley plots
- Simultaneous plotting and CSV logging
- Configurable acquisition intervals
- Adjustable graph history and sample counts
- UTC timestamps
- Thermocouple calibration
- Reusable Python instrument drivers
- Consistent command-line interfaces
- Automatic instrument connection cleanup

---

# 1. Getting Started

There are two ways to use InstrumentScripts.

## Graphical Desktop Application (Recommended)

The desktop application is intended for routine laboratory use.

Users can configure and operate instruments without entering terminal commands.

Features include:

- Selecting an instrument
- Choosing one or two Keithley picoammeters
- Selecting serial ports or a DAQ device
- Connecting to instruments
- Viewing existing instrument settings
- Adjusting measurement configuration
- Acquiring individual readings
- Starting and stopping live measurements
- Viewing continuously updating graphs
- Selecting CSV output files
- Accessing advanced SCPI commands

**For most laboratory users, the graphical interface is the recommended method.**

## Command-Line Interface (Advanced)

The command-line interface provides direct control for scripting, automation, debugging, and development.

Available commands include:

```text
read
stream
plot
configure
query
write
```

The exact commands available depend on the instrument.

Both interfaces use the same underlying hardware drivers.

---

# 2. Project Structure

```text
InstrumentScripts/
│
├── instrument_gui.py
├── instrument_gui_backend.py
├── Launch Lab Console.bat
│
├── keithley6485/
│   ├── __init__.py
│   ├── __main__.py
│   ├── arguments.py
│   ├── driver.py
│   ├── dual.py
│   └── README.md
│
├── usb6001/
│   ├── __init__.py
│   ├── __main__.py
│   ├── driver.py
│   └── README.md
│
├── examples/
│   ├── basic_measurement.py
│   ├── live_plot.py
│   ├── test_connection.py
│   └── usb6001_basic.py
│
├── logs/
│
├── requirements.txt
├── README.md
└── .gitignore
```

The diagram shows the intended project layout. The Windows batch launcher is optional and must be added separately if it has not already been created.

The `logs/` directory is created automatically when a measurement is saved.

## File Descriptions

| File | Purpose |
|---|---|
| `instrument_gui.py` | Main PySide6 graphical application |
| `instrument_gui_backend.py` | Hardware adapter connecting the GUI to existing drivers |
| `keithley6485/driver.py` | Single Keithley 6485 driver |
| `keithley6485/dual.py` | Dual Keithley acquisition and logging |
| `keithley6485/__main__.py` | Single Keithley command-line interface |
| `keithley6485/arguments.py` | Shared Keithley serial connection options |
| `usb6001/driver.py` | Dual-channel DAQ/thermocouple driver |
| `usb6001/__main__.py` | USB-6001 command-line interface |
| `requirements.txt` | Python dependencies |
| `logs/` | Experimental measurement files |

The GUI uses the existing instrument drivers rather than implementing separate hardware communication code.

---

# 3. Installation

## 3.1 System Requirements

Recommended environment:

- Windows 10 or Windows 11
- Python 3.10 or newer, with compatible dependencies
- USB connection for NI USB-6001
- RS-232 or USB-to-RS-232 connection for Keithley instruments
- NI-DAQmx installed when using the USB-6001

The Python GUI and Keithley software may also run on other operating systems with compatible dependencies and drivers.

The installation commands below target Windows.

## 3.2 Install Python

Download Python from:

https://www.python.org/downloads/

During installation, enable the option to add Python to PATH if offered.

Verify installation:

```powershell
py --version
```

## 3.3 Install Dependencies

Open PowerShell in the `InstrumentScripts` directory.

Install the project's requirements:

```powershell
py -m pip install -r requirements.txt
```

The complete GUI-enabled project requires these packages:

| Package | Purpose |
|---|---|
| `PySide6` | Desktop graphical interface |
| `pyqtgraph` | Real-time embedded graphs |
| `numpy` | Numerical support for plotting |
| `pyvisa` | Instrument communication |
| `pyvisa-py` | Python VISA backend |
| `pyserial` | RS-232 communication and serial-port discovery |
| `nidaqmx` | NI DAQ hardware communication |
| `matplotlib` | Existing CLI plotting tools |

If the GUI dependencies are not yet included in `requirements.txt`, install them using:

```powershell
py -m pip install PySide6 pyqtgraph numpy
```

### Optional: Virtual Environment

To isolate the project's dependencies:

```powershell
py -m venv .venv
```

Activate it:

```powershell
.\.venv\Scripts\Activate.ps1
```

Install dependencies:

```powershell
python -m pip install -r requirements.txt
```

Use the virtual environment's Python interpreter when launching the application.

## 3.4 NI-DAQmx Installation

The USB-6001 requires National Instruments' system-level NI-DAQmx driver.

Download:

https://www.ni.com/en/support/downloads/drivers/download.ni-daq-mx.html

After installation:

1. Connect the USB-6001.
2. Open NI Measurement & Automation Explorer (NI MAX).
3. Confirm that the device appears.
4. Run its self-test.
5. Record its assigned device name.

A typical device name is:

```text
Dev1
```

The Python `nidaqmx` package alone does not replace the NI-DAQmx hardware driver.

## 3.5 Keithley Serial Connections

Each Keithley 6485 communicates through RS-232.

For a single instrument:

```text
Computer
   |
   +--- COM3 --- Keithley 6485
```

For two instruments:

```text
Computer
   |
   +--- COM3 --- Keithley 6485 #1
   |
   +--- COM4 --- Keithley 6485 #2
```

The actual COM port numbers depend on the computer.

Default communication settings used by the project:

| Parameter | Default |
|---|---|
| Baud rate | 9600 |
| Data bits | 8 |
| Parity | None |
| Stop bits | 1 |
| Flow control | None |
| Timeout | 10000 ms |
| VISA backend | `@py` |

Verify that the instrument and software use matching serial settings.

---

# 4. Launching the Desktop Application

The graphical application is the primary interface for routine laboratory use.

## Option A: Launch from Python

From the project root:

```powershell
py instrument_gui.py
```

The application opens its instrument-selection screen.

## Option B: Double-Click the Launcher

If `Launch Lab Console.bat` has been created, double-click:

```text
Launch Lab Console.bat
```

This launches the graphical interface without requiring the user to enter commands.

The launcher can use the project's `.venv` Python environment if present.

### First-Time Setup

Before launching:

1. Install Python.
2. Install project dependencies.
3. Install NI-DAQmx if using the USB-6001.
4. Connect the desired instruments.
5. Verify instrument power and physical connections.

After setup, routine operation can be performed through the GUI.

---

# 5. Desktop Application Overview

The application uses a dark-themed Qt interface with embedded real-time plots.

Its workflow is:

```text
Launch Application
        |
        v
Select Instrument
        |
        +------ Keithley 6485
        |           |
        |           +--- One Picoammeter
        |           |
        |           +--- Two Picoammeters
        |
        +------ NI USB-6001
                    |
                    +--- Two Thermocouple Channels
        |
        v
Configure Connection
        |
        v
Connect to Instrument
        |
        v
Review / Configure Settings
        |
        v
Select Measurement Options
        |
        v
Read / Stream / Plot
        |
        v
CSV Recording
```

The workspace includes separate sections for instrument connection, configuration, live measurements, and advanced controls.

## 5.1 Instrument Selection

On startup, users choose between:

**Keithley 6485**

Supports one or two picoammeters.

**NI USB-6001**

Supports two amplified thermocouples.

Selecting an instrument opens its setup workspace.

The application currently operates one selected acquisition mode at a time within a GUI instance.

To monitor the USB-6001 and Keithleys simultaneously, use separate processes as described later.

## 5.2 Connection Setup

The connection screen allows users to select hardware interfaces.

For Keithley instruments:

- One or two meters
- Individual COM ports
- Baud rate
- Communication timeout
- VISA backend
- Additional serial options in single-meter mode

For the USB-6001:

- DAQ device name
- Analog input channel assignments
- Calibration and scaling options

The **Refresh detected devices** button attempts to discover available serial ports or NI devices.

Detection does not guarantee that a discovered device is a compatible instrument.

### Connect & Read Settings

For Keithley instruments, connecting also attempts to retrieve the current instrument configuration.

This allows users to inspect settings before making changes.

For the USB-6001, the acquisition configuration is primarily controlled by the software and NI-DAQmx task.

---

# 6. Using a Single Keithley 6485 in the GUI

## 6.1 Connect

1. Launch the application.
2. Select **Keithley 6485**.
3. Set the instrument count to **1**.
4. Select its COM port.
5. Verify serial communication settings.
6. Click **Connect & read settings**.

The application attempts to identify the instrument and retrieve its configuration.

## 6.2 Review Configuration

Open the **Keithley configuration** tab.

The table displays supported settings, including:

- Current range
- Autoranging
- Integration time
- Median filter
- Digital averaging
- Autozero
- Zero check
- Zero correction
- Trigger configuration
- Display digits

The current values are retrieved from the instrument through SCPI queries.

A setting may be displayed as unavailable if its query is unsupported or fails.

## 6.3 Change Settings

To change an instrument setting:

1. Check the box beside the desired setting.
2. Enter or select its new value.
3. Choose **Meter 1**.
4. Click **Apply checked settings**.
5. Refresh the configuration to verify the result.

Only checked settings are sent to the instrument.

Connecting to the Keithley does not automatically overwrite its existing configuration.

Advanced options not included in the table can be accessed through the SCPI console.

## 6.4 Acquire One Reading

Click:

**Take one reading**

The application retrieves a current measurement and displays it in the live measurements tab.

## 6.5 Continuous Acquisition

Configure:

- Measurement interval
- Measurement count
- Current display unit
- Plot history
- Read mode
- CSV recording

Then click:

**Start live acquisition**

The application begins updating the displayed measurement and graph.

Click **Stop** to end acquisition.

Stopping may be delayed until an in-progress instrument read completes.

---

# 7. Using Two Keithley 6485s in the GUI

The application supports two identical Keithley 6485 picoammeters connected to different serial ports.

This mode depends on the existing:

```python
keithley6485.dual.DualKeithley
```

It does not replace or duplicate the dual-instrument driver.

## 7.1 Connect Two Instruments

1. Launch the application.
2. Select **Keithley 6485**.
3. Change the instrument count to **2**.
4. Select the first COM port.
5. Select the second COM port.
6. Click **Connect & read settings**.

Example configuration:

```text
Instrument count: 2
Keithley 1: COM3
Keithley 2: COM4
Baud rate: 9600
```

The COM ports must be different.

The application attempts to identify both instruments.

## 7.2 Independent Configuration

The configuration table displays separate columns for:

```text
Setting | Meter 1 | Meter 2 | New Value
```

Configuration changes can target:

- Meter 1
- Meter 2
- Both meters

This makes it possible to compare instrument configurations or apply identical settings to both meters.

### Example

Suppose Meter 1 uses:

```text
NPLC: 1
Current range: 20 nA
```

And Meter 2 uses:

```text
NPLC: 6
Current range: 20 nA
```

Both configurations can be viewed before changing either instrument.

To set both to 6 NPLC:

1. Check **Integration (NPLC)**.
2. Enter `6`.
3. Select **Both**.
4. Click **Apply checked settings**.
5. Refresh and verify both readings.

## 7.3 Concurrent Measurements

The existing dual driver uses separate communication threads for the two instruments.

The program submits both reading requests concurrently and waits for their results.

This reduces unnecessary sequential communication delays.

The instruments are **not hardware-synchronized**.

Each measurement has its own timestamp.

## 7.4 Side-by-Side Plotting

Dual mode displays two current graphs:

```text
+---------------------------+---------------------------+
| Keithley 1                | Keithley 2                |
| COM3                      | COM4                      |
|                           |                           |
| Current (pA)              | Current (pA)              |
|                           |                           |
|     /\     /\             |     /\       /\           |
|  __/  \___/  \__          |  __/  \_____/  \_         |
|                           |                           |
| Elapsed Time              | Elapsed Time              |
+---------------------------+---------------------------+
```

Each graph has independent Y-axis scaling.

The application displays:

- Keithley 1 current
- Keithley 2 current
- Difference between the currents
- Acquisition count
- Timestamp of the latest reading

Current differences are calculated as:

```text
Delta = Keithley 1 - Keithley 2
```

Negative values are preserved.

## 7.5 Dual CSV Logging

Both measurements are stored in the same CSV file.

The GUI uses the existing dual module's CSV schema.

Columns:

```text
sample
elapsed_s
keithley1_timestamp_utc
keithley1_amperes
keithley1_raw
keithley2_timestamp_utc
keithley2_amperes
keithley2_raw
delta_amperes
```

One row is recorded for each completed paired acquisition.

The elapsed time represents the completion of the paired read.

The two instruments' individual timestamps are retained.

---

# 8. Using the NI USB-6001 in the GUI

The NI USB-6001 is used to acquire analog voltage signals from two thermocouple amplifier boards.

The current project supports two AD8495-based amplifier channels.

## 8.1 Connect

1. Launch the application.
2. Select **NI USB-6001**.
3. Select the DAQ device.
4. Verify the analog input assignments.
5. Review the amplifier calibration.
6. Click **Connect & read settings**.

Default channels:

| Sensor | Channel |
|---|---|
| Thermocouple 1 | AI0 |
| Thermocouple 2 | AI1 |

## 8.2 Configure the DAQ

The DAQ configuration tab includes:

- Analog input selection
- Number of samples averaged
- Input voltage range
- Amplifier reference voltage
- Amplifier sensitivity
- Temperature calibration offset

Unlike Keithley configuration, most of these are software-side acquisition settings.

Disconnect and reconnect the DAQ to apply changes to its acquisition task.

## 8.3 AD8495 Temperature Conversion

The nominal transfer function is:

```text
Vout = Vref + (0.005 × Temperature_C)
```

The software calculates:

```text
Temperature_C =
    (Vout - Vref) / Sensitivity
    + Calibration_Offset_C
```

For the currently used amplifier configuration:

```text
Reference voltage: 1.25 V
Sensitivity:       0.005 V/°C
```

Example:

```text
Measured output: 1.375 V
Reference:       1.250 V

Temperature = (1.375 - 1.250) / 0.005
Temperature = 25 °C
```

**Important:** A 1.25 V offset is not inherent to every bare AD8495 chip. Verify the actual amplifier board and reference circuit before relying on temperature results.

## 8.4 Live Temperature Measurements

The application displays:

- Thermocouple 1 temperature
- Thermocouple 2 temperature
- Temperature difference
- Elapsed time
- Sample count

Both channels are plotted continuously.

Temperature is displayed in degrees Celsius.

## 8.5 Temperature CSV Logging

Columns:

```text
timestamp_utc
tc1_volts
tc2_volts
tc1_c
tc2_c
delta_c
tc1_f
tc2_f
```

The DAQ driver retains the measured amplifier voltage as well as the calculated temperature.

This is useful for recalibration and later analysis.

## 8.6 Thermocouple Wiring

For U.S. ANSI color-coded Type K thermocouples:

```text
Yellow = Positive (+)
Red    = Negative (-)
```

The USB-6001 is configured for referenced single-ended (RSE) voltage measurements.

Typical amplifier connections:

| Amplifier | USB-6001 |
|---|---|
| OUT | AI0 or AI1 |
| Signal GND | AI GND |
| VCC | +5 V |
| Supply GND | D GND |

Verify that the amplifier board supports the supplied voltage and that the USB-6001 supply current limit is not exceeded.

### Electrical Safety

The USB-6001 is not an isolated high-voltage measurement system.

Do not connect thermocouples that can electrically contact energized heater surfaces or high-voltage conductors without a suitable isolated measurement arrangement.

For additional wiring and calibration information, see:

[USB-6001 Documentation](usb6001/README.md)

---

# 9. Acquisition and Recording Controls

The graphical application supports individual readings and continuous measurement.

## Measurement Interval

Controls the requested time between acquisitions.

Example:

```text
0.5 seconds
```

Actual acquisition timing depends on instrument response time and software overhead.

## Measurement Count

Controls when continuous acquisition ends.

```text
0 = Unlimited
```

A nonzero value stops acquisition after the specified number of readings or paired acquisition cycles.

## Plot History

Controls how many recent measurements remain visible on the graph.

Example:

```text
300 samples
```

Older graph points are removed from the live display.

They remain in the CSV file if logging is enabled.

## Display Units

Keithley measurements support:

```text
A
nA
pA
```

Changing the display unit does not change the current values recorded in CSV files.

The USB-6001 driver displays temperature in Celsius and saves both Celsius and Fahrenheit.

## CSV Recording

Enable:

**Save measurements to CSV**

Then select an output file.

The GUI can generate a timestamped filename or allow the user to browse for a destination.

Example:

```text
logs/dual_current_20261208_103000.csv
```

When acquisition starts, the application opens the selected file and begins appending measurements.

The graphical backend checks the CSV header before appending and rejects a file with an incompatible column structure.

---

# 10. Advanced Keithley Configuration

The Keithley configuration tab provides direct access to common instrument settings.

The GUI attempts to read current values from the instrument after connection.

## Configurable Settings

The initial GUI provides controls for:

| Category | Settings |
|---|---|
| Current range | Fixed range, autorange, lower and upper autorange limits |
| Integration | NPLC |
| Median filtering | Enable/disable, rank |
| Digital averaging | Enable/disable, count, type |
| Advanced averaging | Enable/disable, noise tolerance |
| Zero functions | Autozero, zero check, zero correct |
| Triggering | Trigger source, count, delay |
| Arm system | Arm source, arm count |
| Display | Display digits |

These settings are accessed through SCPI commands.

Available values and valid command combinations depend on the Keithley 6485 firmware and programming manual.

Not every possible Keithley command has a dedicated GUI control.

The advanced SCPI console provides access to additional supported commands.

## 10.1 Current Range

Current range controls the input measurement range.

A fixed range may help avoid autoranging artifacts during sensitive current measurements.

For nanoamp-scale experiments, a fixed range may be preferable when the expected current is known.

## 10.2 Integration Time

Integration is specified in NPLC, or Number of Power Line Cycles.

At 60 Hz:

| NPLC | Nominal integration time |
|---|---|
| 0.1 | 1.67 ms |
| 1 | 16.67 ms |
| 6 | 100 ms |

Longer integration can improve rejection of line-frequency interference but decreases measurement speed.

Actual reading time includes additional instrument overhead.

## 10.3 Median Filtering

Median filtering can help suppress isolated measurement spikes.

Increasing the median filter rank generally increases the amount of smoothing and may affect response time.

## 10.4 Digital Averaging

Digital averaging can reduce random fluctuations in measured current.

Supported modes include moving and repeating averaging.

Large averaging counts can hide real short-duration current changes.

For plasma and Faraday cup experiments, preserve unfiltered baseline data when studying time-dependent behavior.

## 10.5 Zero Check and Zero Correction

These functions affect instrument offset behavior.

**Zero check should not remain enabled during normal DUT current measurement.**

Zero correction should be performed only using an appropriate procedure for the instrument and measurement setup.

Consult the Keithley operating manual before using zero-correction operations during sensitive experiments.

## 10.6 Trigger Settings

The GUI exposes common trigger and arm settings.

For routine acquisition, the option to prepare immediate triggering is available.

This does not synchronize multiple Keithley instruments to a shared hardware trigger.

---

# 11. Advanced SCPI Console

The desktop application includes a raw SCPI console for Keithley instruments.

This allows advanced users to send supported instrument commands without modifying Python code.

## Query Instrument Identification

```scpi
*IDN?
```

## Query Current Range

```scpi
:SENS:CURR:RANG?
```

## Query Integration Time

```scpi
:SENS:CURR:NPLC?
```

## Set Integration Time

```scpi
:SENS:CURR:NPLC 6
```

## Query Error Queue

```scpi
:SYST:ERR?
```

## Clear Status

```scpi
*CLS
```

## Disable Zero Check

```scpi
:SYST:ZCH OFF
```

The console can target:

- Meter 1
- Meter 2
- Both meters

SCPI configuration operations should be performed while acquisition is stopped.

**Warning:** Raw SCPI commands can change measurement configuration, reset the instrument, or alter triggering behavior. Use the console only when the effects of a command are understood.

Refer to the Keithley 6485 programming manual for the complete supported command set.

---

# 12. CSV File Management

All instrument acquisition modes use append-mode CSV logging.

## File Behavior

| Condition | Behavior |
|---|---|
| File does not exist | Creates a new file |
| File exists but is empty | Writes column headers |
| File already contains measurements | Appends new rows |
| Acquisition is restarted | Continues appending |
| Logging is disabled | No CSV is written |

The GUI validates existing CSV column headers before appending.

The original command-line programs append but do not necessarily validate existing CSV schemas.

For reliable experiment management, use a new file for each test.

## Recommended File Organization

```text
logs/
├── experiment_001/
│   ├── dual_current.csv
│   └── temperatures.csv
│
├── experiment_002/
│   ├── dual_current.csv
│   └── temperatures.csv
│
└── baseline/
    ├── keithley_1.csv
    └── keithley_2.csv
```

Create experiment-specific folders as needed.

## Timestamps

Measurements use UTC timestamps.

Example:

```text
2026-12-08T16:30:00.500+00:00
```

The timestamps are generated by the host computer, not by a shared hardware clock.

Dual Keithley measurements include individual timestamps for both instruments.

## Important Limitations

Do not have multiple programs write to the same CSV file simultaneously.

Do not append data from different instrument types to the same file.

Using a new filename per experiment is recommended even when the file structure is compatible, because different calibration and instrument settings are not automatically documented within the CSV.

---

# 13. Running Multiple Instruments Simultaneously

The GUI currently supports one selected acquisition mode per application instance.

To acquire current and temperature simultaneously, run separate processes using nonoverlapping hardware resources.

For example:

**Process 1**

Dual Keithley current measurements.

**Process 2**

NI USB-6001 temperature measurements.

Each process produces its own CSV file.

The resulting timestamps can be used to correlate the datasets during analysis.

The current software does not implement hardware synchronization between the Keithley instruments and the USB-6001.

Do not open the same COM port or DAQ task from multiple programs simultaneously.

---

# 14. Command-Line Interface

All original command-line programs remain available.

The GUI is an additional interface built on top of the same drivers.

Run the following commands from the `InstrumentScripts` project directory.

## 14.1 Common Commands

| Command | Purpose |
|---|---|
| `read` | One reading |
| `stream` | Repeated readings |
| `plot` | Live Matplotlib graph |
| `--interval` | Requested sampling interval |
| `--count` | Number of measurements |
| `--csv` | CSV output path |
| `--history` | Plot history limit |

Instrument connection options must appear before the command.

Acquisition options generally appear after the command.

---

# 15. Single Keithley CLI

Module:

```text
keithley6485
```

## Identify Instrument

```powershell
py -m keithley6485 --port COM3 id
```

## Single Reading

```powershell
py -m keithley6485 --port COM3 read --prepare-trigger
```

## Continuous Measurements

```powershell
py -m keithley6485 --port COM3 stream --interval 0.5 --unit pA --prepare-trigger
```

## Continuous Measurements with CSV

```powershell
py -m keithley6485 --port COM3 stream --interval 0.5 --csv logs/current.csv --unit pA --prepare-trigger
```

## Live Plot

```powershell
py -m keithley6485 --port COM3 plot --interval 0.5 --unit pA --prepare-trigger
```

## Plot and CSV Simultaneously

```powershell
py -m keithley6485 --port COM3 plot --interval 0.5 --csv logs/current.csv --unit pA --prepare-trigger
```

## Fixed Number of Readings

```powershell
py -m keithley6485 --port COM3 plot --interval 0.5 --count 1000 --csv logs/current.csv --prepare-trigger
```

## Configure Instrument

```powershell
py -m keithley6485 --port COM3 configure --range 2e-8 --nplc 6 --filter on
```

## Query Instrument

```powershell
py -m keithley6485 --port COM3 query "*IDN?"
```

## Send SCPI Command

```powershell
py -m keithley6485 --port COM3 write ":SENS:CURR:NPLC 6"
```

## Error Queue

```powershell
py -m keithley6485 --port COM3 error
```

The `read` command supports `fresh` and `latest` modes.

For normal acquisition, fresh mode is generally recommended.

See [Keithley Documentation](keithley6485/README.md).

---

# 16. Dual Keithley CLI

Module:

```text
keithley6485.dual
```

Requires two independent serial ports.

## Read Both Instruments

```powershell
py -m keithley6485.dual --ports COM3 COM4 read --prepare-trigger
```

## Continuous Acquisition

```powershell
py -m keithley6485.dual --ports COM3 COM4 stream --interval 0.5 --unit pA --prepare-trigger
```

## Stream and Save CSV

```powershell
py -m keithley6485.dual --ports COM3 COM4 stream --interval 0.5 --csv logs/dual_current.csv --unit pA --prepare-trigger
```

## Side-by-Side Plots

```powershell
py -m keithley6485.dual --ports COM3 COM4 plot --interval 0.5 --unit pA --prepare-trigger
```

## Side-by-Side Plots with CSV

```powershell
py -m keithley6485.dual --ports COM3 COM4 plot --interval 0.5 --csv logs/dual_current.csv --unit pA --prepare-trigger
```

## Fixed Acquisition Count

```powershell
py -m keithley6485.dual --ports COM3 COM4 plot --interval 0.5 --count 1000 --csv logs/dual_current.csv --prepare-trigger
```

## Extended Plot History

```powershell
py -m keithley6485.dual --ports COM3 COM4 plot --interval 0.5 --history 1000 --prepare-trigger
```

Dual measurements are collected concurrently using the existing `DualKeithley` backend.

Paired results are written to the same CSV row.

The two measurements are not guaranteed to be simultaneous.

---

# 17. NI USB-6001 CLI

Module:

```text
usb6001
```

## Detect Devices

```powershell
py -m usb6001 devices
```

## Read Both Thermocouples

```powershell
py -m usb6001 read
```

## Continuous Temperature Measurements

```powershell
py -m usb6001 stream --interval 0.5
```

## Stream to CSV

```powershell
py -m usb6001 stream --interval 0.5 --csv logs/temperatures.csv
```

## Live Temperature Plot

```powershell
py -m usb6001 plot --interval 0.5
```

## Plot and CSV

```powershell
py -m usb6001 plot --interval 0.5 --csv logs/temperatures.csv
```

## Select DAQ Device

```powershell
py -m usb6001 --device Dev2 read
```

## Change Analog Channels

```powershell
py -m usb6001 --channels 2 3 read
```

## Set Amplifier Reference

```powershell
py -m usb6001 --reference-volts 1.25 1.25 read
```

## Apply Temperature Corrections

```powershell
py -m usb6001 --offset-c -0.5 0.8 read
```

## Change Sample Averaging

```powershell
py -m usb6001 --samples 50 read
```

## Record a Fixed Number of Readings

```powershell
py -m usb6001 plot --interval 0.5 --count 1000 --csv logs/temperatures.csv
```

See [USB-6001 Documentation](usb6001/README.md).

---

# 18. Python API

The instrument drivers may be imported directly into other Python programs.

This is useful for automation, experiments, and custom analysis software.

## 18.1 Single Keithley

```python
from keithley6485.driver import Keithley6485

with Keithley6485("COM3") as meter:
    meter.prepare_immediate_reading()

    reading = meter.read_current(mode="fresh")

    print("Current (A):", reading.amperes)
    print("Current (pA):", reading.picoamperes)
    print("Timestamp:", reading.timestamp_utc)
```

## 18.2 Dual Keithley

```python
from keithley6485.dual import DualKeithley

with DualKeithley("COM3", "COM4") as meters:
    meters.prepare_immediate_reading()

    m1, m2 = meters.read(mode="fresh")

    print("Keithley 1:", m1.picoamperes, "pA")
    print("Keithley 2:", m2.picoamperes, "pA")

    delta_pa = (m1.amperes - m2.amperes) * 1e12
    print("Difference:", delta_pa, "pA")
```

## 18.3 NI USB-6001

```python
from usb6001 import (
    USB6001Thermocouples,
    SensorCalibration,
)

calibration = SensorCalibration(
    reference_volts=1.25
)

with USB6001Thermocouples(
    device="Dev1",
    calibrations=(calibration, calibration),
) as daq:

    reading = daq.read()

    print("TC1:", reading.tc1_c, "°C")
    print("TC2:", reading.tc2_c, "°C")
    print("Difference:", reading.delta_c, "°C")
```

## 18.4 GUI Hardware Adapter

The graphical application uses:

```python
from instrument_gui_backend import InstrumentSession
```

The adapter exposes common operations for connection management, readings, configuration, and logging.

The underlying classes remain responsible for instrument-specific communication.

---

# 19. Troubleshooting

## GUI Does Not Start

Verify Python:

```powershell
py --version
```

Verify GUI dependencies:

```powershell
py -m pip show PySide6 pyqtgraph
```

If missing:

```powershell
py -m pip install PySide6 pyqtgraph numpy
```

Run the application from PowerShell to inspect startup errors:

```powershell
py instrument_gui.py
```

## Keithley Not Detected

Check:

- Instrument power
- RS-232 cable
- COM port assignment
- Baud rate
- Parity
- Flow control
- VISA backend
- Whether another application has opened the port

Test communication:

```powershell
py -m keithley6485 --port COM3 id
```

## Dual Keithley Connection Fails

Test both instruments independently:

```powershell
py -m keithley6485 --port COM3 id
py -m keithley6485 --port COM4 id
```

Both must communicate successfully.

The dual program cannot use the same COM port twice.

## Keithley Readings Are Noisy

Possible causes:

- Electrical interference
- Current autoranging
- Short integration time
- Inadequate shielding
- Cable leakage
- Cable motion
- Improper grounding
- Environmental pickup

For nanoamp-scale measurements, increasing integration time and selecting an appropriate fixed range may help.

Example configuration:

```powershell
py -m keithley6485 --port COM3 configure --range 2e-8 --nplc 6
```

This example sets a nominal 20 nA range and 6 NPLC integration.

Longer integration and averaging can reduce apparent noise but may also conceal real signal fluctuations.

Investigate the physical noise source before relying on aggressive filtering.

## Keithley Returns Stale Measurements

Use fresh acquisition:

```powershell
py -m keithley6485 --port COM3 read --read-mode fresh --prepare-trigger
```

## Configuration Settings Are Unavailable

Some SCPI settings may not be supported by a particular instrument state or firmware version.

Check the instrument error queue and consult its programming manual.

Do not assume that an unavailable readback means the setting is disabled.

## USB-6001 Not Detected

Verify the device in NI MAX.

Then run:

```powershell
py -m usb6001 devices
```

Ensure NI-DAQmx is installed.

## Incorrect Thermocouple Temperatures

Verify:

- Thermocouple polarity
- Amplifier reference voltage
- Amplifier supply
- Analog ground
- Thermocouple continuity
- Calibration settings

A 1.25 V reference error corresponds to a 250 °C conversion error at 5 mV/°C.

For U.S. Type K thermocouples:

```text
Yellow = Positive
Red    = Negative
```

## No Live Plot

Verify:

- Acquisition has started.
- The instrument is connected.
- Readings are being acquired successfully.
- The requested acquisition interval is reasonable.

For CLI plotting, verify Matplotlib.

For GUI plotting, verify PyQtGraph and PySide6.

## CSV File Is Not Created

Check:

- CSV logging is enabled.
- An output filename has been selected.
- The destination directory is writable.
- The output path is valid.
- The existing file has a compatible schema.

## Acquisition Is Slower Than Requested

The requested interval is not a guaranteed sample rate.

Acquisition timing depends on:

- Instrument integration time
- Digital averaging
- Trigger settings
- Serial communication
- DAQ acquisition overhead
- Operating-system scheduling
- Plotting overhead

A slower instrument may limit the effective rate of a paired dual-Keithley acquisition.

---

# 20. Recommended Laboratory Workflow

For experiments involving two Faraday cups and two thermocouples:

## Step 1 — Prepare Instruments

Connect both Keithley picoammeters and the NI USB-6001.

Verify that each instrument is powered and connected correctly.

## Step 2 — Verify Current Measurements

Use the GUI's Keithley mode.

Choose two meters and select their COM ports.

Connect and review the existing configuration.

Verify:

- Appropriate current range
- Integration time
- Filtering
- Zero-check state
- Trigger configuration

## Step 3 — Record a Baseline

Before activating the experiment, collect baseline current measurements.

This helps identify environmental noise and measurement offsets.

Use a separate CSV file for the baseline.

## Step 4 — Configure Thermocouples

Open the USB-6001 acquisition interface in another process.

Verify:

- AI0 and AI1 assignments
- Amplifier reference voltages
- Temperature offsets
- Reasonable room-temperature readings

## Step 5 — Start Recording

Begin dual-Keithley acquisition.

Begin thermocouple acquisition.

Both processes should record their own CSV files.

## Step 6 — Conduct Experiment

Operate the experiment according to the applicable laboratory safety procedure.

Monitor current and temperature measurements.

Record significant events separately, such as:

- Heater activation
- Heater shutdown
- Thruster discharge initiation
- Changes in operating conditions

## Step 7 — Stop Acquisition

Stop each acquisition process.

Verify that the CSV files were saved correctly.

## Step 8 — Analyze Results

Import the CSV files into:

- Python / pandas
- Microsoft Excel
- MATLAB
- GNU Octave

Use the recorded timestamps to correlate measurements.

Remember that independent instruments are not hardware-synchronized.

---

# 21. Development Architecture

The project separates user interfaces from hardware drivers.

```text
                  InstrumentScripts
                         |
             +-----------+-----------+
             |                       |
        Desktop GUI                  CLI
             |                       |
             +-----------+-----------+
                         |
                 Instrument Drivers
                         |
            +------------+------------+
            |            |            |
        Keithley      Dual         USB-6001
          6485       Keithley        DAQ
            |            |            |
          RS-232      2 × RS-232       USB
```

## Design Principles

### Reusable Drivers

Hardware communication is implemented in reusable Python classes.

User interfaces call these drivers instead of duplicating instrument control.

### Consistent Operations

Where practical, instrument interfaces use:

```text
read
stream
plot
--interval
--count
--csv
--history
```

### Advanced Functionality

Expert instrument controls should remain accessible even when a simplified GUI is provided.

The graphical interface offers common settings and an advanced SCPI console.

### Nonblocking Acquisition

The GUI uses a background acquisition thread to keep instrument communication off the main Qt event loop.

A hardware read may still block its acquisition worker until completion or timeout.

### Data Integrity

CSV output should preserve measured values, timestamps, and raw instrument responses where applicable.

The GUI validates CSV schema compatibility before appending.

---

# 22. Current Limitations

The current implementation has several limitations worth understanding.

1. The GUI supports one selected acquisition mode per application instance.
2. A single GUI instance does not yet display Keithley current and USB-6001 temperature in one combined dashboard.
3. The dual Keithley interface is concurrent but not hardware-synchronized.
4. The DAQ interface currently supports two amplified thermocouple channels.
5. The Keithley settings table exposes common SCPI options, not every possible instrument command.
6. Some advanced settings must be controlled using the SCPI console.
7. Not all instrument settings are readable in every configuration or firmware state.
8. USB-6001 software configuration changes require reconnecting the acquisition task.
9. The software does not guarantee exact hardware sampling intervals.
10. Calibration and electrical safety remain the responsibility of the measurement setup.

The graphical application should be validated against the actual laboratory instruments before being relied upon for consequential experiments.

---

# 23. Future Development

Potential enhancements include:

- Combined current and temperature acquisition
- Four-channel dashboards
- Unified multi-instrument CSV files
- Automatic experiment metadata
- Configuration presets
- Saved instrument profiles
- Event markers on live graphs
- Measurement alarms
- Automatic reconnection
- Exportable experiment reports
- More DAQ analog channels
- Additional instrument drivers
- Hardware-triggered synchronization
- Standalone Windows executable distribution
- User roles or simplified/operator modes

The goal is to preserve a powerful engineering interface while making routine instrument operation accessible to laboratory users without programming experience.

---

# 24. Documentation

Additional documentation:

- [Keithley 6485 Driver](keithley6485/README.md)
- [NI USB-6001 Driver](usb6001/README.md)

These documents provide more detailed information about individual instrument operation and configuration.

For program-specific help:

```powershell
py -m keithley6485 --help
```

```powershell
py -m keithley6485.dual --help
```

```powershell
py -m usb6001 --help
```

---

# 25. License

No license has been specified for this project.

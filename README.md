
# InstrumentScripts

Python-based instrument control, data acquisition, visualization, and logging for laboratory testing.

The project provides reusable instrument drivers and consistent command-line interfaces for collecting measurements, displaying live data, and recording experimental results.

## Supported Instruments

| Instrument | Driver | Measurements | Interface |
|---|---|---|---|
| Keithley 6485 Picoammeter | `keithley6485` | Current (A, nA, pA) | RS-232 / PyVISA |
| NI USB-6001 DAQ | `usb6001` | Two thermocouple temperatures (°C, °F) | USB / NI-DAQmx |

The USB-6001 is configured for two AD8495-based thermocouple amplifier boards connected to analog inputs AI0 and AI1.

### Features

- Reusable Python instrument drivers
- Single-measurement acquisition
- Continuous live measurement streaming
- Real-time Matplotlib plotting
- Simultaneous plotting and CSV logging
- Configurable measurement intervals
- Automatic timestamping
- Configurable acquisition duration
- Device discovery and connection diagnostics
- Thermocouple calibration and voltage scaling
- Keithley SCPI commands and instrument configuration
- Independent instrument operation

Both drivers follow the same basic command structure:

```text
python -m <instrument> [connection options] <command> [command options]
```

Common commands:

| Command | Description |
|---|---|
| `read` | Acquire one measurement |
| `stream` | Continuously display measurements |
| `plot` | Display a live graph |
| `--interval` | Set requested measurement interval in seconds |
| `--count` | Stop after a specified number of measurements |
| `--csv` | Save measurements to a CSV file |
| `--history` | Set maximum number of points displayed on a graph |

Instrument-specific options remain available.

---

# 1. Project Structure

```text
InstrumentScripts/
│
├── keithley6485/
│   ├── __init__.py
│   ├── __main__.py
│   ├── arguments.py
│   └── driver.py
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
├── logs/                 # Created automatically when logging
│
├── requirements.txt
├── README.md
├── .gitignore
├── .gitattributes
└── .editorconfig
```

### Directory Descriptions

**`keithley6485/`**

Contains the Keithley 6485 SCPI driver and command-line interface. Communicates with the instrument through RS-232 using PyVISA.

**`usb6001/`**

Contains the NI USB-6001 acquisition driver and command-line interface. Reads two amplified thermocouple signals and converts the measured voltages to temperature.

**`examples/`**

Contains standalone examples demonstrating instrument connections, measurement acquisition, and plotting.

**`logs/`**

Recommended location for experimental CSV files. The CLI automatically creates the directory when needed.

---

# 2. Installation

## Requirements

- Python 3.10 or newer recommended
- Windows 10/11 for the documented NI-DAQmx installation workflow
- NI-DAQmx driver for USB-6001 communication
- USB or RS-232 connections to the respective instruments

### Python Dependencies

The project uses:

| Package | Purpose |
|---|---|
| `pyvisa` | Instrument communication |
| `pyvisa-py` | Python VISA backend |
| `pyserial` | Serial communication |
| `nidaqmx` | NI DAQ hardware interface |
| `matplotlib` | Real-time plotting |

Install all dependencies from the project root:

```powershell
py -m pip install -r requirements.txt
```

If using a virtual environment:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

### NI USB-6001 Driver Installation

The USB-6001 requires the system-level **NI-DAQmx** driver.

1. Install NI-DAQmx from National Instruments.
2. Connect the USB-6001.
3. Open NI Measurement & Automation Explorer (NI MAX).
4. Confirm the USB-6001 is detected.
5. Identify its assigned device name, typically `Dev1`.
6. Run the device's self-test in NI MAX.

The Python `nidaqmx` package alone is not sufficient without the NI-DAQmx system driver.

Official download:

https://www.ni.com/en/support/downloads/drivers/download.ni-daq-mx.html

### Keithley Communication

The Keithley 6485 communicates through RS-232.

Verify the instrument's serial settings match the software configuration.

Default Python configuration:

| Setting | Value |
|---|---|
| Port | COM4 |
| Baud rate | 9600 |
| Data bits | 8 |
| Parity | None |
| Stop bits | 1 |
| Flow control | None |
| Timeout | 10 seconds |
| VISA backend | `@py` |

The serial port is configurable. The actual port assigned by Windows may differ.

---

# 3. Quick Start

These examples assume:

- Keithley 6485 connected to COM4
- NI USB-6001 configured as Dev1
- Thermocouples connected to AI0 and AI1
- Thermocouple amplifiers configured with a 1.25 V reference

Run commands from the root `InstrumentScripts` directory.

## Keithley 6485

Check communication:

```powershell
py -m keithley6485 --port COM4 id
```

Read current once:

```powershell
py -m keithley6485 --port COM4 read --prepare-trigger
```

Stream current readings:

```powershell
py -m keithley6485 --port COM4 stream --interval 0.5 --unit pA --prepare-trigger
```

Plot current and save CSV:

```powershell
py -m keithley6485 --port COM4 plot --interval 0.5 --csv logs/keithley.csv --unit pA --prepare-trigger
```

## NI USB-6001

List detected devices:

```powershell
py -m usb6001 devices
```

Read both thermocouples:

```powershell
py -m usb6001 read
```

Stream temperatures:

```powershell
py -m usb6001 stream --interval 0.5
```

Plot temperatures and save CSV:

```powershell
py -m usb6001 plot --interval 0.5 --csv logs/temperatures.csv
```

**Important:** The USB-6001 code currently defaults to a 1.25 V reference. Verify that your amplifier hardware actually uses this reference before relying on its temperatures.

---

# 4. Keithley 6485 Picoammeter

## Overview

The Keithley 6485 is a sensitive picoammeter used for low-current measurements.

The Python driver supports:

- RS-232 communication
- SCPI command execution
- Current measurements in amperes
- Automatic conversion to nA and pA
- Trigger configuration
- Measurement range configuration
- Integration time configuration
- Digital filtering
- Live visualization
- CSV data logging

## 4.1 Detecting the Instrument

List available VISA resources:

```powershell
py -m keithley6485 ports
```

Identify the instrument:

```powershell
py -m keithley6485 --port COM4 id
```

The identification query uses the SCPI command:

```text
*IDN?
```

## 4.2 Single Current Measurement

```powershell
py -m keithley6485 --port COM4 read --prepare-trigger
```

Example output:

```text
2.310000000e-10 A | 231.000 pA
```

The `--prepare-trigger` option configures the instrument for immediate, single-reading acquisition.

This is useful when the instrument has been left in a different trigger configuration.

## 4.3 Continuous Current Measurements

```powershell
py -m keithley6485 --port COM4 stream --interval 0.5 --unit pA --prepare-trigger
```

The program continuously prints current measurements.

Example:

```text
2026-12-07T16:00:00.500+00:00 | 231.000000 pA
2026-12-07T16:00:01.000+00:00 | 245.000000 pA
2026-12-07T16:00:01.500+00:00 | 237.000000 pA
```

These are illustrative values.

Available display units:

```text
A
nA
pA
```

Example using nanoamperes:

```powershell
py -m keithley6485 --port COM4 stream --interval 1 --unit nA --prepare-trigger
```

## 4.4 Real-Time Current Plotting

```powershell
py -m keithley6485 --port COM4 plot --interval 0.5 --unit pA --prepare-trigger
```

This opens a Matplotlib window.

The plot displays:

- Time on the horizontal axis
- Current on the vertical axis
- Continuously updated measurements
- Automatic axis scaling
- A current measurement readout

The default graph retains the most recent 300 measurements.

To retain 1,000 points:

```powershell
py -m keithley6485 --port COM4 plot --interval 0.5 --history 1000 --unit pA --prepare-trigger
```

The history setting limits the number of displayed graph points, not the number of CSV records.

## 4.5 CSV Logging

Save current measurements without plotting:

```powershell
py -m keithley6485 --port COM4 stream --interval 0.5 --csv logs/current.csv --unit pA --prepare-trigger
```

Plot and save simultaneously:

```powershell
py -m keithley6485 --port COM4 plot --interval 0.5 --csv logs/current.csv --unit pA --prepare-trigger
```

CSV fields:

```text
timestamp_utc,amperes,raw
```

Example:

```csv
timestamp_utc,amperes,raw
2026-12-07T16:00:00.500+00:00,2.31e-10,2.31E-10A
2026-12-07T16:00:01.000+00:00,2.45e-10,2.45E-10A
```

The raw response is instrument-dependent.

Current is always stored in amperes, regardless of the selected display unit.

For example:

```text
250 pA = 2.50e-10 A
```

## 4.6 Finite Acquisition

Record exactly 500 readings:

```powershell
py -m keithley6485 --port COM4 plot --interval 0.5 --count 500 --csv logs/test.csv --prepare-trigger
```

With a 0.5-second requested interval, this is approximately a 250-second acquisition.

Actual duration depends on instrument response time, integration settings, and software overhead.

## 4.7 Measurement Modes

The Keithley driver supports two acquisition modes:

### Fresh

```text
--read-mode fresh
```

Uses the SCPI command:

```text
:READ?
```

Requests a new measurement.

This is the default and recommended mode for normal data collection.

### Latest

```text
--read-mode latest
```

Uses:

```text
:SENS:DATA?
```

Retrieves the latest available measurement.

**Warning:** The latest value may be stale if the instrument is not acquiring new measurements.

## 4.8 Instrument Configuration

Configure current measurement settings:

```powershell
py -m keithley6485 --port COM4 configure --nplc 1 --filter on
```

Set the measurement range:

```powershell
py -m keithley6485 --port COM4 configure --range 2e-9
```

NPLC controls the integration interval as a multiple of the power-line period.

Increasing NPLC generally reduces measurement noise but increases acquisition time.

## 4.9 SCPI Commands

Query the instrument:

```powershell
py -m keithley6485 --port COM4 query "*IDN?"
```

Send a command:

```powershell
py -m keithley6485 --port COM4 write "*CLS"
```

Read the error queue:

```powershell
py -m keithley6485 --port COM4 error
```

Clear status:

```powershell
py -m keithley6485 --port COM4 clear
```

Reset the instrument:

```powershell
py -m keithley6485 --port COM4 reset
```

**Caution:** A reset changes instrument configuration. Confirm appropriate measurement settings before resuming acquisition.

---

# 5. NI USB-6001 Thermocouple Acquisition

## Overview

The NI USB-6001 provides analog voltage acquisition.

This project uses two analog input channels to read amplified Type K thermocouple signals.

The thermocouples are connected through AD8495-based amplifier boards.

**The USB-6001 cannot directly measure a raw thermocouple with the software in this project.** The amplifiers provide signal conditioning and cold-junction compensation.

## 5.1 Hardware Connections

Default channel assignments:

| Sensor | USB-6001 Input |
|---|---|
| Thermocouple 1 | AI0 |
| Thermocouple 2 | AI1 |

For each amplifier:

| Amplifier Signal | USB-6001 Terminal |
|---|---|
| OUT | AI0 or AI1 |
| Signal GND | AI GND |
| VCC | +5 V |
| Supply GND | D GND |

The +5 V connection assumes the amplifier board supports 5 V operation and the combined load is within the USB-6001 output's current limit.

The analog input channels operate in referenced single-ended (RSE) mode.

### Type K Thermocouple Polarity

For U.S. ANSI color-coded Type K thermocouples:

| Wire Color | Polarity |
|---|---|
| Yellow | Positive (+) |
| Red | Negative (-) |

Reversing these connections can cause the indicated temperature to decrease when the thermocouple is heated.

Always verify terminal labels and the actual thermocouple type.

### Electrical Safety

The USB-6001 is a nonisolated DAQ.

Do not connect thermocouples attached to energized conductors or unsafe heater surfaces without a properly rated isolated measurement arrangement.

A grounded thermocouple junction can establish an unintended electrical connection between the test article and the DAQ/computer.

---

# 6. Temperature Conversion and Calibration

## 6.1 AD8495 Output Conversion

The nominal AD8495 relationship is:

```text
Vout = Vref + (0.005 V/°C × Temperature)
```

Solving for temperature:

```text
Temperature (°C) = (Vout - Vref) / 0.005
```

The driver also supports an additional calibration correction:

```text
Temperature (°C) =
    (Vout - Vref) / volts_per_celsius
    + temperature_offset_c
```

For the current setup, the intended amplifier reference is:

```text
Vref = 1.25 V
```

This corresponds to a breakout configuration with a 1.25 V reference. It is not an inherent offset of every bare AD8495 IC.

## 6.2 Default Calibration

The current USB-6001 CLI defaults to:

```text
Reference voltage:       1.25 V per channel
Sensitivity:             0.005 V/°C
Temperature correction:  0 °C
```

For example, a measured output of 1.35855 V corresponds to:

```text
T = (1.35855 - 1.25) / 0.005

T = 21.71 °C
```

### Changing the Reference Voltage

Use an explicit reference value when required:

```powershell
py -m usb6001 --reference-volts 1.25 1.25 read
```

For boards with their reference genuinely tied to 0 V:

```powershell
py -m usb6001 --reference-volts 0 0 read
```

Do not change the reference merely to force a plausible room-temperature reading. Verify the hardware reference and calibration.

## 6.3 Calibration Offsets

Apply independent temperature correction values:

```powershell
py -m usb6001 --offset-c -0.5 0.8 read
```

This subtracts 0.5 °C from TC1 and adds 0.8 °C to TC2 after voltage-to-temperature conversion.

These offsets should be established using a known temperature reference.

### Changing Sensitivity

```powershell
py -m usb6001 --slope 0.005 0.005 read
```

The slope arguments specify volts per degree Celsius.

---

# 7. USB-6001 Usage

## 7.1 Device Discovery

```powershell
py -m usb6001 devices
```

Example result:

```text
Dev1
```

If NI MAX reports the device as Dev2:

```powershell
py -m usb6001 --device Dev2 read
```

**Note:** USB-6001 connection and calibration flags must appear before the command (`read`, `stream`, or `plot`).

## 7.2 Read Both Thermocouples

```powershell
py -m usb6001 read
```

Example output:

```text
TC1: 24.80 °C (76.64 °F) [1.37400 V]
TC2: 25.20 °C (77.36 °F) [1.37600 V]
Δ(TC1−TC2): -0.40 °C
```

Illustrative values using a 1.25 V reference.

## 7.3 Continuous Temperature Readings

```powershell
py -m usb6001 stream --interval 0.5
```

Prints new temperature readings at the requested interval.

## 7.4 Live Temperature Plot

```powershell
py -m usb6001 plot --interval 0.5
```

The graph displays both thermocouples with temperature in Celsius against elapsed time.

## 7.5 Plot and Record CSV

```powershell
py -m usb6001 plot --interval 0.5 --csv logs/temperatures.csv
```

This command:

1. Connects to the NI USB-6001.
2. Reads AI0 and AI1.
3. Converts amplifier voltage into temperature.
4. Prints the results to the terminal.
5. Updates the live graph.
6. Appends measurements to the CSV file.

## 7.6 CSV Format

USB-6001 CSV fields:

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

Example:

```csv
timestamp_utc,tc1_volts,tc2_volts,tc1_c,tc2_c,delta_c,tc1_f,tc2_f
2026-12-07T16:00:00.500+00:00,1.374,1.376,24.8,25.2,-0.4,76.64,77.36
```

The temperature difference is:

```text
delta_c = TC1 - TC2
```

## 7.7 Change Analog Input Channels

The default inputs are AI0 and AI1.

To swap them:

```powershell
py -m usb6001 --channels 1 0 read
```

To use AI2 and AI3:

```powershell
py -m usb6001 --channels 2 3 read
```

The current software reads exactly two analog channels.

## 7.8 Average Multiple Samples

```powershell
py -m usb6001 --samples 50 read
```

This averages 50 voltage samples per channel for each displayed reading.

The default is 10 samples per channel.

Averaging can reduce random noise, but it does not eliminate calibration errors or electrical interference.

## 7.9 Finite Temperature Acquisition

Record 1,200 measurements:

```powershell
py -m usb6001 plot --interval 0.5 --count 1200 --csv logs/thermal_test.csv
```

## 7.10 Plot History

Display the most recent 1,000 readings:

```powershell
py -m usb6001 plot --interval 0.5 --history 1000
```

CSV logging, when enabled, retains every acquired measurement regardless of plot history.

---

# 8. Running Both Instruments

Both instruments can be operated independently.

Open two PowerShell terminals in the project root.

### Terminal 1 — Keithley Current

```powershell
py -m keithley6485 --port COM4 plot --interval 0.5 --csv logs/current.csv --unit pA --prepare-trigger
```

### Terminal 2 — Thermocouple Temperatures

```powershell
py -m usb6001 plot --interval 0.5 --csv logs/temperatures.csv
```

This produces:

```text
logs/
├── current.csv
└── temperatures.csv
```

Both files contain UTC timestamps.

These timestamps can be used to correlate current measurements with thermocouple temperatures during subsequent analysis.

### Important Timing Limitation

The instruments currently operate in independent acquisition processes.

They are not synchronized using a shared hardware trigger or clock.

Timestamps are generated by the host computer, and acquisition latency can differ between instruments.

This arrangement is suitable for many slow thermal experiments but should not be assumed to provide precise hardware synchronization.

---

# 9. CSV Logging Behavior

Both instrument CLIs use the same general logging convention.

### File Creation

The output directory is created automatically if it does not exist.

Example:

```powershell
py -m usb6001 stream --csv logs/test1.csv
```

### Appending Data

CSV files are opened in append mode.

If the file already exists, new measurements are added to the end.

A header row is written only when the file is new or empty.

**Recommendation:** Use a unique filename for each experiment.

For example:

```text
logs/
├── test_001_current.csv
├── test_001_temperature.csv
├── test_002_current.csv
└── test_002_temperature.csv
```

Do not append incompatible instrument data or different calibration configurations to the same CSV file.

### Timestamps

Measurements use UTC timestamps in ISO 8601 format.

Example:

```text
2026-12-07T16:00:00.500+00:00
```

Timestamps are produced when readings are processed by the respective Python drivers.

They are not hardware-generated sample timestamps.

---

# 10. Python API

The drivers can be used directly in other Python applications.

This allows integration with automation scripts, test sequences, and future instrument-control interfaces.

## 10.1 Keithley 6485 API

```python
from keithley6485.driver import Keithley6485

with Keithley6485("COM4") as meter:
    print(meter.identify())

    meter.prepare_immediate_reading()

    measurement = meter.read_current()

    print("Current (A):", measurement.amperes)
    print("Current (pA):", measurement.picoamperes)
    print("Timestamp:", measurement.timestamp_utc)
```

The measurement object provides:

```text
measurement.timestamp_utc
measurement.amperes
measurement.nanoamperes
measurement.picoamperes
measurement.raw
```

The driver also exposes methods for SCPI communication, configuration, and streaming.

## 10.2 USB-6001 API

```python
from usb6001 import (
    USB6001Thermocouples,
    SensorCalibration
)

cal = SensorCalibration(reference_volts=1.25)

with USB6001Thermocouples(
    device="Dev1",
    calibrations=(cal, cal)
) as daq:

    measurement = daq.read()

    print("TC1:", measurement.tc1_c, "°C")
    print("TC2:", measurement.tc2_c, "°C")
    print("Difference:", measurement.delta_c, "°C")
```

The measurement object provides:

```text
measurement.timestamp_utc
measurement.tc1_volts
measurement.tc2_volts
measurement.tc1_c
measurement.tc2_c
measurement.delta_c
measurement.tc1_f
measurement.tc2_f
```

The driver uses a context manager to open and close the DAQ task safely.

---

# 11. Existing Examples

## Keithley Basic Measurement

File:

```text
examples/basic_measurement.py
```

Run:

```powershell
py -m examples.basic_measurement --help
```

Displays available options for the standalone basic measurement example.

## Keithley Live Plot

File:

```text
examples/live_plot.py
```

Run:

```powershell
py -m examples.live_plot --port COM4 --interval 0.5 --prepare-trigger
```

This is the original standalone plotting example.

**For new experiments, prefer the unified CLI:**

```powershell
py -m keithley6485 --port COM4 plot --interval 0.5 --csv logs/current.csv --prepare-trigger
```

The unified command supports plotting and CSV logging in the same process.

## Keithley Connection Testing

File:

```text
examples/test_connection.py
```

Run:

```powershell
py -m examples.test_connection --help
```

Use the reported options to diagnose the serial instrument connection.

## USB-6001 Basic Example

File:

```text
examples/usb6001_basic.py
```

Run:

```powershell
py -m examples.usb6001_basic
```

Demonstrates the Python API for retrieving both thermocouple readings.

Note that the standalone example may require its reference voltage configuration to be updated to match your actual breakout.

---

# 12. Troubleshooting

## 12.1 Keithley Not Responding

Symptoms:

```text
Timeout expired
```

or the instrument does not respond to identification requests.

Check:

1. The correct COM port is selected.
2. The RS-232 cable is connected.
3. Serial settings match the instrument.
4. No other application has the port open.
5. The instrument is powered on.
6. The configured read/write terminators are correct.

Try:

```powershell
py -m keithley6485 ports
```

Then:

```powershell
py -m keithley6485 --port COM4 id
```

## 12.2 Keithley Readings Do Not Update

Verify trigger configuration:

```powershell
py -m keithley6485 --port COM4 read --prepare-trigger
```

Use fresh acquisition rather than the latest cached reading:

```powershell
py -m keithley6485 --port COM4 stream --read-mode fresh --prepare-trigger
```

## 12.3 USB-6001 Not Detected

Run:

```powershell
py -m usb6001 devices
```

Check:

- USB connection
- NI-DAQmx installation
- NI MAX device detection
- Device identifier (`Dev1`, `Dev2`, etc.)
- Whether another application is reserving the device

## 12.4 Incorrect Thermocouple Temperatures

If both thermocouples report approximately 270 °C in a room-temperature office, the reference voltage may be incorrectly configured.

For an AD8495 breakout with a 1.25 V reference:

```powershell
py -m usb6001 --reference-volts 1.25 1.25 read
```

A 1.25 V reference error translates to a 250 °C error with 5 mV/°C sensitivity.

Also verify:

- Thermocouple polarity
- Amplifier power supply
- Analog signal ground
- Reference voltage
- Thermocouple continuity
- Cold-junction thermal conditions
- Calibration against a known temperature

## 12.5 Temperature Drops When Heater Turns On

Check Type K thermocouple polarity.

ANSI Type K wiring convention:

```text
Yellow = Positive
Red    = Negative
```

If the leads are reversed, the indicated temperature may decrease as the actual temperature increases.

Correct wiring only after de-energizing the heater and ensuring the connections are safe to handle.

Also investigate electrical interference, ground loops, and amplifier saturation if polarity is correct.

## 12.6 Plot Window Does Not Appear

Ensure Matplotlib is installed:

```powershell
py -m pip install matplotlib
```

Verify that Python is running in an environment with a supported graphical display backend.

## 12.7 CSV File Is Missing

Check that the `--csv` argument was supplied.

Example:

```powershell
py -m usb6001 plot --csv logs/test.csv
```

The file path is relative to the working directory where the command is executed.

## 12.8 Measurements Are Slower Than Requested

The `--interval` argument specifies a requested acquisition interval, not a guaranteed hardware sampling rate.

Measurement speed may be limited by:

- Instrument integration time
- Keithley serial communication
- Digital filtering
- NI-DAQmx acquisition overhead
- USB communication
- Plot rendering
- Operating-system scheduling

The USB-6001 software reads multiple voltage samples per channel for each reported temperature.

The Keithley may require more than the requested interval to complete a fresh measurement.

---

# 13. Recommended Experimental Workflow

For a thermal experiment involving a heated test article and current measurement:

### Step 1 — Verify Both Instruments

```powershell
py -m keithley6485 --port COM4 id
py -m usb6001 devices
```

### Step 2 — Confirm Initial Measurements

```powershell
py -m keithley6485 --port COM4 read --prepare-trigger
py -m usb6001 read
```

Verify that the thermocouples report reasonable temperatures and the Keithley reports an appropriate baseline current.

### Step 3 — Start Temperature Acquisition

```powershell
py -m usb6001 plot --interval 0.5 --csv logs/experiment_001_temperature.csv
```

### Step 4 — Start Current Acquisition

In another terminal:

```powershell
py -m keithley6485 --port COM4 plot --interval 0.5 --csv logs/experiment_001_current.csv --unit pA --prepare-trigger
```

### Step 5 — Perform the Experiment

With the measurement system operating safely, conduct the experiment and observe both plots.

Record important events separately if needed, such as heater activation, heater shutdown, or changes in test conditions.

### Step 6 — Stop Acquisition

Close the graph windows or press Ctrl+C.

The recorded CSV files remain available for analysis.

### Step 7 — Analyze Results

The CSV files can be imported into:

- Python / pandas
- Microsoft Excel
- MATLAB
- GNU Octave
- Other data-analysis tools

Use timestamps to correlate measurements.

---

# 14. Development and Future Expansion

The project is organized around independent instrument drivers so additional laboratory equipment can be integrated.

Potential extensions include:

- Combined Keithley and thermocouple acquisition
- Unified multi-instrument CSV logging
- Shared experiment timestamps
- Automatic experiment metadata
- Additional USB-6001 analog channels
- Configurable measurement dashboards
- Instrument connection recovery
- Alarm thresholds
- Automated test sequences
- Data export and post-processing
- Hardware-triggered acquisition where supported

New instrument drivers should follow the established interface:

```text
read
stream
plot
--interval
--count
--csv
--history
```

Instrument-specific functions should remain available without unnecessarily changing common command behavior.

---

# 15. Command Reference

## Keithley 6485

```powershell
# Detect VISA resources
py -m keithley6485 ports

# Identify
py -m keithley6485 --port COM4 id

# Single reading
py -m keithley6485 --port COM4 read --prepare-trigger

# Stream
py -m keithley6485 --port COM4 stream --interval 0.5 --unit pA --prepare-trigger

# Stream + CSV
py -m keithley6485 --port COM4 stream --interval 0.5 --csv logs/current.csv --prepare-trigger

# Live plot
py -m keithley6485 --port COM4 plot --interval 0.5 --prepare-trigger

# Live plot + CSV
py -m keithley6485 --port COM4 plot --interval 0.5 --csv logs/current.csv --prepare-trigger

# Fixed number of measurements
py -m keithley6485 --port COM4 plot --interval 0.5 --count 500 --csv logs/current.csv --prepare-trigger

# SCPI query
py -m keithley6485 --port COM4 query "*IDN?"

# Instrument errors
py -m keithley6485 --port COM4 error

# Set integration time
py -m keithley6485 --port COM4 configure --nplc 1
```

## NI USB-6001

```powershell
# Detect devices
py -m usb6001 devices

# Single reading
py -m usb6001 read

# Stream
py -m usb6001 stream --interval 0.5

# Stream + CSV
py -m usb6001 stream --interval 0.5 --csv logs/temperatures.csv

# Live plot
py -m usb6001 plot --interval 0.5

# Live plot + CSV
py -m usb6001 plot --interval 0.5 --csv logs/temperatures.csv

# Fixed number of measurements
py -m usb6001 plot --interval 0.5 --count 500 --csv logs/temperatures.csv

# Different device
py -m usb6001 --device Dev2 read

# Different channels
py -m usb6001 --channels 2 3 read

# Explicit amplifier reference
py -m usb6001 --reference-volts 1.25 1.25 read

# Calibration offsets
py -m usb6001 --offset-c -0.5 0.8 read

# Sample averaging
py -m usb6001 --samples 50 read
```

---

# 16. Notes

- All saved measurement timestamps use UTC.
- CSV logging appends to existing files.
- Real-time plots automatically rescale as measurements change.
- Graph history limits do not limit CSV logging.
- Measurement intervals are requested, not guaranteed.
- The NI USB-6001 is nonisolated.
- Thermocouple voltage references must be verified against the actual amplifier hardware.
- Keithley fresh acquisition may be limited by integration time and serial communication.
- Independent instruments are not hardware synchronized.
- Sensor calibration and electrical safety should be verified before every consequential experiment.

---

## License

No license has been specified for this project.

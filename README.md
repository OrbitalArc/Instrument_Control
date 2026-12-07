
# InstrumentScripts

Python-based laboratory instrumentation software for controlling, monitoring, plotting, and logging measurements from multiple instruments.

The project provides reusable hardware drivers, consistent command-line interfaces, real-time data visualization, and CSV logging for experimental testing.

## Supported Instruments

| Instrument | Module | Interface | Measurements |
|---|---|---|---|
| Keithley 6485 | `keithley6485` | RS-232 / PyVISA | Current |
| Two Keithley 6485s | `keithley6485.dual` | Two independent RS-232 ports | Two currents and their difference |
| NI USB-6001 | `usb6001` | USB / NI-DAQmx | Two amplified thermocouple temperatures |

### Features

- Single and dual-instrument acquisition
- Reusable Python hardware drivers
- Real-time terminal measurements
- Live Matplotlib plots
- Side-by-side current plots for dual Keithleys
- Simultaneous plotting and CSV logging
- Configurable acquisition intervals
- Configurable sample counts and plot history
- Automatic UTC timestamps
- Independent instrument identification
- Configurable thermocouple calibration
- SCPI instrument control
- Automatic resource cleanup
- Append-mode CSV logging

---

# 1. Project Structure

```text
InstrumentScripts/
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
├── requirements.txt
└── README.md
```

The `logs/` directory is created automatically when needed.

### Package Descriptions

**`keithley6485/`**

Provides individual Keithley 6485 control and dual-instrument acquisition using separate serial connections.

**`usb6001/`**

Provides analog voltage acquisition and temperature conversion for two AD8495-based thermocouple amplifiers.

**`examples/`**

Contains examples demonstrating instrument connections, acquisition, and plotting.

---

# 2. Installation

## Requirements

- Python 3.10 or newer recommended
- Windows 10/11 for the documented NI-DAQmx workflow
- Keithley 6485 RS-232 connections
- NI-DAQmx installed for USB-6001 support

Install Python dependencies from the project root:

```powershell
py -m pip install -r requirements.txt
```

Required packages include:

- `pyvisa`
- `pyvisa-py`
- `pyserial`
- `matplotlib`
- `nidaqmx`

## NI-DAQmx

The NI USB-6001 requires the NI-DAQmx system driver.

Download it from:

https://www.ni.com/en/support/downloads/drivers/download.ni-daq-mx.html

Verify the device in NI Measurement & Automation Explorer (NI MAX).

Its device name will typically be `Dev1`.

## Keithley RS-232

Each Keithley must have its own serial port.

Example:

```text
Keithley 1 -> COM4
Keithley 2 -> COM5
```

Default serial settings:

| Parameter | Default |
|---|---|
| Baud rate | 9600 |
| Data bits | 8 |
| Parity | None |
| Stop bits | 1 |
| Flow control | None |
| Timeout | 10000 ms |
| VISA backend | @py |

Verify that the physical instruments have matching settings.

---

# 3. Command Conventions

All interfaces support:

| Command | Purpose |
|---|---|
| `read` | Acquire one measurement or paired reading |
| `stream` | Continuously display readings |
| `plot` | Continuously plot measurements |
| `--interval` | Requested acquisition interval |
| `--count` | Maximum measurements; 0 = unlimited |
| `--csv` | Save measurements to CSV |
| `--history` | Maximum points displayed on live graphs |

### Single Keithley

```powershell
py -m keithley6485 --port COM4 <command> [options]
```

### Dual Keithley

```powershell
py -m keithley6485.dual --ports COM4 COM5 <command> [options]
```

### USB-6001

```powershell
py -m usb6001 <command> [options]
```

Device and connection arguments must appear before the command.

---

# 4. Quick Start

## Single Keithley 6485

Read current:

```powershell
py -m keithley6485 --port COM4 read --prepare-trigger
```

Plot and save CSV:

```powershell
py -m keithley6485 --port COM4 plot --interval 0.5 --csv logs/current.csv --unit pA --prepare-trigger
```

## Dual Keithley 6485

Read both instruments:

```powershell
py -m keithley6485.dual --ports COM4 COM5 read --prepare-trigger
```

Plot both currents side by side and save one CSV:

```powershell
py -m keithley6485.dual --ports COM4 COM5 plot --interval 0.5 --csv logs/dual_current.csv --unit pA --prepare-trigger
```

The dual mode:

1. Opens both instruments.
2. Queries each instrument using a separate thread.
3. Retrieves both measurements.
4. Calculates the difference between their currents.
5. Updates two independent plots.
6. Writes both readings to one CSV row.

The instruments are queried concurrently but are not hardware-synchronized.

## NI USB-6001

Detect devices:

```powershell
py -m usb6001 devices
```

Read both thermocouples:

```powershell
py -m usb6001 read
```

Plot and log temperatures:

```powershell
py -m usb6001 plot --interval 0.5 --csv logs/temperatures.csv
```

---

# 5. Single Keithley Acquisition

## Streaming

```powershell
py -m keithley6485 --port COM4 stream --interval 0.5 --unit pA --prepare-trigger
```

## Plotting

```powershell
py -m keithley6485 --port COM4 plot --interval 0.5 --unit pA --prepare-trigger
```

## Plotting and CSV

```powershell
py -m keithley6485 --port COM4 plot --interval 0.5 --csv logs/current.csv --unit pA --prepare-trigger
```

## Fixed Sample Count

```powershell
py -m keithley6485 --port COM4 plot --interval 0.5 --count 1000 --csv logs/current.csv --prepare-trigger
```

Available current display units:

- `A`
- `nA`
- `pA`

CSV measurements are always stored in amperes.

For additional commands, SCPI configuration, and Python API examples, see [Keithley documentation](keithley6485/README.md).

---

# 6. Dual Keithley Acquisition

The `keithley6485.dual` module supports two Keithley 6485 picoammeters on different serial ports.

No modifications to the underlying single-instrument driver are required.

## Read Both Instruments

```powershell
py -m keithley6485.dual --ports COM4 COM5 read --prepare-trigger
```

## Stream Both Instruments

```powershell
py -m keithley6485.dual --ports COM4 COM5 stream --interval 0.5 --unit pA --prepare-trigger
```

## Stream to CSV

```powershell
py -m keithley6485.dual --ports COM4 COM5 stream --interval 0.5 --csv logs/dual_current.csv --prepare-trigger
```

## Plot Side by Side

```powershell
py -m keithley6485.dual --ports COM4 COM5 plot --interval 0.5 --unit pA --prepare-trigger
```

## Plot and Save CSV

```powershell
py -m keithley6485.dual --ports COM4 COM5 plot --interval 0.5 --csv logs/dual_current.csv --unit pA --prepare-trigger
```

The plot window contains:

- Left: Keithley 1 current
- Right: Keithley 2 current

Each plot has its own Y-axis scaling.

## Fixed Sample Count

```powershell
py -m keithley6485.dual --ports COM4 COM5 plot --interval 0.5 --count 1000 --csv logs/dual_current.csv --prepare-trigger
```

`--count` represents the number of paired acquisition cycles, not the total number of individual instrument readings.

## CSV Columns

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

The current difference is:

```text
delta_amperes = keithley1_amperes - keithley2_amperes
```

Every complete acquisition cycle generates one CSV row.

Each instrument retains its own UTC timestamp.

The elapsed time is recorded after both instrument reads complete.

## Timing

The dual module uses a `ThreadPoolExecutor` with two workers.

Both instrument queries are submitted concurrently.

This avoids the unnecessary delay of sequentially querying the two instruments.

However:

- Both instruments have independent integration times.
- Measurements are not guaranteed to occur simultaneously.
- The shared elapsed time represents completion of the paired read.
- Each current measurement includes its own UTC timestamp.

The setup is suitable for comparing relatively slowly changing signals.

For precise synchronization, a hardware-triggered acquisition arrangement would be required.

---

# 7. USB-6001 Thermocouples

The USB-6001 acquires two amplified thermocouple signals using analog input channels AI0 and AI1.

Default configuration:

| Parameter | Value |
|---|---|
| TC1 input | AI0 |
| TC2 input | AI1 |
| Input mode | RSE |
| Amplifier sensitivity | 5 mV/°C |
| Configured amplifier reference | 1.25 V |
| Samples averaged per reading | 10 |

The current configuration assumes an AD8495 breakout with a 1.25 V reference.

Verify the actual amplifier hardware before relying on temperature values.

## Temperature Conversion

```text
Temperature (°C) =
    (Measured Voltage - Reference Voltage)
    / 0.005
```

A calibration correction may also be applied.

## Stream

```powershell
py -m usb6001 stream --interval 0.5
```

## Plot and CSV

```powershell
py -m usb6001 plot --interval 0.5 --csv logs/temperatures.csv
```

## Calibration

```powershell
py -m usb6001 --reference-volts 1.25 1.25 --offset-c 0 0 read
```

## Change Channels

```powershell
py -m usb6001 --channels 2 3 read
```

See [USB-6001 documentation](usb6001/README.md) for wiring, calibration, and safety information.

---

# 8. CSV Logging

All acquisition interfaces use append-mode CSV logging.

### File Doesn't Exist

The program creates the file and writes its headers.

### File Already Exists

New measurements are appended to the end.

### File Exists but Is Empty

The program writes the headers.

### Program Is Restarted

New measurements continue after the previous records.

Use a new filename for each test run to keep experiments separate.

Recommended naming:

```text
logs/
├── test_001_current.csv
├── test_001_dual_current.csv
├── test_001_temperatures.csv
├── test_002_current.csv
└── test_002_dual_current.csv
```

**Do not run multiple processes writing to the same CSV file.**

Do not append data from different instrument configurations to the same CSV.

## CSV Comparison

| Mode | CSV Layout |
|---|---|
| Single Keithley | One current and timestamp per row |
| Dual Keithley | Two currents, individual timestamps, and delta per row |
| USB-6001 | Two temperatures, voltages, and delta per row |

All three formats use UTC timestamps.

---

# 9. Python API

The instrument drivers can be imported into other Python scripts.

## Single Keithley

```python
from keithley6485.driver import Keithley6485

with Keithley6485("COM4") as meter:
    meter.prepare_immediate_reading()
    reading = meter.read_current()

    print(reading.amperes)
    print(reading.picoamperes)
```

## Dual Keithley

```python
from keithley6485.dual import DualKeithley

with DualKeithley("COM4", "COM5") as meters:
    meters.prepare_immediate_reading()

    m1, m2 = meters.read()

    print("Keithley 1:", m1.picoamperes, "pA")
    print("Keithley 2:", m2.picoamperes, "pA")
    print("Difference:", (m1.amperes - m2.amperes) * 1e12, "pA")
```

## USB-6001

```python
from usb6001 import USB6001Thermocouples, SensorCalibration

cal = SensorCalibration(reference_volts=1.25)

with USB6001Thermocouples(
    device="Dev1",
    calibrations=(cal, cal)
) as daq:
    reading = daq.read()

    print(reading.tc1_c)
    print(reading.tc2_c)
    print(reading.delta_c)
```

---

# 10. Running Multiple Acquisition Processes

Each independent device can be controlled by its own process.

For example:

### Terminal 1 — Dual Keithley

```powershell
py -m keithley6485.dual --ports COM4 COM5 plot --interval 0.5 --csv logs/dual_current.csv --prepare-trigger
```

### Terminal 2 — USB-6001

```powershell
py -m usb6001 plot --interval 0.5 --csv logs/temperatures.csv
```

This creates two live plot windows and two CSV files.

**Do not simultaneously run single-Keithley and dual-Keithley programs using the same COM port.**

A serial port should be owned by one instrument-control process at a time.

---

# 11. Troubleshooting

## Keithley Not Responding

Check:

- Correct COM port
- Serial settings
- Instrument power
- RS-232 cable
- VISA backend
- Whether another process holds the serial port

```powershell
py -m keithley6485 --port COM4 id
```

## Dual Keithley Connection Failure

Verify each instrument independently:

```powershell
py -m keithley6485 --port COM4 id
py -m keithley6485 --port COM5 id
```

Both must respond before running the dual acquisition.

The dual script stops if either instrument fails to respond.

Already-written CSV records are retained.

## Keithley Readings Are Stale

Use fresh acquisition and immediate triggering:

```powershell
py -m keithley6485 --port COM4 read --read-mode fresh --prepare-trigger
```

## USB-6001 Not Detected

```powershell
py -m usb6001 devices
```

Verify NI-DAQmx installation and device detection in NI MAX.

## Incorrect Thermocouple Temperature

Verify:

- Thermocouple polarity
- Amplifier output
- Reference voltage
- Amplifier supply
- Analog ground
- Calibration

For U.S. ANSI Type K thermocouples:

```text
Yellow = Positive
Red    = Negative
```

## Plot Not Appearing

Verify Matplotlib:

```powershell
py -m pip install matplotlib
```

## Acquisition Slower Than Requested

Possible causes:

- Instrument integration time
- Digital filtering
- Serial communication
- USB acquisition overhead
- Plot rendering

`--interval` requests the acquisition interval but does not guarantee it.

---

# 12. Recommended Experimental Workflow

1. Verify all connected instruments.
2. Configure measurement ranges and triggering.
3. Verify reasonable baseline readings.
4. Start plotting and CSV logging.
5. Conduct the experiment.
6. Record important experiment events separately.
7. Stop acquisition.
8. Analyze the CSV files.

For a setup using two picoammeters and two thermocouples:

```powershell
# Terminal 1
py -m keithley6485.dual --ports COM4 COM5 plot --interval 0.5 --csv logs/test_001_current.csv --unit pA --prepare-trigger

# Terminal 2
py -m usb6001 plot --interval 0.5 --csv logs/test_001_temperature.csv
```

The two CSV files can be correlated using their UTC timestamps.

They are not hardware-synchronized.

---

# 13. Development Conventions

New drivers should follow the common interface wherever practical:

```text
read
stream
plot
--interval
--count
--csv
--history
```

Instrument-specific arguments should remain available.

New functionality should preserve existing single-instrument behavior and avoid unnecessary changes to working hardware drivers.

Potential future extensions include:

- Unified multi-instrument acquisition
- Combined temperature and current CSV logs
- More than two current channels
- Shared experimental metadata
- Configurable alarms
- Experiment event markers
- Automated measurement sequences
- Data analysis utilities
- Hardware synchronization where supported

---

## License

No license has been specified for this project.

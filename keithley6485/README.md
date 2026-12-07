
# Keithley 6485 Picoammeter Driver

Python driver and command-line interface for controlling the **Keithley 6485 Picoammeter** through RS-232 communication using PyVISA.

Part of the [InstrumentScripts](../README.md) laboratory instrumentation project.

## Features

- RS-232 communication through PyVISA
- SCPI command execution
- Single current measurements
- Continuous current acquisition
- Real-time Matplotlib plotting
- Simultaneous plotting and CSV logging
- Configurable measurement intervals
- Automatic UTC timestamps
- Current display in amperes, nanoamperes, or picoamperes
- Configurable measurement range
- Integration time (NPLC) configuration
- Digital filtering controls
- Trigger configuration
- Instrument identification and error queries
- Reusable Python driver API
- Automatic serial connection cleanup

---

# 1. Directory Structure

```text
keithley6485/
├── __init__.py
├── __main__.py
├── arguments.py
├── driver.py
└── README.md
```

| File | Description |
|---|---|
| `driver.py` | Keithley 6485 communication and measurement driver |
| `arguments.py` | Shared command-line connection arguments |
| `__main__.py` | Command-line interface, plotting, and logging |
| `__init__.py` | Python package initialization |
| `README.md` | Driver documentation |

The driver separates instrument communication from the command-line interface, allowing it to be imported into other Python applications.

---

# 2. Requirements

## Hardware

- Keithley 6485 Picoammeter
- RS-232 serial connection
- Compatible serial port or USB-to-RS-232 adapter
- Computer running Python

## Software

- Python 3.10 or newer recommended
- PyVISA
- PyVISA-py
- PySerial
- Matplotlib

Install dependencies from the root `InstrumentScripts` directory:

```powershell
py -m pip install -r requirements.txt
```

Or install the required packages individually:

```powershell
py -m pip install pyvisa pyvisa-py pyserial matplotlib
```

The default VISA backend is `@py`, which uses PyVISA-py.

---

# 3. Serial Communication

The driver communicates using RS-232 and the SCPI command protocol.

## Default Connection Settings

| Parameter | Default |
|---|---|
| Port | COM4 |
| Baud rate | 9600 |
| Data bits | 8 |
| Parity | None |
| Stop bits | 1 |
| Flow control | None |
| Read termination | LF (`\n`) |
| Write termination | LF (`\n`) |
| Timeout | 10,000 ms |
| VISA backend | `@py` |

Verify that the serial settings configured on the Keithley match the software settings.

## Available Connection Arguments

| Argument | Description | Default |
|---|---|---|
| `--port` | Serial port | COM4 |
| `--baud` | Baud rate | 9600 |
| `--timeout` | Communication timeout in milliseconds | 10000 |
| `--write-term` | Write terminator (`lf`, `cr`, `crlf`) | lf |
| `--read-term` | Read terminator (`lf`, `cr`, `crlf`) | lf |
| `--parity` | Serial parity (`none`, `odd`, `even`) | none |
| `--flow-control` | Serial flow control (`none`, `rtscts`, `xonxoff`) | none |
| `--backend` | PyVISA backend | @py |

Connection arguments must appear **before** the command.

Example:

```powershell
py -m keithley6485 --port COM5 --baud 19200 id
```

The Python driver also accepts VISA resource identifiers such as `ASRL4::INSTR`.

---

# 4. Quick Start

Run all commands from the project root directory.

## Identify the Instrument

```powershell
py -m keithley6485 --port COM4 id
```

## Take One Measurement

```powershell
py -m keithley6485 --port COM4 read --prepare-trigger
```

## Continuously Display Current

```powershell
py -m keithley6485 --port COM4 stream --interval 0.5 --unit pA --prepare-trigger
```

## Plot Current in Real Time

```powershell
py -m keithley6485 --port COM4 plot --interval 0.5 --unit pA --prepare-trigger
```

## Plot and Save to CSV

```powershell
py -m keithley6485 --port COM4 plot --interval 0.5 --csv logs/keithley.csv --unit pA --prepare-trigger
```

This last command is recommended for experimental data collection.

It displays a live graph while recording the measurements to a CSV file.

---

# 5. Command Reference

| Command | Function |
|---|---|
| `ports` | List available VISA resources |
| `id` | Query instrument identification |
| `read` | Take one current measurement |
| `stream` | Continuously acquire measurements |
| `plot` | Display live current and optionally log CSV |
| `configure` | Configure measurement parameters |
| `query` | Send an SCPI query |
| `write` | Send an SCPI command |
| `error` | Read instrument error queue |
| `clear` | Clear instrument status |
| `reset` | Reset instrument settings |

For additional command information:

```powershell
py -m keithley6485 --help
```

For command-specific information:

```powershell
py -m keithley6485 plot --help
```

---

# 6. Single Measurements

A single current measurement can be obtained using:

```powershell
py -m keithley6485 --port COM4 read --prepare-trigger
```

Example output:

```text
2.310000000e-10 A | 231.000 pA
```

The underlying driver returns a `Measurement` object containing:

- UTC timestamp
- Current in amperes
- Original instrument response

The measurement object also provides calculated current values in nanoamperes and picoamperes.

## Read Modes

Two acquisition modes are supported.

### Fresh Measurement

```powershell
py -m keithley6485 --port COM4 read --read-mode fresh --prepare-trigger
```

Uses the SCPI command:

```scpi
:READ?
```

Requests a fresh measurement from the instrument.

This is the default acquisition mode.

### Latest Measurement

```powershell
py -m keithley6485 --port COM4 read --read-mode latest
```

Uses:

```scpi
:SENS:DATA?
```

Returns the most recently available reading.

**Warning:** The latest reading may be stale if the instrument has not acquired a new measurement.

Use `fresh` for most experimental data collection.

---

# 7. Continuous Acquisition

The `stream` command repeatedly acquires measurements and prints them to the terminal.

```powershell
py -m keithley6485 --port COM4 stream --interval 0.5 --unit pA --prepare-trigger
```

Example output:

```text
2026-12-07T16:00:00.500+00:00 | 231.000000 pA
2026-12-07T16:00:01.000+00:00 | 245.000000 pA
2026-12-07T16:00:01.500+00:00 | 237.000000 pA
```

These values are illustrative.

## Display Units

Supported display units:

| Unit | Conversion |
|---|---|
| A | Amperes |
| nA | A × 10⁹ |
| pA | A × 10¹² |

Example using nanoamperes:

```powershell
py -m keithley6485 --port COM4 stream --interval 1 --unit nA --prepare-trigger
```

The selected unit only changes the display and plot scaling.

CSV current values are always saved in amperes.

## Finite Acquisition

Use `--count` to specify the number of measurements:

```powershell
py -m keithley6485 --port COM4 stream --interval 0.5 --count 500 --prepare-trigger
```

In the updated CLI, `--count 0` means unlimited acquisition.

Press Ctrl+C to stop an unlimited stream.

## Measurement Intervals

The `--interval` argument specifies the requested time between measurements.

For example:

```powershell
py -m keithley6485 --port COM4 stream --interval 2 --prepare-trigger
```

Requests a new measurement every two seconds.

Actual acquisition speed depends on:

- Instrument integration time
- Trigger configuration
- Digital filtering
- Serial communication
- Computer scheduling

The interval is not a guaranteed hardware sample period.

---

# 8. Real-Time Plotting

The `plot` command displays current measurements in a continuously updated Matplotlib graph.

```powershell
py -m keithley6485 --port COM4 plot --interval 0.5 --unit pA --prepare-trigger
```

The plot includes:

- Elapsed time on the X-axis
- Current on the Y-axis
- Configurable current units
- Automatic axis scaling
- Current measurement readout
- Configurable history length

## Plot History

By default, the graph retains the latest 300 points.

To display the most recent 1,000 measurements:

```powershell
py -m keithley6485 --port COM4 plot --interval 0.5 --history 1000 --prepare-trigger
```

Older points are removed from the graph once its history limit is reached.

This does not affect the CSV log.

## Plotting with a Fixed Measurement Count

```powershell
py -m keithley6485 --port COM4 plot --interval 0.5 --count 500 --prepare-trigger
```

The acquisition stops after 500 measurements.

To stop an unlimited acquisition, close the graph window or press Ctrl+C.

---

# 9. CSV Data Logging

The Keithley driver supports recording measurements to CSV while streaming or plotting.

## Stream to CSV

```powershell
py -m keithley6485 --port COM4 stream --interval 0.5 --csv logs/current.csv --prepare-trigger
```

## Plot and Save Simultaneously

```powershell
py -m keithley6485 --port COM4 plot --interval 0.5 --csv logs/current.csv --unit pA --prepare-trigger
```

The CSV directory is created automatically if necessary.

## CSV Structure

```csv
timestamp_utc,amperes,raw
2026-12-07T16:00:00.500+00:00,2.31e-10,2.31E-10A
2026-12-07T16:00:01.000+00:00,2.45e-10,2.45E-10A
2026-12-07T16:00:01.500+00:00,2.37e-10,2.37E-10A
```

Illustrative readings; actual raw SCPI responses may contain additional information.

### Column Definitions

| Column | Description |
|---|---|
| `timestamp_utc` | Host-generated UTC timestamp |
| `amperes` | Parsed current in amperes |
| `raw` | Original SCPI measurement response |

The raw response is preserved to support debugging and subsequent processing.

### Logging Behavior

The updated CLI:

1. Creates the parent directory if necessary.
2. Creates the CSV file if it does not exist.
3. Writes the header to a new or empty file.
4. Appends measurements to existing files.
5. Flushes records as measurements are collected.
6. Closes the file when acquisition stops.

**Use a unique CSV filename for each experiment** to avoid combining unrelated measurement runs.

Example:

```text
logs/
├── leakage_test_001.csv
├── leakage_test_002.csv
├── thermal_run_001.csv
└── baseline_current.csv
```

---

# 10. Measurement Configuration

The `configure` command modifies the Keithley's current measurement settings.

## Current Range

Set a specific current measurement range:

```powershell
py -m keithley6485 --port COM4 configure --range 2e-9
```

This selects a nominal 2 nA range and disables autoranging.

The requested range must be supported by the instrument.

The driver enables current autoranging by default when `configure_current()` is called without an explicit range.

## Integration Time

Integration time is specified in NPLC (Number of Power Line Cycles).

```powershell
py -m keithley6485 --port COM4 configure --nplc 1
```

At 60 Hz:

| NPLC | Nominal Integration Time |
|---|---|
| 0.1 | 1.67 ms |
| 1 | 16.67 ms |
| 10 | 166.67 ms |

These are integration times only; total acquisition time also includes instrument and communication overhead.

Increasing NPLC generally improves power-line noise rejection at the expense of measurement speed.

## Digital Filtering

Enable filtering:

```powershell
py -m keithley6485 --port COM4 configure --filter on
```

Disable filtering:

```powershell
py -m keithley6485 --port COM4 configure --filter off
```

Filtering can reduce measurement noise but may slow the response to changing signals.

## Combined Configuration

```powershell
py -m keithley6485 --port COM4 configure --range 2e-9 --nplc 1 --filter on
```

Instrument configuration can persist across subsequent commands until it is modified or reset, depending on the instrument's behavior.

---

# 11. Trigger Configuration

The driver provides:

```python
meter.prepare_immediate_reading()
```

The corresponding CLI option is:

```text
--prepare-trigger
```

This method configures immediate triggering for single-reading acquisition.

It sends:

```scpi
:ABOR
:ARM:SOUR IMM
:ARM:COUN 1
:TRIG:SOUR IMM
:TRIG:COUN 1
:TRIG:DEL:AUTO OFF
:TRIG:DEL 0
```

This configuration is useful when the instrument has previously been configured for external triggers or more complex trigger sequences.

It does not reset the current measurement range.

Recommended usage:

```powershell
py -m keithley6485 --port COM4 read --prepare-trigger
```

Or:

```powershell
py -m keithley6485 --port COM4 plot --interval 0.5 --csv logs/current.csv --prepare-trigger
```

---

# 12. SCPI Command Interface

The CLI allows direct communication with the instrument.

## Identification

```powershell
py -m keithley6485 --port COM4 query "*IDN?"
```

## Query Instrument Error

```powershell
py -m keithley6485 --port COM4 error
```

Equivalent SCPI query:

```scpi
:SYST:ERR?
```

## Clear Status

```powershell
py -m keithley6485 --port COM4 clear
```

Equivalent command:

```scpi
*CLS
```

## Reset Instrument

```powershell
py -m keithley6485 --port COM4 reset
```

Equivalent command:

```scpi
*RST
```

**Warning:** Resetting changes the instrument's configuration.

Verify measurement settings before restarting an experiment.

## Send Arbitrary SCPI Commands

Query:

```powershell
py -m keithley6485 --port COM4 query ":SENS:CURR:RANG?"
```

Write:

```powershell
py -m keithley6485 --port COM4 write "*CLS"
```

Use only SCPI commands supported by the Keithley 6485.

---

# 13. Python Driver API

The instrument can be controlled directly from another Python script.

## Connecting

```python
from keithley6485.driver import Keithley6485

with Keithley6485("COM4") as meter:
    print(meter.identify())
```

The context manager automatically opens and closes the serial connection.

## Single Measurement

```python
from keithley6485.driver import Keithley6485

with Keithley6485("COM4") as meter:
    meter.prepare_immediate_reading()

    measurement = meter.read_current(mode="fresh")

    print("Current:", measurement.amperes, "A")
    print("Current:", measurement.nanoamperes, "nA")
    print("Current:", measurement.picoamperes, "pA")
    print("Timestamp:", measurement.timestamp_utc)
```

## Measurement Object

The driver returns a frozen dataclass:

```python
@dataclass(frozen=True)
class Measurement:
    timestamp_utc: str
    amperes: float
    raw: str
```

Calculated properties:

```python
measurement.nanoamperes
measurement.picoamperes
```

Unit conversions:

```python
nanoamperes = amperes * 1e9
picoamperes = amperes * 1e12
```

## Continuous Acquisition

```python
from keithley6485.driver import Keithley6485

with Keithley6485("COM4") as meter:
    meter.prepare_immediate_reading()

    for measurement in meter.stream(
        interval_s=0.5,
        count=100,
        mode="fresh"
    ):
        print(
            measurement.timestamp_utc,
            measurement.picoamperes
        )
```

The driver's `stream()` method is a Python generator that yields measurement objects.

Unlike the CLI, the driver API uses `count=None` for unlimited acquisition.

## Instrument Configuration

```python
from keithley6485.driver import Keithley6485

with Keithley6485("COM4") as meter:

    meter.configure_current(
        range_amperes=2e-9,
        nplc=1,
        filter_enabled=True
    )

    meter.prepare_immediate_reading()

    reading = meter.read_current()
    print(reading.picoamperes)
```

## Direct SCPI Control

```python
from keithley6485.driver import Keithley6485

with Keithley6485("COM4") as meter:
    print(meter.query("*IDN?"))
    print(meter.query(":SYST:ERR?"))

    meter.write("*CLS")
```

---

# 14. Driver Architecture

The driver is organized into several layers.

## Communication Layer

Implemented in `driver.py`.

Responsible for:

- Opening and closing VISA resources
- Configuring RS-232 parameters
- Sending SCPI commands
- Receiving instrument responses
- Handling connection errors

Important methods:

```python
connect()
close()
write()
query()
identify()
```

## Measurement Layer

Also implemented in `driver.py`.

Responsible for:

- Reading current
- Parsing numeric responses
- Rejecting nonfinite or apparent overrange readings
- Returning structured measurement objects
- Generating UTC timestamps
- Continuous acquisition

Important methods:

```python
read_current()
stream()
parse_amperes()
```

## Configuration Layer

Responsible for instrument measurement and trigger settings.

Important methods:

```python
configure_current()
prepare_immediate_reading()
reset()
clear_status()
error()
```

## Command-Line Layer

Implemented in `__main__.py`.

Responsible for:

- Parsing CLI arguments
- Calling the driver
- Printing measurement data
- Plotting with Matplotlib
- Writing CSV files
- Managing continuous acquisition

## Shared Arguments

Implemented in `arguments.py`.

The `add_connection_arguments()` function defines common serial settings.

The `open_meter()` helper constructs a driver instance using those settings.

---

# 15. Error Handling

The driver includes several safeguards.

### Connection Cleanup

The context manager closes the VISA instrument and resource manager when exiting.

### Invalid Measurement Responses

The driver rejects responses that cannot be parsed into a valid current value.

It also rejects:

- NaN values
- Infinite values
- Apparent overflow values above 21 mA in magnitude

These checks detect certain invalid readings, but they are not a complete validation of every instrument status condition.

### Invalid Acquisition Arguments

The driver validates:

- Measurement mode
- Requested current range
- NPLC values
- Stream intervals
- Measurement counts

### Communication Errors

Exceptions from PyVISA are propagated to the CLI, which reports them to standard error.

---

# 16. Troubleshooting

## Instrument Not Found

Check the serial connection and list available resources:

```powershell
py -m keithley6485 ports
```

Verify the COM port using Windows Device Manager.

A USB-to-RS-232 adapter may appear on a different port after reconnecting.

## Communication Timeout

Common causes:

- Incorrect COM port
- Incorrect baud rate
- Incorrect termination character
- Incorrect parity or flow-control settings
- Incorrect RS-232 cable wiring
- Instrument not powered on
- Another application holding the serial port

Try identifying the instrument:

```powershell
py -m keithley6485 --port COM4 id
```

If necessary, specify serial options:

```powershell
py -m keithley6485 --port COM4 --baud 9600 --read-term lf --write-term lf id
```

## Repeated or Stale Measurements

Use fresh acquisition:

```powershell
py -m keithley6485 --port COM4 stream --read-mode fresh --prepare-trigger
```

Avoid `latest` mode unless the instrument is independently acquiring new data.

## Measurement Noise

Possible causes:

- Electromagnetic interference
- Improper shielding
- Cable leakage
- Contamination or moisture
- Ground loops
- Excessively short integration time
- Incorrect current range
- Inadequate settling time

Potential improvements:

- Increase NPLC
- Enable digital filtering
- Use an appropriate fixed current range
- Reduce cable movement
- Improve shielding
- Allow the measurement to settle

Do not assume digital filtering removes systematic measurement errors.

## Slow Measurements

The time needed to collect a reading depends on more than the requested Python interval.

Investigate:

- Integration time
- Digital filter configuration
- Instrument triggering
- Serial baud rate
- Software plotting overhead

## Plot Window Not Appearing

Verify Matplotlib installation:

```powershell
py -m pip install matplotlib
```

Make sure Python is running in a graphical desktop environment.

## CSV Does Not Appear

Ensure `--csv` was provided:

```powershell
py -m keithley6485 --port COM4 stream --csv logs/test.csv --prepare-trigger
```

The relative path is resolved from the current working directory.

---

# 17. Recommended Experimental Workflow

For low-current or leakage-current testing:

### Step 1: Check Instrument Communication

```powershell
py -m keithley6485 --port COM4 id
```

### Step 2: Configure Measurements

For example:

```powershell
py -m keithley6485 --port COM4 configure --nplc 1 --filter on
```

### Step 3: Check the Baseline

```powershell
py -m keithley6485 --port COM4 read --prepare-trigger
```

### Step 4: Start Plotting and Logging

```powershell
py -m keithley6485 --port COM4 plot --interval 0.5 --csv logs/leakage_test_001.csv --unit pA --prepare-trigger
```

### Step 5: Perform the Experiment

Conduct the experiment while monitoring the current.

Record important test events, such as heater activation or changes in applied voltage, separately.

### Step 6: Stop Acquisition

Close the plot or press Ctrl+C.

The CSV file remains available for later analysis.

### Step 7: Analyze the Data

The data can be imported into:

- Python / pandas
- Excel
- MATLAB
- GNU Octave

When correlating current with temperature, use the timestamps from both instrument logs.

The Keithley and USB-6001 currently operate independently and do not share a hardware synchronization clock.

---

# 18. Integration with Other Instruments

The driver is part of the larger InstrumentScripts project.

Currently supported:

- Keithley 6485 Picoammeter
- NI USB-6001 thermocouple acquisition

The drivers follow the same command conventions:

```text
read
stream
plot
--interval
--count
--csv
--history
```

Keithley-specific options include:

```text
--port
--baud
--read-mode
--prepare-trigger
--unit
```

This consistent interface makes it easier to integrate multiple instruments into automated experiments.

A future combined acquisition script could:

1. Read both thermocouples.
2. Read current from the Keithley.
3. Record measurements in one CSV file.
4. Display synchronized temperature/current graphs.
5. Record test events and experimental metadata.

Such a script would still need to account for instrument latency and the lack of hardware synchronization.

---

# 19. Quick Command Reference

```powershell
# List VISA resources
py -m keithley6485 ports

# Identify instrument
py -m keithley6485 --port COM4 id

# Single current measurement
py -m keithley6485 --port COM4 read --prepare-trigger

# Stream current
py -m keithley6485 --port COM4 stream --interval 0.5 --unit pA --prepare-trigger

# Stream and save CSV
py -m keithley6485 --port COM4 stream --interval 0.5 --csv logs/current.csv --prepare-trigger

# Real-time plot
py -m keithley6485 --port COM4 plot --interval 0.5 --unit pA --prepare-trigger

# Real-time plot and CSV
py -m keithley6485 --port COM4 plot --interval 0.5 --csv logs/current.csv --unit pA --prepare-trigger

# Record 500 measurements
py -m keithley6485 --port COM4 plot --interval 0.5 --count 500 --csv logs/current.csv --prepare-trigger

# Display last 1000 measurements
py -m keithley6485 --port COM4 plot --interval 0.5 --history 1000 --prepare-trigger

# Configure current range
py -m keithley6485 --port COM4 configure --range 2e-9

# Configure integration time
py -m keithley6485 --port COM4 configure --nplc 1

# Enable filtering
py -m keithley6485 --port COM4 configure --filter on

# Disable filtering
py -m keithley6485 --port COM4 configure --filter off

# Read instrument errors
py -m keithley6485 --port COM4 error

# Clear status
py -m keithley6485 --port COM4 clear

# Query SCPI
py -m keithley6485 --port COM4 query "*IDN?"

# Reset instrument
py -m keithley6485 --port COM4 reset
```

---

# 20. Technical Notes

- All current measurements are internally represented in amperes.
- CSV data is always saved in amperes.
- Display units do not affect raw data.
- Timestamps are generated by the host computer after instrument responses are received.
- Timestamps use UTC in ISO 8601 format.
- Fresh mode requests a new instrument measurement.
- Latest mode may return cached data.
- Acquisition intervals are requested, not guaranteed.
- The driver does not implement hardware-timed continuous acquisition.
- Real-time plots retain a configurable number of recent points.
- CSV logging records all acquired measurements.
- Existing CSV files are appended to by the updated CLI.
- The instrument's integration and filtering settings affect both noise and measurement speed.
- Verify instrument configuration and electrical connections before consequential measurements.

For general project documentation and USB-6001 usage, see the [root README](../README.md).

---

## License

No license has been specified for this project.


# Keithley 6485 Picoammeter Driver

Python-based instrument control, acquisition, plotting, and logging for the **Keithley 6485 Picoammeter**.

Supports both:

- Single Keithley operation over RS-232
- Dual Keithley operation over two separate RS-232 ports

Part of the [InstrumentScripts](../README.md) project.

## Features

- RS-232 communication using PyVISA
- One or two Keithley 6485 instruments
- Independent COM port connections
- Concurrent dual-instrument acquisition
- Single and continuous current measurements
- Real-time plotting
- Side-by-side dual-current graphs
- Simultaneous plotting and CSV logging
- Individual instrument timestamps
- Paired current measurements
- Current difference calculation
- Configurable acquisition intervals
- Fixed or unlimited sample counts
- Configurable plot history
- SCPI command access
- Current range and integration-time configuration
- Trigger configuration
- Reusable Python API

---

# 1. Directory Structure

```text
keithley6485/
├── __init__.py
├── __main__.py
├── arguments.py
├── driver.py
├── dual.py
└── README.md
```

| File | Function |
|---|---|
| `driver.py` | Single Keithley 6485 driver |
| `dual.py` | Dual Keithley acquisition, plotting, and CSV logging |
| `__main__.py` | Single-instrument CLI |
| `arguments.py` | Shared serial connection arguments |
| `__init__.py` | Package initialization |
| `README.md` | Documentation |

The dual driver reuses the existing single-instrument driver.

---

# 2. Installation

Install dependencies from the project root:

```powershell
py -m pip install -r requirements.txt
```

Required packages:

```powershell
py -m pip install pyvisa pyvisa-py pyserial matplotlib
```

## Hardware Connections

### Single Instrument

```text
Computer
   |
RS-232 / USB-to-RS-232
   |
Keithley 6485
```

### Dual Instrument

```text
Computer
   |
   +--- COM4 --- Keithley 6485 #1
   |
   +--- COM5 --- Keithley 6485 #2
```

Both instruments must have independent serial connections.

Each port must be configured with the correct serial communication settings.

---

# 3. Command Syntax

## Single Keithley

```powershell
py -m keithley6485 --port COM4 <command> [options]
```

## Dual Keithley

```powershell
py -m keithley6485.dual --ports COM4 COM5 <command> [options]
```

Both interfaces provide:

| Command | Single Keithley | Dual Keithley |
|---|---|---|
| `read` | One current | Two currents |
| `stream` | Continuous current | Paired currents |
| `plot` | One live graph | Two side-by-side graphs |
| `--interval` | Supported | Supported |
| `--count` | Supported | Supported |
| `--csv` | Supported | Supported |
| `--history` | Supported | Supported |
| `--unit` | Supported | Supported |
| `--prepare-trigger` | Supported | Supported |
| `--read-mode` | Supported | Supported |

Additional instrument configuration and SCPI utilities are available through the single-Keithley CLI.

---

# 4. Single Keithley Usage

## Identify Instrument

```powershell
py -m keithley6485 --port COM4 id
```

## Read Current

```powershell
py -m keithley6485 --port COM4 read --prepare-trigger
```

## Stream Current

```powershell
py -m keithley6485 --port COM4 stream --interval 0.5 --unit pA --prepare-trigger
```

## Plot Current

```powershell
py -m keithley6485 --port COM4 plot --interval 0.5 --unit pA --prepare-trigger
```

## Plot and Save CSV

```powershell
py -m keithley6485 --port COM4 plot --interval 0.5 --csv logs/keithley1.csv --unit pA --prepare-trigger
```

## Collect a Fixed Number of Measurements

```powershell
py -m keithley6485 --port COM4 plot --interval 0.5 --count 1000 --csv logs/keithley1.csv --prepare-trigger
```

## Single-Instrument CSV

Columns:

```text
timestamp_utc
amperes
raw
```

Current values are saved in amperes.

The `--unit` option only changes the terminal and plot display.

---

# 5. Dual Keithley Usage

The dual module is intended for experiments requiring two current measurements at approximately the same time.

Each instrument must use a separate serial port.

## Read Both Instruments

```powershell
py -m keithley6485.dual --ports COM4 COM5 read --prepare-trigger
```

Example output:

```text
Connected to both Keithley instruments.

COM4: KEITHLEY INSTRUMENTS INC.,MODEL 6485,...
COM5: KEITHLEY INSTRUMENTS INC.,MODEL 6485,...

Sample 00001 | t=0.000s | K1: 142.000000 pA | K2: 87.000000 pA | Delta: +55.000000 pA
```

Output shown is illustrative.

## Stream Both Instruments

```powershell
py -m keithley6485.dual --ports COM4 COM5 stream --interval 0.5 --unit pA --prepare-trigger
```

Each acquisition cycle:

1. Submits a read request to both instruments.
2. Waits for both to complete.
3. Calculates the current difference.
4. Prints both readings.
5. Proceeds to the next acquisition cycle.

## Stream Both Instruments to CSV

```powershell
py -m keithley6485.dual --ports COM4 COM5 stream --interval 0.5 --csv logs/dual_keithley.csv --unit pA --prepare-trigger
```

## Plot Both Currents Side by Side

```powershell
py -m keithley6485.dual --ports COM4 COM5 plot --interval 0.5 --unit pA --prepare-trigger
```

The plot window contains two graphs:

```text
+-------------------------+-------------------------+
| Keithley 1 - COM4       | Keithley 2 - COM5       |
|                         |                         |
| Current                 | Current                 |
|    |                    |    |                    |
|    |  /\    /\          |    |   /\   /\          |
|    |_/  \__/  \__       |    |__/  \_/  \__       |
|    +------------ Time   |    +------------ Time   |
+-------------------------+-------------------------+
```

Each graph has its own Y-axis scaling.

Both graphs use elapsed time on the horizontal axis.

## Plot and Save Both Measurements

```powershell
py -m keithley6485.dual --ports COM4 COM5 plot --interval 0.5 --csv logs/dual_keithley.csv --unit pA --prepare-trigger
```

This command:

- Opens both serial connections
- Identifies the connected instruments
- Configures triggering when requested
- Queries both meters concurrently
- Prints both currents
- Plots both currents
- Calculates the difference
- Appends paired readings to CSV
- Closes instrument connections on exit

## Collect 1,000 Paired Measurements

```powershell
py -m keithley6485.dual --ports COM4 COM5 plot --interval 0.5 --count 1000 --csv logs/dual_keithley.csv --unit pA --prepare-trigger
```

`--count 1000` means 1,000 acquisition cycles, producing up to 1,000 complete paired CSV rows.

## Configure Plot History

```powershell
py -m keithley6485.dual --ports COM4 COM5 plot --interval 0.5 --history 1000 --prepare-trigger
```

History controls visible points only.

It does not limit CSV logging.

---

# 6. Dual Keithley CSV Format

Both instruments are recorded together in one CSV file.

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

Example:

```csv
sample,elapsed_s,keithley1_timestamp_utc,keithley1_amperes,keithley1_raw,keithley2_timestamp_utc,keithley2_amperes,keithley2_raw,delta_amperes
1,0.12,2026-12-07T16:00:00.100+00:00,1.42e-10,1.42E-10A,2026-12-07T16:00:00.110+00:00,8.70e-11,8.70E-11A,5.50e-11
```

Illustrative readings.

## Column Descriptions

| Column | Description |
|---|---|
| `sample` | Paired acquisition index |
| `elapsed_s` | Elapsed time when the pair completed |
| `keithley1_timestamp_utc` | Meter 1 host timestamp |
| `keithley1_amperes` | Meter 1 current |
| `keithley1_raw` | Meter 1 raw SCPI response |
| `keithley2_timestamp_utc` | Meter 2 host timestamp |
| `keithley2_amperes` | Meter 2 current |
| `keithley2_raw` | Meter 2 raw SCPI response |
| `delta_amperes` | Meter 1 current minus meter 2 current |

### Current Difference

```text
delta_amperes =
    keithley1_amperes - keithley2_amperes
```

Negative differences are preserved.

For example:

```text
Keithley 1 = 100 pA
Keithley 2 = 125 pA

Delta = -25 pA
```

The calculation does not take the absolute value.

---

# 7. Concurrency and Synchronization

The dual module uses Python's `ThreadPoolExecutor` with two workers.

Each meter has a separate serial port and hardware driver instance.

The code submits both current measurement requests before waiting for their results.

This enables concurrent serial communication.

## What Is Concurrent?

- Read requests are submitted independently.
- Each instrument processes its own measurement.
- Serial communication can occur simultaneously.
- Both results are collected into one acquisition record.

## What Is Not Synchronized?

The instruments do not share:

- A hardware sample clock
- A hardware trigger signal
- A common integration interval
- A guaranteed simultaneous acquisition instant

The two current values represent approximately paired measurements, not precisely synchronized samples.

Each measurement preserves its own UTC timestamp.

The `elapsed_s` value is recorded when both measurements have completed.

For experiments where signals change slowly relative to acquisition time, this arrangement may be sufficient.

For precise temporal alignment, hardware synchronization or additional acquisition logic is required.

## Acquisition Interval

```powershell
py -m keithley6485.dual --ports COM4 COM5 stream --interval 0.5 --prepare-trigger
```

Requests paired measurements every 0.5 seconds.

If the instruments take longer than 0.5 seconds to complete a pair, the actual acquisition rate will be slower.

The interval is not a guaranteed sampling period.

---

# 8. Measurement Modes

Both single and dual acquisition support:

```text
--read-mode fresh
--read-mode latest
```

## Fresh

Default mode.

Requests a new reading using:

```scpi
:READ?
```

Recommended for normal data acquisition.

## Latest

Retrieves the latest available reading using:

```scpi
:SENS:DATA?
```

May return stale data if the instrument has not acquired a new measurement.

Example dual acquisition:

```powershell
py -m keithley6485.dual --ports COM4 COM5 stream --read-mode fresh --interval 0.5 --prepare-trigger
```

---

# 9. Current Units

The command-line interface supports:

| Unit | Conversion from amperes |
|---|---|
| A | × 1 |
| nA | × 1e9 |
| pA | × 1e12 |

Examples:

```powershell
py -m keithley6485 --port COM4 plot --unit nA --prepare-trigger
```

```powershell
py -m keithley6485.dual --ports COM4 COM5 plot --unit pA --prepare-trigger
```

**CSV values always use amperes.**

This prevents ambiguity in saved numerical data.

---

# 10. Instrument Configuration

The single-Keithley CLI provides additional configuration commands.

## Current Range

```powershell
py -m keithley6485 --port COM4 configure --range 2e-9
```

## Integration Time

```powershell
py -m keithley6485 --port COM4 configure --nplc 1
```

NPLC controls the integration period in power-line cycles.

At 60 Hz:

| NPLC | Nominal Integration Time |
|---|---|
| 0.1 | 1.67 ms |
| 1 | 16.67 ms |
| 10 | 166.67 ms |

Actual acquisition time also includes instrument and communication overhead.

## Digital Filtering

Enable:

```powershell
py -m keithley6485 --port COM4 configure --filter on
```

Disable:

```powershell
py -m keithley6485 --port COM4 configure --filter off
```

## Configure Both Instruments

The dual CLI does not currently expose a combined `configure` command.

Configure each instrument individually before starting dual acquisition:

```powershell
py -m keithley6485 --port COM4 configure --nplc 1 --filter on

py -m keithley6485 --port COM5 configure --nplc 1 --filter on
```

This assumes the instruments retain those settings between connections.

Verify their actual configuration before running an important experiment.

---

# 11. Trigger Configuration

Both single and dual interfaces support:

```text
--prepare-trigger
```

This configures immediate triggering.

Single instrument:

```powershell
py -m keithley6485 --port COM4 read --prepare-trigger
```

Dual instrument:

```powershell
py -m keithley6485.dual --ports COM4 COM5 read --prepare-trigger
```

The dual module calls `prepare_immediate_reading()` on both meters before acquisition.

It does not provide a simultaneous hardware trigger.

---

# 12. SCPI Commands

SCPI utilities are available through the single-Keithley interface.

## Identify Instrument

```powershell
py -m keithley6485 --port COM4 id
```

## Read Error Queue

```powershell
py -m keithley6485 --port COM4 error
```

## Clear Status

```powershell
py -m keithley6485 --port COM4 clear
```

## Reset

```powershell
py -m keithley6485 --port COM4 reset
```

## Query

```powershell
py -m keithley6485 --port COM4 query "*IDN?"
```

## Write

```powershell
py -m keithley6485 --port COM4 write "*CLS"
```

Use the appropriate COM port for the intended instrument.

---

# 13. Python API

## Single Keithley

```python
from keithley6485.driver import Keithley6485

with Keithley6485("COM4") as meter:
    meter.prepare_immediate_reading()

    reading = meter.read_current(mode="fresh")

    print("Amperes:", reading.amperes)
    print("Picoamperes:", reading.picoamperes)
    print("Timestamp:", reading.timestamp_utc)
```

## Dual Keithley

```python
from keithley6485.dual import DualKeithley

with DualKeithley(
    "COM4",
    "COM5",
    baud=9600,
    timeout_ms=10000,
    backend="@py"
) as meters:

    ids = meters.identify()

    print("Keithley 1:", ids[0])
    print("Keithley 2:", ids[1])

    meters.prepare_immediate_reading()

    m1, m2 = meters.read(mode="fresh")

    print("Meter 1:", m1.picoamperes, "pA")
    print("Meter 2:", m2.picoamperes, "pA")

    delta_pa = (m1.amperes - m2.amperes) * 1e12

    print("Difference:", delta_pa, "pA")
```

## DualMeasurement Dataclass

The dual module also defines:

```python
@dataclass(frozen=True)
class DualMeasurement:
    sample: int
    elapsed_s: float
    meter1: Measurement
    meter2: Measurement
```

Properties and methods:

```python
reading.delta_amperes
reading.csv_row()
```

`DualKeithley.read()` itself returns a tuple of two `Measurement` objects.

The CLI wraps those objects in a `DualMeasurement` record for logging and display.

---

# 14. CSV Behavior

Both interfaces use append-mode logging.

### New File

Creates the file and writes headers.

### Existing File

Appends additional measurements.

### Existing Empty File

Writes headers and then measurements.

### Restarted Acquisition

Continues adding rows to the same file.

Use separate filenames for different experiments.

Do not write single-Keithley and dual-Keithley data into the same CSV.

Their schemas are different.

Do not run multiple writers targeting one CSV file simultaneously.

---

# 15. Error Handling

## Connection Failures

If an instrument cannot be opened, the program reports an error.

In dual mode, both instruments must connect successfully.

## Read Failures

If a meter fails while a paired read is being collected, the acquisition stops.

The program does not silently replace a missing reading with zero.

Completed CSV rows remain intact.

## Resource Cleanup

The drivers use context managers.

The dual driver also manages its worker threads and closes both instrument connections.

## Invalid Arguments

The dual module validates:

- Different COM ports
- Positive acquisition intervals
- Nonnegative sample counts
- Plot history greater than one

---

# 16. Troubleshooting

## One Keithley Connects, the Other Does Not

Test each port independently:

```powershell
py -m keithley6485 --port COM4 id
```

```powershell
py -m keithley6485 --port COM5 id
```

Verify both instruments have compatible serial settings.

## Both Ports Point to the Same Instrument

The dual module requires distinct resource names.

Use two different physical serial connections.

## Port Already Open

Do not run the single-Keithley program on COM4 while the dual-Keithley program is already using COM4.

Only one controlling process should own a serial port at a time.

## Stale Current Measurements

Use:

```powershell
py -m keithley6485.dual --ports COM4 COM5 stream --read-mode fresh --prepare-trigger
```

## High Measurement Noise

Potential causes:

- Electrical interference
- Cable leakage
- Improper shielding
- Ground loops
- Inadequate settling
- Incorrect current range
- Insufficient integration time

Consider increasing NPLC or enabling digital filtering.

## Dual Acquisition Runs Slowly

Check:

- Integration settings on both meters
- Filtering
- Serial communication speed
- Measurement timeout
- Plotting overhead

The slower instrument can determine how quickly each paired acquisition completes.

## Plot Window Doesn't Appear

Install Matplotlib:

```powershell
py -m pip install matplotlib
```

Use a Python environment with a supported graphical display backend.

---

# 17. Recommended Workflow

## Two-Channel Current Experiment

### Step 1: Verify Instruments

```powershell
py -m keithley6485 --port COM4 id
py -m keithley6485 --port COM5 id
```

### Step 2: Configure Each Instrument

```powershell
py -m keithley6485 --port COM4 configure --nplc 1 --filter on
py -m keithley6485 --port COM5 configure --nplc 1 --filter on
```

### Step 3: Take Baseline Measurements

```powershell
py -m keithley6485.dual --ports COM4 COM5 read --prepare-trigger
```

### Step 4: Start Plotting and CSV Logging

```powershell
py -m keithley6485.dual --ports COM4 COM5 plot --interval 0.5 --csv logs/dual_test_001.csv --unit pA --prepare-trigger
```

### Step 5: Conduct Experiment

Monitor the individual current plots.

Record experiment events separately.

### Step 6: Stop

Close the graph or press Ctrl+C.

### Step 7: Analyze

Import CSV data into Python, Excel, MATLAB, or GNU Octave.

Use the individual timestamps when comparing event timing between the instruments.

---

# 18. Quick Command Reference

## Single Keithley

```powershell
# Identify
py -m keithley6485 --port COM4 id

# Single reading
py -m keithley6485 --port COM4 read --prepare-trigger

# Stream
py -m keithley6485 --port COM4 stream --interval 0.5 --prepare-trigger

# Plot
py -m keithley6485 --port COM4 plot --interval 0.5 --prepare-trigger

# Plot + CSV
py -m keithley6485 --port COM4 plot --interval 0.5 --csv logs/current.csv --unit pA --prepare-trigger

# Configure
py -m keithley6485 --port COM4 configure --nplc 1 --filter on

# SCPI
py -m keithley6485 --port COM4 query "*IDN?"
```

## Dual Keithley

```powershell
# Read both
py -m keithley6485.dual --ports COM4 COM5 read --prepare-trigger

# Stream both
py -m keithley6485.dual --ports COM4 COM5 stream --interval 0.5 --prepare-trigger

# Stream + CSV
py -m keithley6485.dual --ports COM4 COM5 stream --interval 0.5 --csv logs/dual.csv --prepare-trigger

# Side-by-side plots
py -m keithley6485.dual --ports COM4 COM5 plot --interval 0.5 --prepare-trigger

# Side-by-side plots + CSV
py -m keithley6485.dual --ports COM4 COM5 plot --interval 0.5 --csv logs/dual.csv --unit pA --prepare-trigger

# 1000 paired readings
py -m keithley6485.dual --ports COM4 COM5 plot --interval 0.5 --count 1000 --csv logs/dual.csv --prepare-trigger

# 1000-point plot history
py -m keithley6485.dual --ports COM4 COM5 plot --interval 0.5 --history 1000 --prepare-trigger
```

---

# 19. Technical Notes

- Keithley currents are internally represented in amperes.
- CSV current values are always saved in amperes.
- Current display units do not change saved numerical values.
- Individual timestamps use UTC.
- Dual acquisition is concurrent but not hardware-synchronized.
- A dual CSV row is written only after both readings complete.
- The delta current is Keithley 1 minus Keithley 2.
- Each plot has independent Y-axis scaling.
- `--interval` is a requested acquisition period.
- Measurement integration and filtering influence actual acquisition speed.
- CSV logging appends to existing files.
- Plot history does not limit logged measurements.
- The dual module uses the existing Keithley driver rather than duplicating instrument communication logic.

For the complete instrumentation project, see the [root README](../README.md).

---

## License

No license has been specified for this project.

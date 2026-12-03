# DECT NR+ Power Consumption Measurement with nRF9151 DK and PPK2

This project measures how the **beacon period** affects the power consumption of DECT NR+ devices. Two nRF9151 DKs are used: a **master (FT)** that sends beacons and a **slave (PT)** that scans for them. Each board is powered and measured by its own **Power Profiler Kit II (PPK2)**. A short pulse from the master marks the same moment in both recordings, so they can be put on a common time axis.

The full setup (flashing, wiring, PPK2 settings) is explained step by step in [`docs/GUIDE.docx`](docs/GUIDE.docx).

## Contents

```
├── dect_shell/                 Modified dect_shell firmware (nRF Connect SDK v3.4.0)
├── time_sync/
│   ├── 2000ms_beacon_period/
│   │   ├── codes/              ppk_align.py and the notebooks that run it
│   │   ├── graphs/             Saved aligned plots
│   │   └── data/               CSV recordings (not in the repo, see "Data")
│   ├── 4000ms_beacon_period/   Same layout
│   ├── 8000ms_beacon_period/   Same layout
│   ├── 16000ms_beacon_period/  Same layout
│   └── final_results/          Cumulative charge analysis and final figures
├── docs/GUIDE.docx             User guide
├── vs_commands.txt             dect_shell commands used in this project
└── requirements.txt            Python packages
```

Not every period folder has saved graphs; some recordings have not been plotted yet.

## Firmware (`dect_shell`)

The firmware is the `dect_shell` sample of the nRF Connect SDK. The changes for this project are:

| File | Change |
|---|---|
| `src/sync_pin.c` | New file. `sync_pulse()` drives **P0.02** (D2 on the DK) high for **200 ms**. It also adds three shell commands for testing the pin: `sync_pulse`, `sync_hi`, `sync_lo`. |
| `src/dect/mac/dect_phy_mac_shell.c` | Calls `sync_pulse()` right before the beacon starts, so `dect mac beacon_start` also sends the pulse. |
| `src/dect/mac/dect_phy_mac_cluster_beacon.c` | The beacon period is set in **one line** at the top of the file (see below). |
| `CMakeLists.txt` | Adds `src/sync_pin.c` to the build. |

**To change the beacon period**, edit this line in `dect_phy_mac_cluster_beacon.c` and flash the master again:

```c
#define BEACON_PERIOD_ENUM DECT_PHY_MAC_CLUSTER_BEACON_PERIOD_2000MS
```

Valid values: `_10MS`, `_50MS`, `_100MS`, `_500MS`, `_1000MS`, `_1500MS`, `_2000MS`, `_4000MS`, `_8000MS`, `_16000MS`, `_32000MS`.

**Build and flash:** open `dect_shell` in VS Code with nRF Connect, add a build configuration for `nrf9151dk/nrf9151/ns`, then click **Build** and **Flash** to both boards. When `desh:~$` appears in the terminal, the board is ready.

## Running a measurement

1. Start both PPK2 recordings in the Power Profiler app with logic channel **D1** enabled.
2. Type the commands below in the terminals of the boards, in this order:

```
slave:   dect mac beacon_scan -c 1665 -t 40 -D
master:  dect mac beacon_start -c 1665
slave:   dect mac rach_tx -d "test"
```

3. Stop both recordings and export them as CSV files (see "Data").

`dect mac beacon_start` also sends the 200 ms sync pulse, which marks t = 0 in both recordings.

| Command | Option | Meaning |
|---|---|---|
| `beacon_scan` (slave) | `-c 1665` | Channel to scan. Must be the same as the master's beacon channel. |
| | `-t 40` | **Scan duration in seconds** (default: 4 s). Change it to compare scan durations, e.g. `-t 20` for the `*_20s_listening` recordings. |
| | `-D` | Clears the neighbor storage, so results from an earlier scan are not reused. |
| `beacon_start` (master) | `-c 1665` | Beacon channel. Without `-c`, a free channel is selected automatically. |
| `rach_tx` (slave) | `-d "test"` | Sends the text `test` to the master over the random access channel (RACH). |

For all options, type `dect mac <command> -h` in the terminal or see [`vs_commands.txt`](vs_commands.txt).

## Data

The PPK2 recordings are **not stored in this repository**. Each CSV file is 120–330 MB (about 7 GB in total), and GitHub does not accept files larger than 100 MB.

Download link: **[PPK2 measurement data (v1.0-data)](https://github.com/ozceren/dect-nr-power-measurement/releases/tag/v1.0-data)**

The files follow this naming pattern:

```
<period>_<master|slave>_test_<N>.csv          e.g. 2000ms_master_test_1.csv
<period>_<master|slave>_<T>s_listening.csv    e.g. 2000ms_slave_20s_listening.csv
```

To record your own data, follow "Running a measurement", then **Export** each recording as CSV in the Power Profiler app. Make sure that the digital channels are included in the export, because the scripts look for the pulse in them.

## Setup

Install Python 3, then the packages:

```bash
pip install -r requirements.txt
```

The notebooks (`.ipynb`) can be opened in VS Code (Jupyter extension) or in Jupyter Notebook.

## How to use the scripts

### Loading the CSV files

All scripts take CSV **file paths**. A path is relative to the folder of the notebook you are running. You can either:

- copy the CSV files next to the notebook and use only the file name: `"2000ms_master_test_1.csv"`, or
- leave them in `data/` and write the relative path: `"../data/2000ms_master_test_1.csv"`.

Forward slashes (`/`) also work on Windows.

### 1. `ppk_align.py`: align master and slave recordings

This script finds the first rising edge of the pulse in both files, sets it as **t = 0** and plots the master and slave currents on the same time axis.

Run it from a notebook in the same folder (as in `codes/*.ipynb`):

```python
%run ppk_align.py ../data/2000ms_master_test_1.csv ../data/2000ms_slave_test_1.csv --ch 1
```

or from a terminal:

```bash
python ppk_align.py master.csv slave.csv --ch 1
```

The first file is always the **master**, the second the **slave**. Options:

| Option | Meaning |
|---|---|
| `--ch 1` | PPK2 logic channel that receives the pulse (D1). |
| `--xmin`, `--xmax` | Zoom the plot to this time range (ms, t = 0 is the pulse). |
| `--stats START END` | Prints average current, maximum current and charge for this window (ms) on both devices. |
| `--stats-master NAME START END` | Named window for the master only. Can be repeated. |
| `--stats-slave NAME START END` | Named window for the slave only. Can be repeated. |
| `--out aligned.csv` | Saves both currents on a common time grid as a CSV file. |

Example with statistics windows:

```python
%run ppk_align.py master.csv slave.csv --ch 1 --stats-master steady 4000 24000 --stats-slave sync -11000 9000
```

To save the plot, use the save button of the figure window, or save it into the `graphs/` folder.

### 2. Cumulative charge analysis (`final_results/`)

Both analyses integrate the current over time and print a table with the **total charge (mC)**, the **charge above the idle level** and the **average current (mA)**. They also draw a figure with three panels. Give at least two recordings to compare.

**Master, different beacon periods:** `beacon_cumulative_analysis_master.ipynb`

Run the first cell (it defines the functions), then edit and run the second cell:

```python
summary = plot_all_cumulative(
    files=["../2000ms_beacon_period/data/2000ms_master_test_1.csv",
           "../4000ms_beacon_period/data/4000ms_master_test_1.csv"],
    labels=["2000 ms", "4000 ms"],
    device_name="Master (FT)",
    save_filename="beacon_period_master.png",
    ch=1,
    t_max=45000,
)
```

Here t = 0 is the first beacon. The recordings are compared over the same number of complete beacon cycles, so different periods are compared fairly. `t_max` is the longest analysis window in ms.

**Slave, different scan durations:** `slave_scan_analysis.ipynb` (the same code is also available as `scan_cumulative_analysis.py`)

```python
summary = plot_scan_cumulative(
    files=["../2000ms_beacon_period/data/2000ms_slave_20s_listening.csv",
           "../2000ms_beacon_period/data/2000ms_slave_test_1.csv"],
    labels=["scan 20 s", "scan 40 s"],
    device_name="Slave (PT)",
    save_filename="scan_duration_slave.png",
    ch=1,
    t_max=60000,
)
```

Here t = 0 is the start of the scan, which is found automatically. The recordings are compared over the same time window. The scan duration of each recording is set with `-t` in `dect mac beacon_scan` (see "Running a measurement").

Useful extra parameters for both functions:

| Parameter | Meaning |
|---|---|
| `floor_mA` | Zero line for the "charge above idle" panel: `"auto"` (default), a value in mA, or `None`. |
| `supply_V` | Supply voltage (e.g. `3.7`); adds an energy column (mJ) to the table. |
| `beacon_thr` / `scan_thr` | Manual current threshold (mA) if beacons or the scan are not detected automatically. |

## Results

| Master: beacon period | Slave: scan duration |
|---|---|
| ![Master](time_sync/final_results/beacon_period_master.png) | ![Slave](time_sync/final_results/scan_duration_slave.png) |

The 8000 ms and 16000 ms recordings have not been compared yet.

## License

The `dect_shell` folder is based on the nRF Connect SDK sample and keeps Nordic Semiconductor's license (`LicenseRef-Nordic-5-Clause`).

## Author

Ceren Öz, 2026

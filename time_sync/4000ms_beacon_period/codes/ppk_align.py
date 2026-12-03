#!/usr/bin/env python3
"""
Aligns two PPK2 CSV recordings to a common GPIO pulse edge,
plots them on the same timeline and prints window-based statistics.

Statistics windows are named and defined per device, relative to the pulse
(t=0, in ms; negative values are before the pulse). You can define as many
windows as you want, and each one is computed in a single run.

Usage:
  python ppk_align.py master.csv slave.csv --ch 1
  python ppk_align.py master.csv slave.csv --ch 1 \
      --stats-slave sync -11000 9000 \
      --stats-master steady 4000 24000 \
      --stats-master burst 3800 4200

  --stats-master NAME START END   window applied to the master only (repeatable)
  --stats-slave  NAME START END   window applied to the slave only (repeatable)
  --stats START END               same window applied to both devices

Dependencies: pip install pandas numpy matplotlib
"""
import argparse
import re
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt


def load(path, ch):
    df = pd.read_csv(path)
    df.columns = [c.strip() for c in df.columns]

    tcol = next(c for c in df.columns if c.lower().startswith("timestamp"))
    icol = next(c for c in df.columns if c.lower().startswith("current"))

    # Digital channel: either a separate D<n> column or a single 'D0-D7' bitmask column
    dcol = f"D{ch}"
    if dcol in df.columns:
        d = (df[dcol].to_numpy() > 0).astype(int)
    else:
        mcol = next((c for c in df.columns if c.upper().startswith("D0-D")), None)
        if mcol is None:
            raise SystemExit(f"{path}: no digital column found. Columns: {list(df.columns)}")
        # The column holds a string like "10111111"; pandas may have read it as a number,
        # so read it as text and restore leading zeros
        s = df[mcol].astype(str).str.strip().str.zfill(8)
        print(f"[{path}] unique values in {mcol}: {s.unique()[:16]}")
        # The string is ordered left to right as D0, D1, ... D7
        d = (s.str[ch] == "1").to_numpy().astype(int)

    t = df[tcol].to_numpy(float)
    unit_t = re.search(r"\((.*?)\)", tcol)
    unit_t = unit_t.group(1).lower() if unit_t else "ms"
    t_ms = t * {"ms": 1.0, "s": 1000.0, "us": 1e-3, "µs": 1e-3}.get(unit_t, 1.0)

    i = df[icol].to_numpy(float)
    unit_i = re.search(r"\((.*?)\)", icol)
    unit_i = unit_i.group(1).lower() if unit_i else "ua"
    i_ma = i * {"ua": 1e-3, "µa": 1e-3, "ma": 1.0, "a": 1e3}.get(unit_i, 1e-3)

    edges = np.flatnonzero((d[1:] == 1) & (d[:-1] == 0)) + 1
    if len(edges) == 0:
        raise SystemExit(f"{path}: no rising edge found on channel {ch}. "
                         "Check the unique values printed above and change --ch.")

    t0 = t_ms[edges[0]]
    if len(edges) > 1:
        print(f"[{path}] {len(edges)} rising edges found, using the first one "
              f"(t={t0:.3f} ms). Others: {np.round(t_ms[edges[1:5]] - t0, 3)} ms")
    else:
        print(f"[{path}] pulse edge at t={t0:.3f} ms (raw time)")

    return t_ms - t0, i_ma


def window_stats(t, i, a, b):
    """Return (avg mA, max mA, charge mC, actual duration ms) or None if no data."""
    m = (t >= a) & (t <= b)
    if m.sum() < 2:
        return None
    dur_ms = t[m][-1] - t[m][0]
    avg = i[m].mean()
    return avg, i[m].max(), avg * dur_ms / 1000.0, dur_ms


def print_stats_table(rows):
    """rows: list of (device, name, start, end, result_or_None)"""
    print()
    print(f"{'Device':8s} {'Window':12s} {'Start(ms)':>11s} {'End(ms)':>11s} "
          f"{'Avg(mA)':>9s} {'Max(mA)':>9s} {'Charge(mC)':>11s} {'Duration(ms)':>13s}")
    print("-" * 90)
    for dev, name, a, b, res in rows:
        if res is None:
            print(f"{dev:8s} {name:12s} {a:11.1f} {b:11.1f}   no data in this window")
        else:
            avg, mx, q, dur = res
            print(f"{dev:8s} {name:12s} {a:11.1f} {b:11.1f} "
                  f"{avg:9.3f} {mx:9.3f} {q:11.4f} {dur:13.1f}")
    print()


def decimate(t, i, max_pts=400_000):
    if len(t) <= max_pts:
        return t, i, i
    k = len(t) // max_pts
    n = (len(t) // k) * k
    tt = t[:n].reshape(-1, k).mean(axis=1)
    ii = i[:n].reshape(-1, k).mean(axis=1)
    imax = i[:n].reshape(-1, k).max(axis=1)
    return tt, ii, imax


def to_windows(items):
    """Convert argparse lists [name, start, end] into (name, start, end) tuples."""
    out = []
    for name, a, b in items or []:
        try:
            out.append((name, float(a), float(b)))
        except ValueError:
            raise SystemExit(f"Invalid window {name} {a} {b}: START and END must be numbers (ms).")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("master")
    ap.add_argument("slave")
    ap.add_argument("--ch", type=int, default=1, help="digital channel the pulse is connected to (D<n>)")
    ap.add_argument("--xmin", type=float, default=None, help="ms (t=0 is the pulse)")
    ap.add_argument("--xmax", type=float, default=None, help="ms")
    ap.add_argument("--stats", nargs=2, type=float, metavar=("START", "END"),
                    help="statistics window (ms, relative to the pulse) applied to both devices")
    ap.add_argument("--stats-master", nargs=3, action="append", metavar=("NAME", "START", "END"),
                    help="named statistics window for the master only (ms); repeatable")
    ap.add_argument("--stats-slave", nargs=3, action="append", metavar=("NAME", "START", "END"),
                    help="named statistics window for the slave only (ms); repeatable")
    ap.add_argument("--out", help="output CSV aligned to a common time grid")
    args = ap.parse_args()

    tm, im = load(args.master, args.ch)
    ts, isl = load(args.slave, args.ch)

    # Collect windows per device
    win_master = to_windows(args.stats_master)
    win_slave = to_windows(args.stats_slave)
    if args.stats:
        a, b = args.stats
        win_master.append(("both", a, b))
        win_slave.append(("both", a, b))

    # Compute and print all statistics in one table
    rows = []
    for name, a, b in win_master:
        rows.append(("master", name, a, b, window_stats(tm, im, a, b)))
    for name, a, b in win_slave:
        rows.append(("slave", name, a, b, window_stats(ts, isl, a, b)))
    if rows:
        print_stats_table(rows)

    # Plot, shading each statistics window on its own device's axis
    fig, (ax1, ax2) = plt.subplots(2, 1, sharex=True, figsize=(14, 7))
    panels = (
        (ax1, tm, im, "Master", "tab:blue", win_master),
        (ax2, ts, isl, "Slave", "tab:orange", win_slave),
    )
    for ax, t, i, name, c, wins in panels:
        td, idm, idx = decimate(t, i)
        ax.plot(td, idx, color=c, alpha=0.3, lw=0.6)
        ax.plot(td, idm, color=c, lw=0.8, label=name)
        ax.axvline(0, color="k", ls="--", lw=0.8)
        for k, (wname, a, b) in enumerate(wins):
            ax.axvspan(a, b, color="gray", alpha=0.15)
            ax.text(a, 0.97 - 0.07 * (k % 3), f" {wname}", transform=ax.get_xaxis_transform(),
                    fontsize=8, va="top")
        ax.set_ylabel("mA")
        ax.legend(loc="upper right")
        ax.grid(alpha=0.3)
    ax2.set_xlabel("ms (t=0: pulse rising edge)")
    if args.xmin is not None or args.xmax is not None:
        ax2.set_xlim(args.xmin, args.xmax)
    fig.suptitle("Master / Slave - aligned to pulse")
    fig.tight_layout()
    plt.show()

    if args.out:
        lo = max(tm.min(), ts.min())
        hi = min(tm.max(), ts.max())
        step = min(np.median(np.diff(tm)), np.median(np.diff(ts)))
        grid = np.arange(lo, hi, step)
        out = pd.DataFrame({
            "t_ms": grid,
            "master_mA": np.interp(grid, tm, im),
            "slave_mA": np.interp(grid, ts, isl),
        })
        out.to_csv(args.out, index=False)
        print(f"Saved: {args.out} ({len(out)} rows)")


if __name__ == "__main__":
    main()
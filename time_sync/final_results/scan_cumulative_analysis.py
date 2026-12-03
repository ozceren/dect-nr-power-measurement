
#"Charge above idle" uses ONE common idle level (current outside the scan blocks, lowest of all
#recordings) as the zero line, so it is directly the extra charge caused by scanning.

import re
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt


# ------------------------------------------------------------------------------------------
# Loading
# ------------------------------------------------------------------------------------------
def _scale(colname, kind):
    m = re.search(r"\((.*?)\)", colname)
    u = m.group(1).lower() if m else ("ms" if kind == "t" else "ua")
    if kind == "t":
        return {"ms": 1.0, "s": 1000.0, "us": 1e-3, "µs": 1e-3}.get(u, 1.0)
    return {"ua": 1e-3, "µa": 1e-3, "ma": 1.0, "a": 1e3}.get(u, 1e-3)


def load_ppk(path, ch=1):
    """Return (t_ms, i_mA): time relative to the pulse rising edge, current in mA."""
    names = {c.strip(): c for c in pd.read_csv(path, nrows=0).columns}
    tname = next(c for c in names if c.lower().startswith("timestamp"))
    iname = next(c for c in names if c.lower().startswith("current"))
    sep = f"D{ch}"
    if sep in names:
        dname, mask = sep, False
    else:
        dname = next((c for c in names if c.upper().startswith("D0-D")), None)
        mask = True
        if dname is None:
            raise ValueError(f"{path}: no digital column. Columns: {list(names)}")

    df = pd.read_csv(path, usecols=[names[tname], names[iname], names[dname]],
                     dtype={names[dname]: "category"} if mask else None)
    t = df[names[tname]].to_numpy(np.float64) * _scale(tname, "t")
    i = (df[names[iname]].to_numpy(np.float64) * _scale(iname, "i")).astype(np.float32)

    if mask:   # "D0-D7" column holds a string like "01000000", left to right = D0..D7
        cat = df[names[dname]]
        flags = np.array([str(c).strip().zfill(8)[ch] == "1" for c in cat.cat.categories])
        codes = cat.cat.codes.to_numpy()
        d = np.where(codes >= 0, flags[np.clip(codes, 0, None)], False)
    else:
        d = df[names[dname]].to_numpy() > 0

    edges = np.flatnonzero(d[1:] & ~d[:-1]) + 1
    if len(edges) == 0:
        raise ValueError(f"{path}: no rising edge on channel {ch}")
    return t - t[edges[0]], i


# ------------------------------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------------------------------
def _bins(t, i, bin_ms=100):
    dt = float(np.median(np.diff(t[:100000])))
    k = max(1, int(round(bin_ms / dt)))
    n = len(i) // k
    m = i[:n * k].reshape(n, k).mean(axis=1, dtype=np.float64)
    tb = t[:n * k].reshape(n, k).mean(axis=1)
    return tb, m, bin_ms


def find_scan(t, i, thr=None, bin_ms=100, merge_gap_ms=300):
    """Find the scan block = the longest high-current plateau.
    Returns (start_ms, end_ms, threshold_mA); times are relative to the pulse.
    Threshold: halfway between the 5th and 95th percentile of the 100 ms averages (or scan_thr)."""
    tb, m, bw = _bins(t, i, bin_ms)
    if thr is None:
        thr = 0.5 * (np.percentile(m, 5) + np.percentile(m, 95))
    hi = m > thr
    if not hi.any():
        raise ValueError("no scan block found; pass scan_thr=<mA>")
    # runs of True, merging short dips (<= merge_gap_ms)
    edges = np.flatnonzero(np.diff(np.concatenate(([0], hi.astype(int), [0]))))
    starts, ends = edges[0::2], edges[1::2]           # [start, end) in bins
    runs = [[starts[0], ends[0]]]
    for s, e in zip(starts[1:], ends[1:]):
        if (s - runs[-1][1]) * bw <= merge_gap_ms:
            runs[-1][1] = e
        else:
            runs.append([s, e])
    s, e = max(runs, key=lambda r: r[1] - r[0])
    if s == 0:
        print("warning: the recording starts inside the scan block; scan start is not reliable")
    if e >= len(m):
        print("warning: the recording ends inside the scan block; scan end is not reliable")
    return float(tb[s] - bw / 2), float(tb[min(e, len(tb)) - 1] + bw / 2), float(thr)


def idle_level(t, i, scan_a, scan_b, margin_ms=1000):
    """Median current outside the scan block (with a margin around it)."""
    tb, m, _ = _bins(t, i)
    out = (tb < scan_a - margin_ms) | (tb > scan_b + margin_ms)
    if out.sum() < 5:
        return float("nan")
    return float(np.median(m[out]))


def decimate(x, y, n=4000):
    step = max(1, len(x) // n)
    return x[::step], y[::step]


# ------------------------------------------------------------------------------------------
# Main function
# ------------------------------------------------------------------------------------------
def plot_scan_cumulative(files, labels, device_name, save_filename=None, ch=1, t_max=60000,
                         window_ms=None, floor_mA="auto", scan_thr=None, supply_V=None, avg_skip_ms=1000,
                         show=True):
    """Compare slave recordings with different scan durations (any number of files).

    t_max      longest analysis window after the scan start (ms).
    window_ms  force the window length (ms) instead of "longest window all recordings cover".
    floor_mA   zero line of the "charge above idle" panel: "auto" (idle outside the scan blocks,
               lowest of all recordings), a number in mA, or None (no subtraction).
    scan_thr   manual threshold (mA) for scan detection if the automatic one fails.
    supply_V   optional supply voltage; adds an energy column (mJ).
    avg_skip_ms  the running-average panel starts this long after the scan start (hides the
               meaningless first samples, where the average divides by a tiny time).
    Returns a DataFrame with one row per recording."""
    assert len(files) == len(labels) and len(files) >= 2, "give at least two files and labels"

    # 1) load, find the scan --------------------------------------------------------------
    runs = []
    for f, lab in zip(files, labels):
        t, i = load_ppk(f, ch)
        a, b, thr = find_scan(t, i, scan_thr)
        idle = idle_level(t, i, a, b)
        runs.append({"file": f, "label": lab, "t": t, "i": i, "a": a, "b": b, "idle": idle})
        print(f"{lab}: scan {a/1000:.2f} s -> {b/1000:.2f} s after the pulse "
              f"(duration {(b-a)/1000:.2f} s, threshold {thr:.1f} mA), idle {idle:.3f} mA")

    # 2) common window after the scan start -----------------------------------------------
    avail = min(r["t"][-1] - r["a"] for r in runs)
    D = float(window_ms) if window_ms else min(avail, float(t_max))
    if D > avail:
        raise ValueError(f"window {D:.0f} ms is longer than the shortest recording after the scan "
                         f"start ({avail:.0f} ms)")
    longest = max(r["b"] - r["a"] for r in runs)
    if D < longest:
        print(f"warning: the window ({D/1000:.1f} s) is shorter than the longest scan "
              f"({longest/1000:.1f} s); the longest scan is cut off")
    print(f"analysis window: {D/1000:.1f} s after the scan start")

    # 3) floor (zero line) ----------------------------------------------------------------
    if floor_mA == "auto":
        floor = float(np.nanmin([r["idle"] for r in runs]))
        print(f"floor (idle outside the scan, common): {floor:.3f} mA")
    elif floor_mA is None:
        floor = 0.0
    else:
        floor = float(floor_mA)

    # 4) cumulative charge from the scan start --------------------------------------------
    rows = []
    for r in runs:
        t, i = r["t"], r["i"]
        a_i, b_i = np.searchsorted(t, r["a"]), np.searchsorted(t, r["a"] + D)
        tt = t[a_i:b_i]
        dt = np.diff(tt, prepend=tt[0])                                   # ms per sample
        cur = i[a_i:b_i].astype(np.float64)
        gross = np.cumsum(cur * dt / 1000.0)                              # mC
        excess = np.cumsum((cur - floor) * dt / 1000.0)
        x = tt - r["a"]
        scan_ms = r["b"] - r["a"]
        s_end = min(scan_ms, D)
        q_scan = float(np.interp(s_end, x, gross))                        # charge during the scan
        x_ = x[1:]
        avg_curve = gross[1:] / (x_ / 1000.0)                             # mA, running average
        r.update(x=x, gross=gross, excess=excess, x_=x_, avg_curve=avg_curve, scan_ms=scan_ms)
        rows.append({
            "label": r["label"], "file": r["file"],
            "scan_start_ms": round(r["a"], 0),
            "scan_duration_s": round(scan_ms / 1000, 2),
            "scan_in_window_s": round(s_end / 1000, 2),
            "scan_complete": bool(scan_ms <= D and r["b"] < r["t"][-1] - 200),
            "scan_avg_mA": round(q_scan / (s_end / 1000.0), 3),
            "idle_mA": round(r["idle"], 3), "floor_mA": round(floor, 3),
            "window_s": round(D / 1000, 1),
            "avg_current_mA": round(float(gross[-1] / (x[-1] / 1000.0)), 3),
            "gross_charge_mC": round(float(gross[-1]), 2),
            "charge_above_floor_mC": round(float(excess[-1]), 2),
            "above_floor_per_scan_s_mC": round(float(excess[-1]) / (s_end / 1000.0), 3),
        })
        if supply_V:
            rows[-1]["energy_mJ"] = round(float(gross[-1]) * supply_V, 1)

    table = pd.DataFrame(rows)
    if not table["scan_complete"].all():
        bad = ", ".join(table.loc[~table["scan_complete"], "label"])
        print(f"WARNING: the scan is NOT fully inside the window/recording for: {bad}. "
              "Their charge covers only part of the scan; do not compare them as full scans.")
    ref_avg = table["avg_current_mA"].iloc[0]
    table["diff_vs_first_%"] = ((table["avg_current_mA"] - ref_avg) / ref_avg * 100).round(2)

    # 5) figure ----------------------------------------------------------------------------
    colors = plt.rcParams["axes.prop_cycle"].by_key()["color"]
    fig, (ax1, ax2, ax3) = plt.subplots(3, 1, figsize=(10, 12), sharex=True)
    for k_, r in enumerate(runs):
        c = colors[k_ % len(colors)]
        row = rows[k_]
        ax1.plot(*decimate(r["x"], r["gross"]), lw=2, color=c,
                 label=f"{device_name} - {r['label']}  (final {row['gross_charge_mC']:.0f} mC)")
        ax2.plot(*decimate(r["x"], r["excess"]), lw=2, color=c,
                 label=f"{device_name} - {r['label']}  (final {row['charge_above_floor_mC']:.1f} mC)")
        keep = r["x_"] >= avg_skip_ms
        ax3.plot(*decimate(r["x_"][keep], r["avg_curve"][keep]), lw=2, color=c,
                 label=f"{device_name} - {r['label']}  ({row['avg_current_mA']:.2f} mA)")
        for ax in (ax1, ax2, ax3):                       # scan end marker
            if r["scan_ms"] <= D:
                ax.axvline(r["scan_ms"], color=c, ls=":", lw=1.2)

    ax1.set_ylabel("Cumulative charge (mC)")
    ax1.set_title("Gross cumulative charge (dotted line = end of the scan)")
    flo = "idle" if floor_mA is not None else "zero"
    ax2.set_ylabel(f"Charge above {flo} (mC)")
    ax2.set_title("Cumulative charge above the idle level outside the scan"
                  if floor_mA == "auto" else "Cumulative charge above the chosen floor")
    ax3.set_ylabel("Average current (mA)")
    ax3.set_title("Running average current since the scan start (first %.1f s hidden)" % (avg_skip_ms / 1000))
    ax3.set_xlabel("Time since the scan start (ms)")
    for ax, loc in ((ax1, "upper left"), (ax2, "upper left"), (ax3, "lower right")):
        ax.legend(loc=loc)
        ax.grid(True, ls="--", alpha=0.7)
    ax3.set_xlim(0, D)
    fig.tight_layout()
    if save_filename:
        fig.savefig(save_filename, dpi=300, bbox_inches="tight")
        print(f"figure saved: {save_filename}")
    if show:
        plt.show()
    plt.close(fig)

    print()
    print(table.to_string(index=False))
    return table

"""Figures for calib_montecarlo.py (reads results/calib_montecarlo.csv, 20 dB rows).

    results/calib_channel_errors.{pdf,png}   gain, phase and position errors:
        top row RMSE (uncorrelated sources), bottom row resolution probability (coherent sources)
        for complex MUSIC (float), the bit-exact Tier 3 chain, and Tier 3 after compensation
        with the true calibration matrix.
    results/calib_coupling.{pdf,png}         mutual coupling at phase 0 deg (real), 45 and
        90 deg (complex): Tier 3 solid, Tier 3 compensated dashed.

Usage:  python calib_plot.py
"""

import csv

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

SNR = 20
C1, C2, C3 = "#257de0", "#f47230", "#00b894"
INK, GRID = "#333333", "#e5e5e5"


def load():
    with open("results/calib_montecarlo.csv") as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        for k, v in r.items():
            if k not in ("error", "coherent", "coupling_phase_deg"):
                r[k] = float(v)
        r["coherent"] = r["coherent"] == "True"
    return [r for r in rows if r["snr_db"] == SNR]


def series(rows, kind, coherent, key, phase=None):
    sel = [r for r in rows if r["error"] == kind and r["coherent"] == coherent
           and (phase is None or float(r["coupling_phase_deg"]) == phase)]
    return [r["level"] for r in sel], [r[key] for r in sel]


def style(ax):
    ax.grid(True, color=GRID, lw=0.6)
    ax.set_axisbelow(True)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#999999")
    ax.tick_params(colors=INK, labelsize=8)


def channel_figure(rows):
    panels = [("gain", "Gain error std (dB)"), ("phase", "Phase error std (deg)"),
              ("position", "Position error std (wavelengths)")]
    # Tier 3 first, complex MUSIC on top with hollow markers: they coincide in some panels.
    methods = [("rmse_tier3", "res_tier3", "Tier 3 bit-exact (FPGA)", C2, "s", "-"),
               ("rmse_complex", "res_complex", "Complex MUSIC (float)", C1, "o", "-"),
               ("rmse_tier3_comp", "res_tier3_comp", "Tier 3, compensated (true M)", C3, "^", "--")]
    fig, axs = plt.subplots(2, 3, figsize=(10, 5.6), constrained_layout=True)
    for j, (kind, xlabel) in enumerate(panels):
        for rk, sk, label, col, mk, ls in methods:
            if kind == "position" and rk.endswith("_comp"):
                continue
            kw = dict(mfc="white", lw=1.2, ms=6) if rk == "rmse_complex" else dict(lw=2, ms=5)
            x, y = series(rows, kind, False, rk)
            axs[0, j].plot(x, y, color=col, marker=mk, ls=ls, label=label, **kw)
            x, y = series(rows, kind, True, sk)
            axs[1, j].plot(x, y, color=col, marker=mk, ls=ls, label=label, **kw)
        axs[1, j].set_xlabel(xlabel, color=INK, fontsize=9)
        axs[1, j].set_ylim(0, 1.03)
        for ax in axs[:, j]:
            style(ax)
    axs[0, 0].set_ylabel("RMSE (deg), uncorrelated", color=INK, fontsize=9)
    axs[1, 0].set_ylabel("Resolution probability, coherent", color=INK, fontsize=9)
    axs[0, 0].legend(fontsize=8, frameon=False)
    fig.suptitle(f"Channel errors, sources -10/5 deg, M = 128, SNR {SNR} dB, 200 trials per point",
                 fontsize=10, color=INK)
    for ext in ("pdf", "png"):
        fig.savefig(f"results/calib_channel_errors.{ext}", dpi=150)


def coupling_figure(rows):
    fig, axs = plt.subplots(1, 2, figsize=(9, 3.6), constrained_layout=True)
    for phase, col, mk in ((0.0, C1, "o"), (45.0, C2, "s"), (90.0, C3, "^")):
        name = "real" if phase == 0 else "complex"
        for ax, coh, key in ((axs[0], False, "rmse"), (axs[1], True, "res")):
            x, y = series(rows, "coupling", coh, f"{key}_tier3", phase)
            ax.plot(x, y, color=col, marker=mk, ms=5, lw=2,
                    label=f"Tier 3, phase {phase:g} deg ({name})")
            x, y = series(rows, "coupling", coh, f"{key}_tier3_comp", phase)
            ax.plot(x, y, color=col, marker=mk, ms=4, lw=1.5, ls="--", mfc="white",
                    label=f"compensated, phase {phase:g} deg")
    axs[0].set_ylabel("RMSE (deg), uncorrelated", color=INK, fontsize=9)
    axs[1].set_ylabel("Resolution probability, coherent", color=INK, fontsize=9)
    axs[1].set_ylim(0, 1.03)
    for ax in axs:
        ax.set_xlabel("Adjacent-element coupling magnitude rho", color=INK, fontsize=9)
        style(ax)
    axs[0].legend(fontsize=7, frameon=False)
    fig.suptitle(f"Mutual coupling C_t x C_r, SNR {SNR} dB, 200 trials per point",
                 fontsize=10, color=INK)
    for ext in ("pdf", "png"):
        fig.savefig(f"results/calib_coupling.{ext}", dpi=150)


if __name__ == "__main__":
    r = load()
    channel_figure(r)
    coupling_figure(r)

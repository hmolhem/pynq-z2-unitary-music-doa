"""First Monte Carlo study of array calibration errors and mutual coupling (bit-exact Tier 3).

Scene (same as the paper): 8-element virtual ULA from 2 Tx x 4 Rx, sources at -10 and 5 deg,
M = 128 snapshots, equal-power circular complex Gaussian sources (uniformly random relative
phase in the coherent case), SNR 10 and 20 dB, 2-deg resolution criterion. The data are
generated with the erroneous array (array_errors.PerturbedArray); every estimator uses the
ideal array model, as the FPGA does with its steering ROM.

One error type at a time (sensitivity sweeps):
    gain      std of the per-channel gain error, dB            0, 0.25, 0.5, 1, 2
    phase     std of the per-channel phase error, deg          0, 1, 2, 5, 10, 20
    position  std of the per-element position error, lambda    0, 0.005, 0.01, 0.02, 0.05
    coupling  adjacent-element coupling rho (fixed matrix,     0, 0.05, 0.1, 0.2, 0.3
              array_errors.coupling_pair) at phase 0 (real),
              45 and 90 deg (complex)
Gain, phase and position errors are drawn per physical Tx and Rx channel, a new array for
every trial (an ensemble of arrays built to the given tolerance). Coupling is the same matrix
in every trial.

Estimators: complex MUSIC (float), unitary MUSIC (float, 4 Jacobi sweeps), the bit-exact
Tier 3 chain (= FPGA output), and Tier 3 after compensation with the true calibration matrix
(x -> M^-1 x on the ARM; an upper bound for any estimated M; not applicable to position errors).

Common random numbers: for a given (SNR, coherent) pair every sweep and every level uses the
same data seed default_rng(SEED + 10 * snr_index + coherent) and the same error seed (+5), so
all level-0 rows are identical and differences between levels come from the error level, not
from a new noise draw.

Usage:  python calib_montecarlo.py [n_trials]        (default 200, about 3 minutes)
Output: results/calib_montecarlo.csv
"""

import csv
import os
import sys

import numpy as np

from array_errors import PerturbedArray, centro_asymmetry, compensate, coupling_pair, draw_errors
from chain_bitexact import tier3_doa
from doa_golden import MimoArray, complex_music_doa, simulate_snapshots, unitary_music_doa

ARR = MimoArray()
GRID = np.arange(-90.0, 90.0 + 1e-9, 1.0)
TRUE = np.array([-10.0, 5.0])
M = 128
SNRS = [10, 20]
TOL = 2.0
SEED = 11000

SWEEPS = (
    [("gain", 0.0, s, dict(gain_db=s)) for s in (0, 0.25, 0.5, 1, 2)]
    + [("phase", 0.0, s, dict(phase_deg=s)) for s in (0, 1, 2, 5, 10, 20)]
    + [("position", 0.0, s, dict(pos_wl=s)) for s in (0, 0.005, 0.01, 0.02, 0.05)]
    + [("coupling", ph, r, dict(coupling=coupling_pair(r, ph)))
       for ph in (0.0, 45.0, 90.0) for r in (0, 0.05, 0.1, 0.2, 0.3)]
)
METHODS = ("complex", "unitary", "tier3", "tier3_comp")


def wilson(k: int, n: int, z: float = 1.96):
    """95 % Wilson score interval of a binomial proportion."""
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def errors(est) -> np.ndarray:
    est = np.sort(np.asarray(est, float))
    if est.size != 2:                      # missing peak: count as far off
        est = np.resize(est, 2) if est.size else np.array([90.0, 90.0])
    return est - TRUE


def run_point(kind, kwargs, snr_i, snr, coherent, n_trials):
    rng_data = np.random.default_rng(SEED + 10 * snr_i + int(coherent))
    rng_err = np.random.default_rng(SEED + 10 * snr_i + int(coherent) + 5)
    err = {m: [] for m in METHODS}
    asym = []
    for _ in range(n_trials):
        pa = PerturbedArray(ARR, draw_errors(ARR, rng_err, **kwargs))
        x = simulate_snapshots(pa, TRUE, snr, M, rng_data, coherent=coherent)
        mcal = pa.calibration_matrix()
        asym.append(centro_asymmetry(mcal))
        err["complex"].append(errors(complex_music_doa(x, ARR, 2, GRID)))
        err["unitary"].append(errors(unitary_music_doa(x, ARR, 2, GRID, n_sweeps=4)))
        err["tier3"].append(errors(tier3_doa(x)))
        if kind != "position":
            err["tier3_comp"].append(errors(tier3_doa(compensate(x, mcal))))
    row = dict(centro_asym=float(np.mean(asym)))
    for k, e in err.items():
        if not e:
            row[f"rmse_{k}"] = row[f"res_{k}"] = float("nan")
            continue
        e = np.array(e)
        ok = int(np.sum(np.all(np.abs(e) < TOL, axis=1)))
        row[f"rmse_{k}"] = float(np.sqrt(np.mean(e ** 2)))
        row[f"res_{k}"] = ok / n_trials
        if k == "tier3":
            row["res_tier3_lo"], row["res_tier3_hi"] = wilson(ok, n_trials)
            row["bias1_tier3"], row["bias2_tier3"] = (float(v) for v in e.mean(axis=0))
    return row


def main(n_trials: int):
    rows = []
    for coherent in (False, True):
        for snr_i, snr in enumerate(SNRS):
            for kind, cphase, level, kwargs in SWEEPS:
                r = dict(error=kind, coupling_phase_deg=cphase if kind == "coupling" else "",
                         level=level, coherent=coherent, snr_db=snr, trials=n_trials)
                r.update(run_point(kind, kwargs, snr_i, snr, coherent, n_trials))
                rows.append(r)
                print(f"{'coh' if coherent else 'unc'} {snr:2d} dB {kind:8s} "
                      f"{(str(int(cphase)) + 'deg') if kind == 'coupling' else '':6s} {level:6g}  "
                      f"asym {r['centro_asym']:.3f}  RMSE c/u/t3/t3c {r['rmse_complex']:.3f}/"
                      f"{r['rmse_unitary']:.3f}/{r['rmse_tier3']:.3f}/{r['rmse_tier3_comp']:.3f}  "
                      f"res c/u/t3/t3c {r['res_complex']:.3f}/{r['res_unitary']:.3f}/"
                      f"{r['res_tier3']:.3f}/{r['res_tier3_comp']:.3f}  "
                      f"bias t3 {r['bias1_tier3']:+.3f}/{r['bias2_tier3']:+.3f}", flush=True)
    os.makedirs("results", exist_ok=True)
    with open("results/calib_montecarlo.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 200)

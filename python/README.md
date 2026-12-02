# Golden model: real-valued (unitary) PCA/MUSIC DOA

Bit-traceable Python reference for the PYNQ-Z2 accelerator. Each function maps
to one hardware stage and takes a quantizer hook, so the same code is both the
floating-point reference and the fixed-point word-length model.

| Stage | Function | HW block |
|---|---|---|
| Virtual-array data | `MimoArray`, `simulate_snapshots` | ARM / test vectors |
| Frame scaling | `normalize_frame` | ARM (before DMA) |
| Unitary transform + real SCM | `real_valued_scm` | PL kernel 1 |
| PCA (EVD) | `jacobi_evd` (fixed sweeps) | PL kernel 2 |
| MUSIC denominator | `music_spectrum_signal_subspace` | PL kernel 3 |
| Peak search + refine | `find_peaks` | PL kernel 3 / ARM |

Bit-true models (must match the HLS output bit for bit):

| File | Purpose |
|---|---|
| `scm_bitexact.py` | Integer-exact model of `hls/scm` |
| `gen_scm_vectors.py` | Writes the `hls/scm/tb` test vectors and cross-checks against the float model |
| `jacobi_bitexact.py` | Integer-exact model of `hls/jacobi` (CORDIC angle and rotation, fixed-point updates) |
| `gen_jacobi_vectors.py` | Writes the `hls/jacobi/tb` test vectors, reports accuracy against `eigh` |
| `chain_bitexact.py` | Tier 2 chain: bit-exact SCM + Jacobi, MUSIC in float (what the board returns) |
| `sweep_tier2_chain.py` | Monte Carlo: Tier 2 chain vs float -> `results/tier2_chain_vs_float.csv` |
| `music_bitexact.py` | Integer-exact model of `hls/music` (steering ROM, MUSIC denominator, peak search) |
| `gen_music_vectors.py` | Writes `hls/music/music_rom.h` and the `hls/music/tb` test vectors |
| `sweep_tier3_chain.py` | Monte Carlo: whole estimator in fixed point vs float -> `results/tier3_chain_vs_float.csv` |
| `phase_sweep.py` | Coherent sources: resolution probability of the bit-exact Tier 3 chain vs. relative phase (0, 10, 20 dB; 100 trials per point, fixed seeds) -> `results/phase_sweep.csv`, `.pdf`, `.png` |
| `second_scene.py` | Second scene: sources at 20 and 28 deg (8 deg apart, off broadside), complex / unitary float / bit-exact Tier 3, uncorrelated and coherent, -5..20 dB, 200 trials, two-source CRB, and a 0.01-deg-grid diagnostic for the refinement bias -> `results/second_scene.csv` |
| `dse_cordic.py` | CORDIC iterations (12-24) vs eigenvalue error and DOA accuracy -> `results/dse_cordic.csv` |
| `dse_wordlength.py` | Word lengths scaled from configuration B (6-16-bit input) vs DOA accuracy -> `results/dse_wordlength.csv` |
| `array_errors.py` | Array calibration errors (per-channel gain, phase, position) and mutual coupling `C_t kron C_r`; centro-symmetry check; compensation `x -> M^-1 x` |
| `calib_montecarlo.py` | First calibration study: one error type at a time through complex MUSIC, unitary float, bit-exact Tier 3 and Tier 3 compensated (true M); 10/20 dB, 200 trials, common random numbers -> `results/calib_montecarlo.csv` (see [docs/calibration_study.md](../docs/calibration_study.md)) |
| `calib_plot.py` | Figures of the 20 dB rows -> `results/calib_channel_errors.{pdf,png}`, `results/calib_coupling.{pdf,png}` |

## Run

```bash
python -m pytest -q          # 25 tests
python sweep_rmse.py 200     # Monte Carlo sweep -> results/
```

Requirements: numpy, matplotlib (pytest for tests).

## First results (200 trials/point, N=8, M=128, DOAs -10/5 deg)

- Uncorrelated sources: unitary MUSIC with Jacobi matches complex MUSIC (numpy
  `eigh`); both fixed-point configurations are indistinguishable from float.
- Coherent sources: complex MUSIC resolves the pair in only 13-26 % of trials;
  unitary MUSIC (implicit forward-backward averaging) reaches 93-98 % at
  SNR >= 5 dB.
- Jacobi: 4 sweeps reach the fixed-point quantization floor -> use 4, not 6.
- Even the 12-bit input / 18-bit Jacobi configuration shows no accuracy loss,
  so the word-length DSE should explore narrower formats to find the knee.

import numpy as np

from array_errors import (
    PerturbedArray, centro_asymmetry, compensate, coupling_pair, draw_errors,
    ideal_errors, toeplitz_coupling,
)
from chain_bitexact import tier3_doa
from doa_golden import MimoArray, simulate_snapshots, unitary_matrix

ARR = MimoArray()
GRID = np.arange(-90.0, 90.0 + 1e-9, 1.0)


def test_ideal_errors_reproduce_ideal_array():
    pa = PerturbedArray(ARR, ideal_errors(ARR))
    assert np.allclose(pa.steering(GRID), ARR.steering(GRID), atol=1e-12)
    x0 = simulate_snapshots(ARR, [-10, 5], 10, 128, np.random.default_rng(3))
    x1 = simulate_snapshots(pa, [-10, 5], 10, 128, np.random.default_rng(3))
    assert np.allclose(x0, x1, atol=1e-12)


def test_zero_sigma_draw_is_ideal():
    err = draw_errors(ARR, np.random.default_rng(1))
    pa = PerturbedArray(ARR, err)
    assert np.allclose(pa.steering(GRID), ARR.steering(GRID), atol=1e-12)


def test_toeplitz_coupling_is_banded_symmetric_persymmetric():
    c = toeplitz_coupling([1, 0.2 + 0.1j, 0.05], 4)
    j = np.fliplr(np.eye(4))
    assert np.allclose(c, c.T)
    assert np.allclose(j @ c @ j, c)
    assert c[0, 3] == 0 and c[0, 2] == 0.05


def test_real_coupling_keeps_centrosymmetry_complex_breaks_it():
    q = unitary_matrix(ARR.n_virtual)
    for phase, keeps in ((0.0, True), (180.0, True), (60.0, False), (90.0, False)):
        pa = PerturbedArray(ARR, draw_errors(ARR, np.random.default_rng(0),
                                             coupling=coupling_pair(0.2, phase)))
        m = pa.calibration_matrix()
        b = q.conj().T @ pa.steering(GRID)
        assert (centro_asymmetry(m) < 1e-12) == keeps
        assert (np.max(np.abs(b.imag)) < 1e-12) == keeps


def test_random_phase_errors_break_centrosymmetry():
    pa = PerturbedArray(ARR, draw_errors(ARR, np.random.default_rng(2), phase_deg=5.0))
    assert centro_asymmetry(pa.calibration_matrix()) > 1e-3


def test_common_random_numbers_across_levels():
    e1 = draw_errors(ARR, np.random.default_rng(5), phase_deg=1.0)
    e2 = draw_errors(ARR, np.random.default_rng(5), phase_deg=4.0)
    assert np.allclose(np.angle(e2.rx_gain), 4 * np.angle(e1.rx_gain))


def test_kronecker_steering_matches_virtual_positions():
    err = draw_errors(ARR, np.random.default_rng(4), pos_wl=0.02)
    pa = PerturbedArray(ARR, err)
    p = ((ARR.tx_positions + err.tx_dpos)[:, None] + (ARR.rx_positions + err.rx_dpos)[None, :]).ravel()
    p = p - (ARR.tx_positions[:, None] + ARR.rx_positions[None, :]).ravel().mean()
    a = np.exp(1j * 2 * np.pi * np.outer(p, np.sin(np.deg2rad(GRID))))
    assert np.allclose(pa.steering(GRID), a, atol=1e-12)


def test_compensation_with_true_matrix_restores_tier3_estimate():
    err = draw_errors(ARR, np.random.default_rng(6), gain_db=1.0, phase_deg=10.0,
                      coupling=coupling_pair(0.3, 60.0))
    pa = PerturbedArray(ARR, err)
    rng = np.random.default_rng(7)
    x = simulate_snapshots(pa, [-10, 5], 30, 128, rng)
    est = tier3_doa(compensate(x, pa.calibration_matrix()))
    assert np.max(np.abs(np.sort(est) - [-10, 5])) < 0.2

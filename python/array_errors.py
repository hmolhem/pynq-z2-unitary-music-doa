"""
array_errors.py -- Array calibration errors and mutual coupling for the MIMO virtual ULA.

The estimator (all tiers) assumes the ideal virtual steering vector a(theta) of
doa_golden.MimoArray. A real array differs from it in three ways, modelled here per
physical channel of the 2 Tx x 4 Rx array:

    gain and phase errors   g = 10^(dg/20) exp(j dphi)    one per Tx and per Rx channel
    position errors         p_true = p_ideal + dp           along the array axis, wavelengths
    mutual coupling         C   banded symmetric Toeplitz   one matrix at Tx, one at Rx

Signal path (Rx side): plane wave -> antennas couple (C_r) -> receiver chain (G_r), so the
received vector is G_r C_r a_r. The Tx side is the same by reciprocity (C_t symmetric):
G_t C_t a_t. The virtual array is the Kronecker product (index = t * n_rx + r, which is the
element order of MimoArray.virtual_positions):

    a_err(theta) = (G_t kron G_r) (C_t kron C_r) (a_t(theta; p_t) kron a_r(theta; p_r))
                 =  M a(theta; p),         M = G C  (the 8 x 8 calibration matrix)

Gain, phase and coupling are angle-independent and live in M; position errors are angle
dependent and cannot be absorbed into M.

Centro-symmetry. The unitary (real-valued) processing needs J a = conj(a), J the exchange
matrix. M a keeps this property iff J M J = conj(M). A symmetric Toeplitz matrix is
persymmetric (J C J = C), so coupling keeps it iff C is real; C_t kron C_r inherits this.
Random complex channel gains break it, and so does complex coupling: the backward half of
the forward-backward average then sees conj(M) instead of M, which spreads the signal
subspace. `centro_asymmetry` measures the departure.

Compensation (`compensate`) multiplies the data by M^-1 before the estimator, i.e. on the
ARM before DMA (an 8 x 8 complex matrix-vector product per snapshot). With the true M it
removes gain, phase and coupling errors exactly and leaves only noise colouring; position
errors remain.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from doa_golden import MimoArray


# ---------------------------------------------------------------------------
# Coupling matrices
# ---------------------------------------------------------------------------
def toeplitz_coupling(coeffs, n: int) -> np.ndarray:
    """Banded symmetric Toeplitz coupling matrix, first row [c0, c1, ..., 0, ...].

    coeffs[0] is normally 1 (self term); coefficients beyond len(coeffs) are zero.
    """
    c = np.zeros(n, dtype=complex)
    k = min(len(coeffs), n)
    c[:k] = np.asarray(coeffs, dtype=complex)[:k]
    i = np.arange(n)
    return c[np.abs(i[:, None] - i[None, :])]


def coupling_pair(rho: float, phase_deg: float, array: MimoArray = MimoArray()):
    """Default coupling model used by the Monte Carlo study: (C_t, C_r).

    Rx (spacing d = lambda/2):     first row [1, c, c/2]          c = rho exp(j phase)
    Tx (spacing n_rx d = 2 lambda): first row [1, c/4]            weaker, elements 4x farther

    phase_deg = 0 (or 180) gives real coupling (centro-symmetry kept); any other phase
    gives complex coupling (centro-symmetry broken). rho is the adjacent-element coupling
    magnitude (rho = 0.1 is -20 dB, rho = 0.3 is about -10.5 dB).
    """
    c = rho * np.exp(1j * np.deg2rad(phase_deg))
    return (toeplitz_coupling([1.0, c / 4], array.n_tx),
            toeplitz_coupling([1.0, c, c / 2], array.n_rx))


# ---------------------------------------------------------------------------
# One realization of a non-ideal array
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ArrayErrors:
    """Errors of one physical array. Gains are complex factors; positions in wavelengths."""

    tx_gain: np.ndarray
    rx_gain: np.ndarray
    tx_dpos: np.ndarray
    rx_dpos: np.ndarray
    c_tx: np.ndarray
    c_rx: np.ndarray


def ideal_errors(array: MimoArray = MimoArray()) -> ArrayErrors:
    return ArrayErrors(np.ones(array.n_tx, complex), np.ones(array.n_rx, complex),
                       np.zeros(array.n_tx), np.zeros(array.n_rx),
                       np.eye(array.n_tx, dtype=complex), np.eye(array.n_rx, dtype=complex))


def draw_errors(
    array: MimoArray,
    rng: np.random.Generator,
    gain_db: float = 0.0,
    phase_deg: float = 0.0,
    pos_wl: float = 0.0,
    coupling: tuple | None = None,
) -> ArrayErrors:
    """Draw one array realization: zero-mean Gaussian errors with the given standard deviations.

    Every call consumes the same number of random numbers (3 * (n_tx + n_rx) normals) whatever
    the standard deviations are, so a sweep over error levels with a fixed seed uses the same
    standardized draws at every level (common random numbers).
    """
    nt, nr = array.n_tx, array.n_rx
    z = rng.standard_normal((3, nt + nr))
    g = 10 ** (gain_db * z[0] / 20) * np.exp(1j * np.deg2rad(phase_deg * z[1]))
    dp = pos_wl * z[2]
    c_tx, c_rx = coupling if coupling is not None else (np.eye(nt, dtype=complex),
                                                        np.eye(nr, dtype=complex))
    return ArrayErrors(g[:nt], g[nt:], dp[:nt], dp[nt:],
                       np.asarray(c_tx, complex), np.asarray(c_rx, complex))


class PerturbedArray:
    """Drop-in replacement for MimoArray in doa_golden.simulate_snapshots.

    `steering` returns the true (erroneous) virtual steering matrix; the estimators keep
    using the ideal MimoArray, exactly as the FPGA keeps using its steering ROM.
    """

    def __init__(self, array: MimoArray, err: ArrayErrors):
        self.ideal = array
        self.err = err
        self.n_virtual = array.n_virtual
        # Same phase centre as the ideal array, so zero errors give identical snapshots.
        p = (array.tx_positions[:, None] + array.rx_positions[None, :]).ravel()
        if not np.all(np.diff(p) > 0):
            raise ValueError("Kronecker order differs from the virtual element order")
        self._centre = p.mean()

    def calibration_matrix(self) -> np.ndarray:
        """M = (G_t kron G_r)(C_t kron C_r): the angle-independent part of the errors."""
        e = self.err
        return np.diag(np.kron(e.tx_gain, e.rx_gain)) @ np.kron(e.c_tx, e.c_rx)

    def steering(self, theta_deg) -> np.ndarray:
        th = np.deg2rad(np.atleast_1d(np.asarray(theta_deg, dtype=float)))
        s = np.sin(th)
        pt = self.ideal.tx_positions + self.err.tx_dpos
        pr = self.ideal.rx_positions + self.err.rx_dpos
        a_t = np.exp(1j * 2 * np.pi * np.outer(pt, s))
        a_r = np.exp(1j * 2 * np.pi * np.outer(pr, s))
        a = (a_t[:, None, :] * a_r[None, :, :]).reshape(self.n_virtual, -1)   # kron per column
        a = a * np.exp(-1j * 2 * np.pi * self._centre * s)[None, :]
        return self.calibration_matrix() @ a


# ---------------------------------------------------------------------------
# Diagnostics and compensation
# ---------------------------------------------------------------------------
def centro_asymmetry(m: np.ndarray) -> float:
    """||J M J - conj(M)||_F / ||M||_F: zero iff M preserves conjugate centro-symmetry."""
    j = np.fliplr(np.eye(m.shape[0]))
    return float(np.linalg.norm(j @ m @ j - m.conj()) / np.linalg.norm(m))


def compensate(x: np.ndarray, m: np.ndarray) -> np.ndarray:
    """Apply the inverse calibration matrix to the snapshots: x_c = M^-1 x."""
    return np.linalg.solve(m, x)

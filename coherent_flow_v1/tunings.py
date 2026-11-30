"""Three ways to give the 16 kets (or the body they strike) a pitch.

overtone  ket -> (QMW index + 1) * f0, the 16-voice oscillator's convention
          (q0 = most significant bit: |1000> is harmonic 9).
wilson    ket k -> its Combination-Product-Set tone.  A weight-w ket is a
          vertex of the w)4 CPS on the factors (default 1,3,5,7); shells sit in
          separate octave registers, so excitation-number conservation is heard
          as staying inside one CPS (the XY chain from |1000> lives on the 1)4
          tetrad; from |1100> on the 2)4 hexany).
laplace   not a ket tuning but a body: a graph Laplacian on the four sites with
          weights W = A_chain + kappa * C(t), C the pairwise concurrence.  Its
          eigenvalues give modal frequencies f_n ~ sqrt(lambda_n) (the
          membrane rule f ~ c sqrt(lambda)); the site occupations strike the
          modes.  With one excitation C_ij = 2|rho_ij| exactly, so the off-
          diagonal of rho literally reshapes the body, and dephasing flattens
          it back to the bare chain.

All three are rendering conventions except the CPS <-> weight-shell identity
and the Laplacian spectrum, which are structural.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

from .model import CHAIN_LINKS, DIM, N_SITES

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from wilson_quantum_geometry_v1 import CombinationProductSet  # noqa: E402


def overtone_frequencies(f0: float = 110.0) -> np.ndarray:
    """Indexed by this package's ket index; harmonic = QMW index + 1, the
    16-voice oscillator's convention (q0 = most significant bit), so
    |1000> -> 9 f0, |0100> -> 5 f0, |0010> -> 3 f0, |0001> -> 2 f0."""
    big = np.array([sum(((k >> i) & 1) << (N_SITES - 1 - i) for i in range(N_SITES)) for k in range(DIM)])
    return f0 * (big + 1.0)


def wilson_frequencies(factors=(1, 3, 5, 7), f0: float = 110.0) -> np.ndarray:
    """Shell w in octave register f0 * 2**w; the vacuum on f0, |1111> on f0*16."""
    f = np.zeros(DIM)
    f[0] = f0
    f[DIM - 1] = f0 * 2 ** N_SITES
    for grade in range(1, N_SITES):
        for tone in CombinationProductSet(factors, grade).tones:
            f[tone.bitmask] = f0 * 2 ** grade * tone.ratio
    return f


def wilson_ratios(factors=(1, 3, 5, 7)) -> dict[str, str]:
    out = {}
    for grade in range(1, N_SITES):
        for tone in CombinationProductSet(factors, grade).tones:
            out["".join("1" if tone.bitmask >> i & 1 else "0" for i in range(N_SITES))] = \
                f"{tone.ratio_numerator}/{tone.ratio_denominator}"
    return out


def chain_adjacency() -> np.ndarray:
    a = np.zeros((N_SITES, N_SITES))
    for i, j in CHAIN_LINKS:
        a[i, j] = a[j, i] = 1.0
    return a


def laplacian(weights: np.ndarray) -> np.ndarray:
    return np.diag(weights.sum(1)) - weights


BARE_LAMBDA1 = 2.0 - np.sqrt(2.0)     # first nonzero eigenvalue of the 4-site path


def laplace_modes(concurrence: np.ndarray, occupation: np.ndarray, kappa: float = 2.0,
                  f_ref: float = 220.0):
    """Per frame: modal frequencies (T,4) and strike amplitudes (T,4).

    Mode 0 (lambda = 0, the constant mode) is given f_ref/2 as the body's
    ground; modes n >= 1 sound at f_ref * sqrt(lambda_n / lambda_1(bare)).
    """
    T = concurrence.shape[0]
    freqs = np.zeros((T, N_SITES))
    amps = np.zeros((T, N_SITES))
    a = chain_adjacency()
    for t in range(T):
        lam, vec = np.linalg.eigh(laplacian(a + kappa * concurrence[t]))
        lam = np.clip(lam, 0, None)
        freqs[t, 0] = f_ref / 2
        freqs[t, 1:] = f_ref * np.sqrt(lam[1:] / BARE_LAMBDA1)
        amps[t] = np.abs(vec.T @ occupation[t])
    return freqs, amps


# ------------------------------------------------------- 16 voices: the 4-cube
def qubit_entanglement(concurrence: np.ndarray) -> np.ndarray:
    """E_i = sum_j C_ij, clipped to [0, 1]: how entangled qubit i is with the rest."""
    return np.clip(concurrence.sum(-1), 0.0, 1.0)


def cube_eigenvalues(direction_weights: np.ndarray) -> np.ndarray:
    """Laplacian of the 4-cube (kets joined when they differ in one qubit),
    edges along qubit i weighted w_i.  L = sum_i w_i (1 - X_i), so its modes
    are the Walsh functions, one per ket: mode k has eigenvalue
    2 * sum_{i in k} w_i.  Bare cube (w = 1): 2 * weight(k), Pascal 1-4-6-4-1.
    Works on (..., 4) arrays.
    """
    bits = np.array([[k >> i & 1 for i in range(N_SITES)] for k in range(DIM)], float)
    return 2.0 * direction_weights @ bits.T


def cube_frequencies(concurrence: np.ndarray, kappa: float = 2.0, f0: float = 110.0) -> np.ndarray:
    """(T,16) per-ket frequencies f0 * sqrt(1 + lambda_k).

    Bare: shell w sounds at f0*sqrt(1+2w) = f0 * (1, √3, √5, √7, 3).
    Entanglement on qubit i raises every ket containing i, splitting the shells.
    """
    w = 1.0 + kappa * qubit_entanglement(concurrence)
    return f0 * np.sqrt(1.0 + cube_eigenvalues(w))

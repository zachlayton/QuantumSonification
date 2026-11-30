"""Four-site XY chain with optional pure dephasing.

Conventions (shared with the rest of QMW):
  * qubit i  == site i == bit i of the ket index (little-endian, as in
    wilson_quantum_geometry_v1);
  * hbar = 1, times in seconds of "musical time";
  * H = J * sum_links (s+_i s-_j + s+_j s-_i)   (= J/2 (XX+YY))
  * dephasing D[rho] = (gamma/2) * sum_i (Z_i rho Z_i - rho)

The quantities the sonification needs are all read from rho(t):
  populations  rho_kk                  (diagonal: the chances)
  link current I_{j->i} = 2 J Im Tr(rho s+_i s-_j)   (off-diagonal: the flow)
  concurrence  C_ij from the two-site reduced state  (entanglement graph)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from itertools import combinations

import numpy as np
from scipy.linalg import expm

N_SITES = 4
DIM = 2 ** N_SITES
CHAIN_LINKS = ((0, 1), (1, 2), (2, 3))
MIDDLE_LINK = (1, 2)


def ket(sites: str) -> int:
    """'1000' (site 0 first) -> ket index."""
    return sum(1 << i for i, c in enumerate(sites) if c == "1")


def label(index: int) -> str:
    return "".join("1" if index >> i & 1 else "0" for i in range(N_SITES))


def hop(i: int, j: int) -> np.ndarray:
    """s+_i s-_j : move an excitation from site j to site i."""
    m = np.zeros((DIM, DIM))
    for k in range(DIM):
        if (k >> j & 1) and not (k >> i & 1):
            m[k ^ (1 << j) ^ (1 << i), k] = 1.0
    return m


def number(i: int) -> np.ndarray:
    return np.diag([float(k >> i & 1) for k in range(DIM)])


def z(i: int) -> np.ndarray:
    return np.diag([1.0 - 2.0 * (k >> i & 1) for k in range(DIM)])


def hamiltonian(J: float = 1.0, links=CHAIN_LINKS) -> np.ndarray:
    h = np.zeros((DIM, DIM))
    for i, j in links:
        h += J * (hop(i, j) + hop(j, i))
    return h


def liouvillian(h: np.ndarray, gamma: float) -> np.ndarray:
    """Row-major vectorisation: vec(A rho B) = (A kron B^T) vec(rho)."""
    eye = np.eye(DIM)
    L = -1j * (np.kron(h, eye) - np.kron(eye, h.T))
    if gamma:
        for i in range(N_SITES):
            zi = z(i)
            L += (gamma / 2) * (np.kron(zi, zi.T) - np.kron(eye, eye))
    return L


@dataclass
class Trajectory:
    t: np.ndarray                 # (T,)
    rho: np.ndarray               # (T, 16, 16)
    J: float
    gamma: float
    populations: np.ndarray = field(init=False)
    site_occupation: np.ndarray = field(init=False)
    current_mid: np.ndarray = field(init=False)
    concurrence: np.ndarray = field(init=False)   # (T, 4, 4)
    purity: np.ndarray = field(init=False)

    def __post_init__(self):
        self.populations = np.real(np.einsum("tkk->tk", self.rho))
        self.site_occupation = np.stack(
            [np.real(np.einsum("tkl,lk->t", self.rho, number(i))) for i in range(N_SITES)], axis=1)
        self.current_mid = link_current(self.rho, *MIDDLE_LINK, self.J)
        self.concurrence = np.stack([concurrence_matrix(r) for r in self.rho])
        self.purity = np.real(np.einsum("tkl,tlk->t", self.rho, self.rho))


def link_current(rho: np.ndarray, j: int, i: int, J: float) -> np.ndarray:
    """Current from site j to site i: 2 J Im Tr(rho s+_i s-_j)."""
    return 2 * J * np.imag(np.einsum("...kl,lk->...", rho, hop(i, j)))


def evolve(initial: str = "1000", J: float = 1.0, gamma: float = 0.0,
           duration: float = 12.0, frames: int = 2048) -> Trajectory:
    psi = np.zeros(DIM, complex)
    psi[ket(initial)] = 1.0
    rho0 = np.outer(psi, psi.conj())
    t = np.linspace(0.0, duration, frames)
    step = expm(liouvillian(hamiltonian(J), gamma) * (t[1] - t[0]))
    out = np.empty((frames, DIM, DIM), complex)
    v = rho0.reshape(-1)
    for n in range(frames):
        out[n] = v.reshape(DIM, DIM)
        v = step @ v
    return Trajectory(t, out, J, gamma)


# ---------------------------------------------------------------- entanglement
def reduced_pair(rho: np.ndarray, a: int, b: int) -> np.ndarray:
    """Two-site reduced state in basis index = bit_a + 2*bit_b."""
    r = np.zeros((4, 4), complex)
    for k in range(DIM):
        for l in range(DIM):
            if (k & ~((1 << a) | (1 << b))) != (l & ~((1 << a) | (1 << b))):
                continue
            ka = (k >> a & 1) + 2 * (k >> b & 1)
            la = (l >> a & 1) + 2 * (l >> b & 1)
            r[ka, la] += rho[k, l]
    return r


_YY = np.kron(np.array([[0, -1j], [1j, 0]]), np.array([[0, -1j], [1j, 0]]))


def concurrence(r: np.ndarray) -> float:
    """Wootters concurrence of a two-qubit density matrix."""
    tilde = _YY @ r.conj() @ _YY
    ev = np.sqrt(np.clip(np.sort(np.real(np.linalg.eigvals(r @ tilde)))[::-1], 0, None))
    return float(max(0.0, ev[0] - ev[1] - ev[2] - ev[3]))


def concurrence_matrix(rho: np.ndarray, exact: bool = False) -> np.ndarray:
    """Pairwise concurrence.  The chain conserves excitation number, so every
    two-site reduced state is an X-state with no |00><11| coherence and
    C = 2 max(0, |rho_{01,10}| - sqrt(rho_00 rho_11))  (fast, used live);
    exact=True runs the general Wootters formula instead."""
    c = np.zeros((N_SITES, N_SITES))
    for a, b in combinations(range(N_SITES), 2):
        r = reduced_pair(rho, a, b)
        if exact:
            v = concurrence(r)
        else:
            v = max(0.0, 2 * (abs(r[1, 2]) - np.sqrt(max(r[0, 0].real, 0) * max(r[3, 3].real, 0))))
        c[a, b] = c[b, a] = v
    return c


def chain_energies(J: float = 1.0) -> np.ndarray:
    """Single-excitation energies 2J cos(k pi / 5): +/- J*phi, +/- J/phi."""
    return np.sort(np.linalg.eigvalsh(hamiltonian(J)[np.ix_(*[[1, 2, 4, 8]] * 2)]))

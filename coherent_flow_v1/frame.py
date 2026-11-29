"""Export a coherent-flow trajectory as a QMW PhysicsFrame.

PhysicsFrame (qmw/core/physics_frame.py) follows density_matrix_engine_4q:
qubit 0 is the MOST significant bit, so |1000> is index 8.  This package (and
wilson_quantum_geometry_v1) computes with qubit i = bit i, |1000> = index 1.
The adapter permutes rho into the QMW order; observables are per site and
need no permutation.  Edge currents keep the engine's sign: positive means
q0->q1, q1->q2, q2->q3.

    from coherent_flow_v1.model import evolve
    from coherent_flow_v1.frame import to_physics_frame
    frame = to_physics_frame(evolve("1000", J=3.0, gamma=0.3))   # 2048 x 16 x 16
    controls = QuantumGranularProjector().project(frame)
"""
from __future__ import annotations

import numpy as np

from .model import DIM, N_SITES, Trajectory, hamiltonian, link_current

# QMW_ORDER[big_index] = little_index
QMW_ORDER = np.array([sum(((b >> (N_SITES - 1 - i)) & 1) << i for i in range(N_SITES))
                      for b in range(DIM)])


def to_qmw_order(m: np.ndarray) -> np.ndarray:
    """(..., 16, 16) little-endian -> QMW big-endian basis order."""
    return m[..., QMW_ORDER, :][..., :, QMW_ORDER]


def qmw_index(little: int) -> int:
    return int(np.where(QMW_ORDER == little)[0][0])


def _pauli_site(i: int):
    x = np.zeros((DIM, DIM), complex)
    y = np.zeros((DIM, DIM), complex)
    for k in range(DIM):
        k2 = k ^ (1 << i)
        x[k2, k] = 1
        y[k2, k] = 1j if not (k >> i & 1) else -1j
    z = np.diag([1.0 - 2.0 * (k >> i & 1) for k in range(DIM)])
    return x, y, z


def to_physics_frame(tr: Trajectory, initial: str | None = None):
    from qmw.core.physics_frame import PhysicsFrame

    h = hamiltonian(tr.J)
    paulis = [_pauli_site(i) for i in range(N_SITES)]
    exp = lambda op: np.real(np.einsum("tkl,lk->t", tr.rho, op))  # noqa: E731
    observables = {
        "site_populations": tr.site_occupation,
        "pauli_x": np.stack([exp(p[0]) for p in paulis], axis=1),
        "pauli_y": np.stack([exp(p[1]) for p in paulis], axis=1),
        "pauli_z": np.stack([exp(p[2]) for p in paulis], axis=1),
        "edge_currents": np.stack([link_current(tr.rho, i, i + 1, tr.J) for i in range(N_SITES - 1)], axis=1),
        "concurrence": np.stack([tr.concurrence[:, a, b] for a, b in
                                 ((0, 1), (0, 2), (0, 3), (1, 2), (1, 3), (2, 3))], axis=1),
    }
    comm = np.einsum("kl,tlm->tkm", h, tr.rho) - np.einsum("tkl,lm->tkm", tr.rho, h)
    diagnostics = {
        "energy": np.real(np.einsum("tkl,lk->t", tr.rho, h)),
        "commutator_activity": np.linalg.norm(comm, axis=(1, 2)),
    }
    return PhysicsFrame(
        t=tr.t,
        rho=to_qmw_order(tr.rho),
        observables=observables,
        diagnostics=diagnostics,
        metadata={
            "source": "coherent_flow_v1",
            "model": "4-site XY chain, H = J sum (s+_i s-_j + h.c.), pure dephasing",
            "J": tr.J,
            "gamma": tr.gamma,
            "initial": initial,
            "basis_order": "QMW big-endian (q0 = most significant bit)",
            "edge_current_sign": "positive = q_i -> q_(i+1)",
        },
    )

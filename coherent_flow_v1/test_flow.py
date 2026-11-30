import numpy as np
import pytest

from coherent_flow_v1.model import (MIDDLE_LINK, chain_energies, evolve, ket, link_current,
                                    concurrence_matrix)
from coherent_flow_v1.tunings import wilson_ratios, laplace_modes, BARE_LAMBDA1

PHI = (1 + 5 ** 0.5) / 2


@pytest.fixture(scope="module")
def coherent():
    return evolve("1000", gamma=0.0, duration=6.0, frames=1024)


@pytest.fixture(scope="module")
def dephased():
    return evolve("1000", gamma=1.0, duration=6.0, frames=1024)


def test_trace_and_excitation_conserved(coherent, dephased):
    for tr in (coherent, dephased):
        assert np.allclose(np.trace(tr.rho, axis1=1, axis2=2), 1)
        assert np.allclose(tr.site_occupation.sum(1), 1)


def test_only_single_excitation_kets(coherent):
    kets = [ket(s) for s in ("1000", "0100", "0010", "0001")]
    others = np.delete(coherent.populations, kets, axis=1)
    assert others.max() < 1e-10


def test_coherent_stays_pure_dephased_mixes(coherent, dephased):
    assert np.allclose(coherent.purity, 1)
    assert dephased.purity[-1] < 0.5


def test_current_is_rate_of_population_change(coherent):
    # d n2/dt = I(1->2) - I(2->3)
    tr = coherent
    dn2 = np.gradient(tr.site_occupation[:, 2], tr.t)
    i12 = tr.current_mid
    i23 = link_current(tr.rho, 2, 3, tr.J)
    assert np.allclose(dn2[5:-5], (i12 - i23)[5:-5], atol=2e-3)


def test_golden_ratio_spectrum():
    e = chain_energies(1.0)
    assert np.allclose(e, [-PHI, -1 / PHI, 1 / PHI, PHI])


def test_concurrence_equals_twice_coherence(coherent):
    rho = coherent.rho[300]
    c = concurrence_matrix(rho)
    assert np.isclose(c[0, 1], 2 * abs(rho[ket("1000"), ket("0100")]), atol=1e-8)


def test_watched_chain_freezes():
    w = evolve("1000", gamma=20.0, duration=6.0, frames=512)
    assert w.site_occupation[-1, 0] > 0.6
    assert np.abs(w.current_mid).max() < 0.25


def test_wilson_tetrad_and_hexany():
    r = wilson_ratios()
    assert [r[s] for s in ("1000", "0100", "0010", "0001")] == ["1/1", "3/2", "5/4", "7/4"]
    assert len([s for s in r if s.count("1") == 2]) == 6


def test_laplace_bare_chain_reference(coherent):
    f, _ = laplace_modes(np.zeros((1, 4, 4)), np.array([[1, 0, 0, 0.]]), f_ref=220)
    assert np.isclose(f[0, 1], 220)
    assert np.allclose(f[0, 1:] / 220, np.sqrt(np.array([2 - 2 ** 0.5, 2, 2 + 2 ** 0.5]) / BARE_LAMBDA1))


def test_closed_form_matches_wootters():
    for init, g in (("1000", 0.0), ("1100", 0.0), ("1100", 0.5)):
        tr = evolve(init, gamma=g, duration=3.0, frames=64)
        for r in tr.rho[::7]:
            assert np.allclose(concurrence_matrix(r), concurrence_matrix(r, exact=True), atol=1e-7)


def test_cube_is_pascal_and_splits():
    from coherent_flow_v1.tunings import cube_eigenvalues, cube_frequencies
    lam = cube_eigenvalues(np.ones(4))
    assert sorted(np.unique(lam, return_counts=True)[1].tolist()) == [1, 1, 4, 4, 6]
    # brute-force check against the weighted hypercube Laplacian
    w = np.array([1.0, 1.7, 1.2, 2.5])
    L = np.zeros((16, 16))
    for k in range(16):
        for i in range(4):
            L[k, k ^ (1 << i)] -= w[i]; L[k, k] += w[i]
    assert np.allclose(np.sort(np.linalg.eigvalsh(L)), np.sort(cube_eigenvalues(w)))
    c = np.zeros((1, 4, 4)); c[0, 0, 1] = c[0, 1, 0] = 0.8
    f = cube_frequencies(c)[0]
    assert len(np.unique(np.round(f, 6))) > 5          # entanglement lifts degeneracy


def test_realtime_engine_matches_offline():
    from coherent_flow_v1.realtime import FlowEngine
    eng = FlowEngine(tick=6.0 / 1023)
    eng.set("theta", 0.36)
    off = evolve("1000", J=3.0, gamma=0.0, duration=6.0, frames=1024)
    plucks = 0
    for n in range(1, 1024):
        f = eng.step()
        plucks += sum(1 for p in f["plucks"] if p[0] == 1)
    assert np.allclose(eng.rho, off.rho[-1], atol=1e-8)
    assert plucks > 3
    s = eng.measure()
    assert np.isclose(eng.frame()["purity"], 1.0)


def test_physics_frame_export_matches_density_engine():
    from coherent_flow_v1.frame import to_physics_frame, to_qmw_order, qmw_index
    from coherent_flow_v1.model import hamiltonian
    from density.density_matrix_engine_4q import DensityMatrixEngine
    from qmw.projectors.granular import QuantumGranularProjector
    tr = evolve("1000", J=3.0, gamma=0.3)            # the 2048-frame, 12 s reference shape
    fr = to_physics_frame(tr, "1000")
    assert fr.samples == 2048 and fr.hilbert_dim == 16
    assert qmw_index(ket("1000")) == 8 and np.isclose(fr.rho[0, 8, 8], 1)
    v = fr.validate_quantum()
    assert v["trace_error_max"] < 1e-9 and v["positive_semidefinite"]
    h_big = to_qmw_order(hamiltonian(3.0))
    for n in (100, 700, 1500):
        ref = DensityMatrixEngine._exchange_edge_currents(h_big, fr.rho[n])
        assert np.allclose(fr.observables["edge_currents"][n], ref, atol=1e-9)
        # engine reads populations from Bloch z: (1 - <Z>)/2
        assert np.allclose(fr.observables["site_populations"][n], 0.5 * (1 - fr.observables["pauli_z"][n]))
    g = QuantumGranularProjector().project(fr)
    assert g is not None


def test_overtone_follows_qmw_oscillator():
    from coherent_flow_v1.tunings import overtone_frequencies
    f = overtone_frequencies(110.0)
    assert [f[ket(s)] / 110 for s in ("1000", "0100", "0010", "0001")] == [9, 5, 3, 2]


# ---------------------------------------------------------------- Bohr synthesis
def test_transition_lines_rebuild_expectation_exactly():
    from coherent_flow_v1.model import hamiltonian
    from coherent_flow_v1.transitions import transition_lines, expectation_from_lines, observable
    tr = evolve("1000", J=3.0, gamma=0.0, duration=4.0, frames=400)
    h = hamiltonian(3.0)
    for name in ("n0", "flow12", "z0z3", "exchange12"):
        O = observable(name, 3.0)
        L = transition_lines(tr.rho[0], h, O, J_ref=3.0)
        direct = np.real(np.einsum("tkl,lk->t", tr.rho, O))
        assert np.allclose(expectation_from_lines(L, tr.t), direct, atol=1e-9), name


def test_chain_lines_are_golden():
    from coherent_flow_v1.model import hamiltonian
    from coherent_flow_v1.transitions import transition_lines, observable
    tr = evolve("1000", J=1.0, gamma=0.0, duration=1.0, frames=8)
    L = transition_lines(tr.rho[0], hamiltonian(1.0), observable("n0"), f0=110.0)
    sounding = sorted(L.gaps[np.abs(L.Z) > 1e-6])
    phi = (1 + 5 ** 0.5) / 2
    assert np.allclose(sounding, [1, 2 / phi, 5 ** 0.5, 2 * phi])


def test_selection_rule_silences_x0_and_dephasing_fades_lines():
    from coherent_flow_v1.model import hamiltonian
    from coherent_flow_v1.transitions import transition_lines, observable
    h = hamiltonian(3.0)
    tr = evolve("1000", J=3.0, gamma=0.0, duration=2.0, frames=50)
    assert np.abs(transition_lines(tr.rho, h, observable("x0"), J_ref=3.0).Z).max() < 1e-12
    dp = evolve("1000", J=3.0, gamma=3.0, duration=6.0, frames=200)
    L = transition_lines(dp.rho, h, observable("n0"), J_ref=3.0)
    total = np.abs(L.Z).sum(-1)
    assert total[-1] < 0.05 * total[0]
    assert np.allclose(np.trace(dp.rho, axis1=1, axis2=2).real, 1)

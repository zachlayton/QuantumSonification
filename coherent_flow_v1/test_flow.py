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

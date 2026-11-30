"""Bohr synthesis: the transition voice.

A stationary state does not oscillate audibly; only differences sound.  In the
energy basis of H the expectation of any observable O is

    <O>(t) = sum_k rho_kk O_kk                              (static)
           + sum_{m<n} 2 Re[ rho_mn(t) O_nm ],   rho_mn(t) = rho_mn(0) e^{-i(E_m-E_n)t}

so every pair of energy states contributes one difference tone at |E_m - E_n|.
This module groups pairs by gap (degenerate gaps add coherently, so pairs can
reinforce or cancel) and returns one spectral line per gap:

    frequency  f_g = |gap| / J_ref * f0       (gap scale: f0 Hz per unit of J)
    amplitude  |Z_g|,  Z_g = sum over the pairs in g of 2 rho_mn O_nm (conjugated
                        when E_m < E_n so every term rotates the same way)

Source = all differences of the spectrum (up to 120 for 16 states).
Filter = the observable's matrix elements O_nm (its zeros are selection rules)
         times the state's coherences rho_mn (a pair not in superposition is silent).
Envelope = decoherence, which removes coherences and leaves populations alone.

The frequencies are dictated by H: for the four-site chain the single-excitation
energies are +/-phi J, +/-J/phi, so the lines stand in the ratios
1 : 2/phi : sqrt 5 : 2 phi.  The audio-rate tone is the time-scaled expectation
value: what sounds at f_g turns at |gap| in the model's own time.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .model import DIM, N_SITES, hamiltonian, hop, number, z


@dataclass
class Lines:
    gaps: np.ndarray        # (G,) |E_m - E_n| in model units, ascending
    freqs: np.ndarray       # (G,) Hz
    Z: np.ndarray           # (..., G) complex line amplitudes
    static: np.ndarray      # (...) the non-rotating part of <O>


def _x(i):
    m = np.zeros((DIM, DIM))
    for k in range(DIM):
        m[k ^ (1 << i), k] = 1.0
    return m


OBSERVABLES = {
    "n0": ("occupation of site 0", lambda J: number(0)),
    "n3": ("occupation of site 3", lambda J: number(3)),
    "flow12": ("flow across the middle link", lambda J: 1j * J * (hop(2, 1) - hop(1, 2))),
    "exchange12": ("exchange on the middle link", lambda J: hop(1, 2) + hop(2, 1)),
    "z0z3": ("Z0 Z3 correlation", lambda J: z(0) @ z(3)),
    "x0": ("X on site 0 (changes excitation number: forbidden here)", lambda J: _x(0)),
}


def observable(name: str, J: float = 1.0) -> np.ndarray:
    return np.asarray(OBSERVABLES[name][1](J), dtype=complex)


def gap_table(h: np.ndarray, tol: float = 1e-7):
    """Energy basis and the grouping of pairs (m<n) by |gap|."""
    E, V = np.linalg.eigh(h)
    pairs = [(m, n, E[m] - E[n]) for m in range(DIM) for n in range(m + 1, DIM) if abs(E[m] - E[n]) > tol]
    keys = []
    for _, _, w in pairs:
        a = abs(w)
        for k in keys:
            if abs(k - a) < 1e-6:
                break
        else:
            keys.append(a)
    keys = np.array(sorted(keys))
    group = [int(np.argmin(np.abs(keys - abs(w)))) for _, _, w in pairs]
    return E, V, pairs, keys, group


def transition_lines(rho: np.ndarray, h: np.ndarray, O: np.ndarray, J_ref: float = 1.0,
                     f0: float = 110.0) -> Lines:
    """rho: (16,16) or (T,16,16).  Lines of <O> grouped by energy gap."""
    E, V, pairs, keys, group = gap_table(h)
    Vd = V.conj().T
    rt = Vd @ rho @ V                      # broadcasts over T
    Ot = Vd @ O @ V
    Z = np.zeros(rho.shape[:-2] + (len(keys),), complex)
    static = np.real(np.einsum("...kk,kk->...", rt, Ot))
    deg = [(m, n) for m in range(DIM) for n in range(m + 1, DIM) if abs(E[m] - E[n]) <= 1e-7]
    for m, n in deg:                       # zero gaps do not rotate: they are part of the static term
        static = static + 2 * np.real(rt[..., m, n] * Ot[n, m])
    for (m, n, w), g in zip(pairs, group):
        term = 2 * rt[..., m, n] * Ot[n, m]
        Z[..., g] += term if w > 0 else np.conj(term)
    return Lines(gaps=keys, freqs=keys / J_ref * f0, Z=Z, static=static)


def expectation_from_lines(lines: Lines, t: np.ndarray) -> np.ndarray:
    """Rebuild <O>(t) from lines taken at t = 0 (closed evolution): the exactness check."""
    return lines.static + np.real(np.exp(-1j * np.outer(t, lines.gaps)) @ lines.Z)


# ------------------------------------------------------------------ audio
def render_lines(lines: Lines, t_frames: np.ndarray, duration: float, sr: int = 44_100,
                 min_amp: float = 1e-3, max_lines: int = 24) -> np.ndarray:
    """Mono audio: one sinusoid per gap line, amplitude |Z_g(t)| interpolated
    from the model frames.  Lines below min_amp throughout are skipped."""
    n = int(duration * sr)
    ts = np.arange(n) / sr
    amps = np.abs(lines.Z) if lines.Z.ndim == 2 else np.abs(lines.Z)[None]
    order = np.argsort(-amps.max(0))[:max_lines]
    out = np.zeros(n)
    tt = np.linspace(0, duration, amps.shape[0]) if t_frames is None else t_frames
    for g in order:
        if amps[:, g].max() < min_amp or lines.freqs[g] > sr / 2.2 or lines.freqs[g] < 20:
            continue
        a = np.interp(ts, tt, amps[:, g])
        ph = 2 * np.pi * lines.freqs[g] * ts
        out += a * (np.sin(ph) + 0.12 * np.sin(2 * ph))
    return out


def _fade(x, sr, t=0.25):
    n = min(int(t * sr), len(x) // 2)
    env = np.ones(len(x)); env[:n] = np.linspace(0, 1, n); env[-n:] = np.linspace(1, 0, n)
    return x * env


def render_studies(outdir, J=3.0, f0=110.0, sr=44_100):
    """bohr_observables.wav: one coherent state heard through five observables.
    bohr_dephasing.wav: the n0 lines under rising dephasing.  Returns a report."""
    from pathlib import Path
    from .model import evolve
    from .render import write_wav
    out = Path(outdir); out.mkdir(parents=True, exist_ok=True)
    h = hamiltonian(J)
    report = {"lines_hz": None, "observables": {}, "dephasing": {}}
    tr = evolve("1000", J=J, gamma=0.0, duration=6.0, frames=600)
    parts = []
    for name in ("n0", "flow12", "exchange12", "z0z3", "x0"):
        L = transition_lines(tr.rho, h, observable(name, J), J_ref=J, f0=f0)
        amps = np.abs(L.Z)[0]
        report["observables"][name] = {f"{L.freqs[g]:.1f}": round(float(amps[g]), 3) for g in range(len(L.gaps)) if amps[g] > 1e-6}
        if report["lines_hz"] is None:
            report["lines_hz"] = [round(float(f), 1) for f, a in zip(L.freqs, amps) if a > 1e-6]
        dur = 3.0 if name in ("x0", "exchange12") else 6.0
        parts += [_fade(render_lines(L, tr.t, dur, sr), sr), np.zeros(int(0.6 * sr))]
    mono = np.concatenate(parts)
    write_wav(out / "bohr_observables.wav", np.stack([mono, mono], 1))
    parts = []
    for name, g in (("coherent", 0.0), ("lightly dephased", 0.1), ("dephased", 1.0)):
        t = evolve("1000", J=J, gamma=g * J, duration=10.0, frames=800)
        L = transition_lines(t.rho, h, observable("n0", J), J_ref=J, f0=f0)
        a = np.abs(L.Z).sum(-1)
        report["dephasing"][name] = {"start": round(float(a[0]), 3), "end": round(float(a[-1]), 4)}
        parts += [_fade(render_lines(L, t.t, 10.0, sr), sr, 0.05), np.zeros(int(0.8 * sr))]
    mono = np.concatenate(parts)
    write_wav(out / "bohr_dephasing.wav", np.stack([mono, mono], 1))
    return report


if __name__ == "__main__":
    import json, sys
    print(json.dumps(render_studies(sys.argv[1] if len(sys.argv) > 1 else "renders"), indent=1))

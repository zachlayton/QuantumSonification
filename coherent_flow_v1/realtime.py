"""Real-time Coherent Flow engine with OSC in/out.

    python -m coherent_flow_v1.realtime --send 127.0.0.1:57120 --listen 9010

Every control tick (default 100 Hz) the 16x16 density matrix advances by
speed * tick seconds under the current law, and the engine sends

    /flow/ket/amp     16 floats   sqrt(p_k)          (Born power -> loudness)
    /flow/ket/freq    16 floats   Hz, current tuning (cube & laplace move live)
    /flow/site        4 floats    site occupations
    /flow/current     3 floats    link currents 0->1, 1->2, 2->3
    /flow/concurrence 6 floats    C01 C02 C03 C12 C13 C23
    /flow/purity      1 float
    /flow/pluck       dir(+1/-1) strength(0..1) freq   on threshold crossings
    /flow/measured    site                              after /flow/measure

and accepts

    /flow/param  <name> <value>   J01 J12 J23 h0..h3 gamma theta kappa f0 speed
    /flow/tuning <overtone|wilson|cube|laplace>
    /flow/reset  <ket string, e.g. "1000">
    /flow/measure                 projective site measurement (Psyche's lamp)
"""
from __future__ import annotations

import argparse
import threading
import time

import numpy as np
from scipy.linalg import expm

from .model import DIM, N_SITES, concurrence_matrix, hop, ket, liouvillian, number
from .tunings import cube_frequencies, laplace_modes, overtone_frequencies, wilson_frequencies

PAIRS = [(0, 1), (0, 2), (0, 3), (1, 2), (1, 3), (2, 3)]
LINKS = [(0, 1), (1, 2), (2, 3)]
_HOPS = {l: (hop(*l), hop(l[1], l[0])) for l in LINKS}
_NUM = [number(i) for i in range(N_SITES)]


class FlowEngine:
    def __init__(self, tick: float = 0.01, seed: int | None = None):
        self.p = dict(J01=3.0, J12=3.0, J23=3.0, h0=0.0, h1=0.0, h2=0.0, h3=0.0,
                      gamma=0.0, theta=0.36, kappa=2.0, f0=110.0, speed=1.0)
        self.tuning = "cube"
        self.tick = tick
        self.rng = np.random.default_rng(seed)
        self._armed = [True] * 3
        self._dirty = True
        self.reset("1000")

    # -- control ---------------------------------------------------------
    def set(self, name: str, value: float):
        if name not in self.p:
            raise KeyError(name)
        self.p[name] = float(value)
        self._dirty = True

    def reset(self, sites: str = "1000"):
        psi = np.zeros(DIM, complex)
        psi[ket(sites)] = 1
        self.rho = np.outer(psi, psi.conj())

    def measure(self) -> int:
        occ = np.array([np.real(np.trace(self.rho @ n)) for n in _NUM])
        # one-excitation case: a site; otherwise collapse each site in turn
        state = 0
        rho = self.rho
        for i in range(N_SITES):
            p1 = np.real(np.trace(rho @ _NUM[i]))
            bit = self.rng.random() < p1
            P = _NUM[i] if bit else np.eye(DIM) - _NUM[i]
            rho = P @ rho @ P
            rho /= np.real(np.trace(rho))
            state |= bit << i
        self.rho = rho
        return int(np.argmax(occ)) if state == 0 else state

    def hamiltonian(self) -> np.ndarray:
        h = np.zeros((DIM, DIM))
        for (a, b), name in zip(LINKS, ("J01", "J12", "J23")):
            fwd, back = _HOPS[(a, b)]
            h += self.p[name] * (fwd + back)
        for i in range(N_SITES):
            h += self.p[f"h{i}"] * _NUM[i]
        return h

    # -- evolution -------------------------------------------------------
    def step(self) -> dict:
        if self._dirty:
            self._H = self.hamiltonian()
            self._U = expm(liouvillian(self._H, self.p["gamma"]) * self.tick * self.p["speed"])
            self._dirty = False
        self.rho = (self._U @ self.rho.reshape(-1)).reshape(DIM, DIM)
        return self.frame()

    def frame(self) -> dict:
        rho, p = self.rho, self.p
        pops = np.clip(np.real(np.diag(rho)), 0, None)
        site = np.array([np.real(np.trace(rho @ n)) for n in _NUM])
        cur = np.array([2 * p[n] * np.imag(np.trace(rho @ _HOPS[l][1]))
                        for l, n in zip(LINKS, ("J01", "J12", "J23"))])
        conc = concurrence_matrix(rho)
        if self.tuning == "overtone":
            freq = overtone_frequencies(p["f0"])
        elif self.tuning == "wilson":
            freq = wilson_frequencies(f0=p["f0"])
        elif self.tuning == "cube":
            freq = cube_frequencies(conc[None], p["kappa"], 2 * p["f0"])[0]
        else:  # laplace: four modes on the first four voices
            f4, a4 = laplace_modes(conc[None], site[None], p["kappa"], 2 * p["f0"])
            freq = np.zeros(DIM); freq[:4] = f4[0]
            pops = np.zeros(DIM); pops[:4] = (a4[0] / 2) ** 2
        plucks = []
        J = max(p["J01"], p["J12"], p["J23"], 1e-9)
        for i, I in enumerate(cur):
            if self._armed[i] and abs(I) >= p["theta"]:
                self._armed[i] = False
                target = 1 << (i + 1 if I > 0 else i)
                f = freq[target] if self.tuning != "laplace" else freq[1 + int(np.argmax(pops[1:4]))]
                plucks.append((i, 1 if I > 0 else -1, min(1.0, abs(I) / J), float(f)))
            elif not self._armed[i] and abs(I) < p["theta"] / 2:
                self._armed[i] = True
        return dict(amp=np.sqrt(pops), freq=freq, site=site, current=cur,
                    concurrence=np.array([conc[a, b] for a, b in PAIRS]),
                    purity=float(np.real(np.trace(rho @ rho))), plucks=plucks)


def run_osc(send: str, listen: int, tick: float):
    from pythonosc.dispatcher import Dispatcher
    from pythonosc.osc_server import ThreadingOSCUDPServer
    from pythonosc.udp_client import SimpleUDPClient

    host, port = send.split(":")
    out = SimpleUDPClient(host, int(port))
    eng = FlowEngine(tick)
    lock = threading.Lock()

    def guarded(fn):
        def inner(_addr, *args):
            with lock:
                fn(*args)
        return inner

    d = Dispatcher()
    d.map("/flow/param", guarded(lambda name, value: eng.set(str(name), value)))
    d.map("/flow/tuning", guarded(lambda name: setattr(eng, "tuning", str(name))))
    d.map("/flow/reset", guarded(lambda s="1000": eng.reset(str(s))))
    d.map("/flow/measure", guarded(lambda *_: out.send_message("/flow/measured", eng.measure())))
    server = ThreadingOSCUDPServer(("0.0.0.0", listen), d)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"coherent flow: sending to {send}, listening on {listen}")
    nxt = time.perf_counter()
    while True:
        with lock:
            f = eng.step()
        out.send_message("/flow/ket/amp", f["amp"].tolist())
        out.send_message("/flow/ket/freq", f["freq"].tolist())
        out.send_message("/flow/site", f["site"].tolist())
        out.send_message("/flow/current", f["current"].tolist())
        out.send_message("/flow/concurrence", f["concurrence"].tolist())
        out.send_message("/flow/purity", f["purity"])
        for link, direction, strength, freq in f["plucks"]:
            out.send_message("/flow/pluck", [link, direction, strength, freq])
        nxt += tick
        time.sleep(max(0.0, nxt - time.perf_counter()))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--send", default="127.0.0.1:57120")
    ap.add_argument("--listen", type=int, default=9010)
    ap.add_argument("--tick", type=float, default=0.01)
    a = ap.parse_args()
    run_osc(a.send, a.listen, a.tick)

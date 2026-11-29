"""Render: a drone from the chances, plucks from the flow.

Drone  every ket (or Laplace mode) is a voice with amplitude sqrt(p), so
       power follows the Born weight.  Pitch from the chosen tuning.
Plucks the score: an upward crossing of +theta by the middle-link current
       (flow 1 -> 2, rightward) or of -theta (flow 2 -> 1, leftward) fires a
       pluck; |peak| sets its strength, direction sets pan and pitch.
       Hysteresis: re-arm once |I| < theta/2.

The same threshold is used in every section, so when dephasing removes the
coherences (and with them the current) the plucks thin out and stop.
"""
from __future__ import annotations

import wave

import numpy as np

from .model import DIM, N_SITES, Trajectory, label
from .tunings import cube_frequencies, laplace_modes, overtone_frequencies, wilson_frequencies

SR = 44_100


def events(tr: Trajectory, theta: float):
    """[(time, signed_peak)] from threshold crossings with hysteresis."""
    out, armed, I, t = [], True, tr.current_mid, tr.t
    n = 0
    while n < len(I):
        if armed and abs(I[n]) >= theta:
            sign = np.sign(I[n])
            m = n
            while m + 1 < len(I) and np.sign(I[m + 1]) == sign and abs(I[m + 1]) >= theta / 2:
                m += 1
            peak = I[n:m + 1][np.argmax(np.abs(I[n:m + 1]))]
            out.append((float(t[n]), float(peak)))
            armed, n = False, m
        elif not armed and abs(I[n]) < theta / 2:
            armed = True
        n += 1
    return out


def _pan(x):  # x in [0,1] -> (L,R) equal power
    return np.cos(x * np.pi / 2), np.sin(x * np.pi / 2)


def _drone(freq_fn, amp_fn, pan, t_frames, n_samples):
    ts = np.arange(n_samples) / SR
    out = np.zeros((n_samples, 2))
    for v in range(amp_fn.shape[1]):
        a = np.interp(ts, t_frames, amp_fn[:, v])
        if a.max() < 1e-4:
            continue
        f = np.interp(ts, t_frames, freq_fn[:, v]) if freq_fn.ndim == 2 else np.full(n_samples, freq_fn[v])
        ph = 2 * np.pi * np.cumsum(f) / SR
        sig = a * (np.sin(ph) + 0.18 * np.sin(2 * ph) + 0.08 * np.sin(3 * ph))
        l, r = _pan(pan[v])
        out[:, 0] += l * sig
        out[:, 1] += r * sig
    return out


def _pluck(f, strength, n):
    ts = np.arange(n) / SR
    sig = np.zeros(n)
    for m in range(1, 8):
        if f * m > SR / 2.2:
            break
        sig += (strength ** (0.5 * (m - 1))) / m * np.exp(-ts * m / 0.9) * np.sin(2 * np.pi * f * m * ts)
    attack = np.minimum(1.0, ts / 0.002)
    return attack * sig


def render_section(tr: Trajectory, tuning: str, theta: float, f0: float = 110.0, kappa: float = 2.0):
    n_samples = int(round(tr.t[-1] * SR)) + int(2.5 * SR)       # leave room for the last tail
    if tuning == "laplace":
        freqs, amps = laplace_modes(tr.concurrence, tr.site_occupation, kappa, f_ref=2 * f0)
        amps = amps / N_SITES ** 0.5
        pan = np.array([0.5, 0.15, 0.5, 0.85])
        drone_f, drone_a = freqs, np.sqrt(np.clip(amps, 0, None)) * 0.6
    else:
        if tuning == "cube":
            freqs = cube_frequencies(tr.concurrence, kappa, f0=2 * f0)     # (T,16)
        else:
            freqs = overtone_frequencies(f0) if tuning == "overtone" else wilson_frequencies(f0=f0)
        drone_f, drone_a = freqs, np.sqrt(np.clip(tr.populations, 0, None))
        pan = np.array([np.mean([i for i in range(N_SITES) if k >> i & 1]) / (N_SITES - 1)
                        if k else 0.5 for k in range(DIM)])
    # drone tapers off after the simulated span
    tt = np.append(tr.t, tr.t[-1] + 2.0)
    da = np.vstack([drone_a, np.zeros((1, drone_a.shape[1]))])
    df = np.vstack([drone_f, drone_f[-1:]]) if drone_f.ndim == 2 else drone_f
    mix = 0.22 * _drone(df, da, pan, tt, n_samples)

    evs = events(tr, theta)
    for t_ev, peak in evs:
        start = int(t_ev * SR)
        n = min(int(2.0 * SR), n_samples - start)
        if tuning == "laplace":
            k = int(np.searchsorted(tr.t, t_ev))
            mode = 1 + int(np.argmax(amps[min(k, len(amps) - 1), 1:]))
            f = freqs[min(k, len(freqs) - 1), mode] * 2
        else:
            # rightward flow sounds the arriving site's tone, leftward the other
            target = 1 << (2 if peak > 0 else 1)
            if tuning == "cube":
                f = freqs[min(int(np.searchsorted(tr.t, t_ev)), len(freqs) - 1), target]
            else:
                f = freqs[target] * (2 if tuning == "overtone" else 1)
        strength = min(1.0, abs(peak) / tr.J)
        p = _pluck(f, strength, n) * (0.35 + 0.65 * strength)
        l, r = _pan(0.8 if peak > 0 else 0.2)
        mix[start:start + n, 0] += l * p * 0.5
        mix[start:start + n, 1] += r * p * 0.5
    return mix, evs


def write_wav(path, stereo, peak_db=-1.0):
    peak = np.abs(stereo).max() or 1.0
    data = stereo / peak * 10 ** (peak_db / 20)
    pcm = (np.clip(data, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def describe(tr: Trajectory) -> dict:
    return {
        "gamma": tr.gamma,
        "final_occupation": [round(float(x), 3) for x in tr.site_occupation[-1]],
        "max_abs_current_mid": round(float(np.abs(tr.current_mid).max()), 3),
        "final_purity": round(float(tr.purity[-1]), 3),
        "max_concurrence_01": round(float(tr.concurrence[:, 0, 1].max()), 3),
        "kets_ever_populated": sorted({label(k) for k in range(DIM) if tr.populations[:, k].max() > 1e-6}),
    }

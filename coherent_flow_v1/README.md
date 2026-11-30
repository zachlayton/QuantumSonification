# Coherent Flow v1 — hearing the off-diagonal

Four-site XY chain, one excitation starting at site 0 (`|1000>`), evolved as a
full 16×16 density matrix with optional pure dephasing. The sonification makes
audible what a probability plot leaves out: the coherences.

* **Diagonal → drone.** Each ket is a voice with amplitude √p.
* **Off-diagonal → rhythm.** The middle-link current
  `I(1→2) = 2J Im Tr(ρ σ⁺₂σ⁻₁)` is the exact rate at which population moves
  across that link (equivalently `J_{i←j} = 2 Im(H_ij ρ_ji)` in the ket basis).
  Crossings of ±θ fire plucks: direction sets pan and pitch, size sets
  strength. Two sites at ½ each can carry flow either way or none; only ρ_ij
  tells which.
* **Dephasing → stillness.** Dephasing removes coherence, so it removes
  current, so the plucks thin and stop. Strong dephasing freezes the
  excitation in place (quantum Zeno): the watched chain does not move.

## Tunings

| tuning   | what sets pitch | structural or chosen |
|----------|-----------------|----------------------|
| overtone | ket → (QMW index + 1)·110 Hz, the 16-voice oscillator convention (q0 = MSB, so |1000⟩ = harmonic 9) | chosen |
| wilson   | ket → its Combination-Product-Set tone on 1·3·5·7; shell w in octave register w | CPS ↔ weight-w shell is structural; registers chosen |
| cube     | 16 voices: kets on the 4-cube, edges along qubit i weighted `1 + κ·E_i` (E_i = qubit i's summed concurrence). `L = Σ w_i (1 − X_i)`, so each ket k owns one Walsh mode, eigenvalue `2 Σ_{i∈k} w_i`; k sounds at `2f₀√(1+λ_k)`. Bare cube: one pitch per shell, Pascal 1·4·6·4·1; entanglement splits the shells | spectrum and ket↔mode correspondence structural; √(1+λ) and f₀ chosen |
| laplace  | a body: Laplacian of the site graph with weights `A_chain + κ·C(t)`, C = pairwise concurrence; modes at `f_ref·√(λ_n/λ₁,bare)`, struck by site occupations | spectrum structural; f_ref, κ chosen |

With one excitation, `C_ij = 2|ρ_ij|` exactly (tested), so in the Laplace
tuning the off-diagonal of ρ literally reshapes the body. Coherent evolution
makes the modes wander; dephasing flattens the body back to the bare chain
(modes at 220 / 410 / 535 Hz for f_ref = 220).

Excitation conservation is heard in the Wilson tuning as staying inside one
CPS: from `|1000>` the chain lives on the 1)4 tetrad (1, 3/2, 5/4, 7/4); from
`|1100>` it lives on the 2)4 hexany.

The single-excitation energies are `±Jφ, ±J/φ` (golden ratio; tested), so the
coherent rhythm is quasi-periodic, never exactly repeating.

## Bohr synthesis: the transition voice

`transitions.py`. A stationary state does not oscillate audibly; only
differences sound. In the energy basis of H,
`<O>(t) = Σ ρ_kk O_kk + Σ_{m<n} 2 Re[ρ_mn(t) O_nm]` with
`ρ_mn(t) = ρ_mn(0) e^{-i(E_m−E_n)t}`, so every pair of energy states is one
difference tone. Pairs are grouped by gap (degenerate pairs add coherently, so
they can reinforce or cancel); each gap is one line at `|gap|/J · f₀`.

* source: all differences of the spectrum (up to 120 for 16 states)
* filter: the observable's matrix elements times the state's coherences
  (zeros of `O_nm` are selection rules)
* envelope: decoherence, which removes coherences and leaves populations

The four-site chain's lines stand in the ratios 1 : 2/φ : √5 : 2φ
(110 / 136 / 246 / 356 Hz at f₀ = 110). From `|1000⟩`: occupation of site 0
sounds all four; the middle-link flow three; the Z₀Z₃ correlation only √5; the
middle-link exchange none (the neighbouring coherence is purely imaginary:
the relation sits a quarter turn away, where only the flow can hear it); X on
site 0 none (it changes excitation number: a selection rule). Summing the
lines rebuilds `<O>(t)` exactly (tested to 1e-9).

`python -m coherent_flow_v1.transitions renders/` writes
`bohr_observables.wav` (one state through five observables) and
`bohr_dephasing.wav`. The browser instrument has the same voice (observable
menu, Hz-per-J scale, line display, its own channel and sends), matching the
Python lines exactly.

## PhysicsFrame

`frame.to_physics_frame(evolve(...))` returns a `qmw.core.PhysicsFrame`
(2048 × 16 × 16 over 12 s by default — the four-qubit XY reference shape)
with `site_populations`, `pauli_x/y/z`, `edge_currents`, `concurrence`,
`energy` and `commutator_activity`. ρ is permuted into the QMW basis order
(q0 = most significant bit, as in `density_matrix_engine_4q`); edge currents
match the engine's `_exchange_edge_currents` exactly (tested), so
`QuantumGranularProjector` and any other downstream projector consume it
unchanged.

## Real time

* `instrument.html` — self-contained browser instrument (WebAudio): the same
  model, all four tunings, sliders for each coupling, site fields, γ, θ, κ,
  speed, f₀, presets, tap-a-ket reset, and "Psyche's lamp" (projective site
  measurement). Matches the Python model to 1e-6.
  Mixer: drone and pluck channels with post-fader sends to three aux buses:
  convolution reverb (living body: IR rebuilt from the current voices every
  few seconds and crossfaded between two convolvers; modal snapshot; hall;
  or a loaded IR file), fuzz (tanh drive, tone, optional cab IR file, e.g. a
  TONE3000 IR), and a ring modulator whose carrier is n·f₀, so overtone-tuned
  voices produce only harmonic sidebands (amount control runs dry → AM → ring;
  fine detune in cents). Fuzz and ring returns can feed the reverb.
  Reverb IRs: living body, modal body, **chamber** (image-source early
  reflections + Sabine tail for a shoebox room: size, wall absorption,
  listener position — an inhabited interior rather than a resonant body),
  hall, or file.
  **Gabor clouds**: a Clouds-style granular aux (AudioWorklet, ScriptProcessor
  fallback) with Gaussian grain windows — each grain a Gaussian wave packet —
  position, size, pitch, density, texture (σ), regularity (periodic →
  Poisson onsets), spread, feedback, freeze, and quantum drive (population
  centre → position, current activity → density, ⟨Z⟩ → rate, after
  qmw.projectors.granular). Not Mutable Instruments' code.
  **Gaussian field** source: 16 band-passed Gaussian noises, one per real
  spherical harmonic to 3rd order (ACN n ↔ QMW ket n), variance = ket
  probability + vacuum floor ∝ 1/ω, decoded to stereo by two rotating
  virtual microphones.
* `python -m coherent_flow_v1.realtime --send 127.0.0.1:57120 --listen 9010`
  — OSC engine for Max / SuperCollider; see the module docstring for the
  address map (`/flow/ket/amp`, `/flow/ket/freq`, `/flow/pluck`, `/flow/param`,
  `/flow/tuning`, `/flow/reset`, `/flow/measure`). ~0.75 ms per 10 ms tick.

## Run

```bash
python -m coherent_flow_v1 renders/      # ~6 s
python -m pytest -q coherent_flow_v1     # 17 tests
```

Outputs: `flow_{overtone,wilson,laplace,cube}.wav` (four 14.5 s sections:
coherent, γ = 0.1J, γ = J, γ = 20J, separated by 1 s), `flow_wilson_hexany.wav`,
`report.json`. J = 3 rad/s, θ = 0.12 J, 44.1 kHz.

Pluck counts per section (all tunings): 15 / 4 / 1 / 0.

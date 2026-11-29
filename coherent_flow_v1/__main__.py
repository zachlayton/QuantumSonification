"""python -m coherent_flow_v1 [outdir]

Renders the dephasing sequence (coherent, diffusive, Zeno-frozen) in three
tunings, plus a Wilson hexany study from |1100>.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

from .model import evolve
from .render import SR, describe, render_section, write_wav

J = 3.0                      # exchange rate (rad/s): about one to two crossings a second
CASES = (("coherent", 0.0), ("lightly_dephased", 0.1), ("dephased", 1.0), ("watched", 20.0))   # gamma / J
THETA = 0.12                 # pluck threshold, in units of J


def main(outdir="renders"):
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    gap = np.zeros((int(1.0 * SR), 2))
    trajs = {name: evolve("1000", J=J, gamma=g * J) for name, g in CASES}
    report = {"cases": {n: describe(t) for n, t in trajs.items()}, "events": {}}
    for tuning in ("overtone", "wilson", "laplace", "cube"):
        parts, counts = [], {}
        for name, _ in CASES:
            mix, evs = render_section(trajs[name], tuning, THETA * J)
            parts += [mix, gap]
            counts[name] = len(evs)
        write_wav(out / f"flow_{tuning}.wav", np.vstack(parts))
        report["events"][tuning] = counts
    hexany = evolve("1100", J=J, gamma=0.0)
    mix, _ = render_section(hexany, "cube", THETA * J)
    write_wav(out / "flow_cube_hexany.wav", mix)
    mix, evs = render_section(hexany, "wilson", THETA * J)
    write_wav(out / "flow_wilson_hexany.wav", mix)
    report["hexany"] = describe(hexany) | {"events": len(evs)}
    (out / "report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main(*sys.argv[1:])

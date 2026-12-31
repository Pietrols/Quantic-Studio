"""Makes control-reference.json with python-control (BSD-3-Clause), in an environment of its own: pip install control.

The library is not a dependency of this repository. Its answers are stored once and compared in test_design.py.
"""
import json
from pathlib import Path

import control as ct
import numpy as np

SYSTEMS = {"third order": ([1.0], [1, 3, 3, 1]), "servo": ([4.0], [1, 2, 0]), "resonant": ([2.0, 3, 50], [1, 0.4, 104, 20, 200]),
           "unstable": ([1.0, 2], [1, -1, 3, 0]), "wrong way": ([-1.0, 2], [1, 3, 2])}
c = lambda v: [[float(np.real(x)), float(np.imag(x))] for x in np.atleast_1d(v)]  # noqa: E731
out = {"made_with": f"python-control {ct.__version__}", "systems": {}}
for name, (num, den) in SYSTEMS.items():
    g = ct.tf(num, den)
    w = np.geomspace(0.05, 50, 25)
    gm, pm, sm, wpc, wgc, wms = ct.stability_margins(g)
    t = np.linspace(0, 6, 31)
    closed = ct.feedback(g, 1)
    zoh, tus = ct.c2d(g, 0.1, "zoh"), ct.c2d(g, 0.1, "tustin")
    out["systems"][name] = {"num": num, "den": den, "w": w.tolist(), "h": c(g(1j * w)), "gm": None if np.isinf(gm) else float(gm), "pm": None if np.isinf(pm) else float(pm),
                            "sm": float(sm), "wpc": None if np.isnan(wpc) else float(wpc), "wgc": None if np.isnan(wgc) else float(wgc), "stable": bool(np.all(closed.poles().real < 0)),
                            "t": t.tolist(), "step": ct.step_response(closed, t).y[0, 0].tolist(), "impulse": ct.impulse_response(g, t).y[0, 0].tolist(),
                            "zoh": [zoh.num[0][0].tolist(), zoh.den[0][0].tolist()], "tustin": [tus.num[0][0].tolist(), tus.den[0][0].tolist()], "closed_poles": c(np.sort_complex(closed.poles()))}
rng = np.random.default_rng(7)
a, b, cc = rng.normal(size=(5, 5)).round(3), rng.normal(size=(5, 2)).round(3), rng.normal(size=(2, 5)).round(3)
q, r = np.diag([1.0, 2, 3, 4, 5]), np.diag([1.0, 0.5])
plant, ctrl = ct.ss(a, b, cc, np.zeros((2, 2))), ct.ss(-np.eye(2), np.eye(2), 0.3 * np.eye(2), 0.1 * np.eye(2))
loop = ct.feedback(plant, ctrl)
kal, p, _ = ct.lqe(ct.ss(a, np.eye(5), cc, np.zeros((2, 5))), q, r)
out["several paths"] = {"a": a.tolist(), "b": b.tolist(), "c": cc.tolist(), "q": q.tolist(), "r": r.tolist(), "lqr": ct.lqr(a, b, q, r)[0].tolist(), "dlqr": ct.dlqr(a, b, q, r)[0].tolist(),
                        "kalman": kal.tolist(), "zeros": c(np.sort_complex(plant.zeros())), "feedback_at_2j": [c(row) for row in loop(2j)], "series_at_2j": [c(row) for row in (ctrl * plant)(2j)]}
Path(__file__).with_name("control-reference.json").write_text(json.dumps(out, indent=0) + "\n")

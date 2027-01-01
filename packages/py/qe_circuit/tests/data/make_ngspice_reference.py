"""Runs ngspice as a separate program on netlists written here and stores its answers as numbers.

    python packages/py/qe_circuit/tests/data/make_ngspice_reference.py

ngspice is not a dependency: the tests read ngspice-reference.json only. Both programs get the same text.
"""
import json
import re
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).parent
OPTIONS = ".options reltol=1e-7 abstol=1e-15 vntol=1e-9 chgtol=1e-18 gmin=1e-12 numdgt=12 trtol=1\n"
DIODE = ".model DX D (IS=2.5n N=1.8 RS=0.5 CJO=4p VJ=0.7 M=0.4 TT=5n BV=40 IBV=1u EG=1.11 XTI=3)\n"
NPN = ".model QX NPN (IS=2e-14 BF=180 BR=4 NF=1.01 VAF=80 VAR=25 IKF=0.1 ISE=5e-14 NE=1.6 ISC=1e-13 NC=1.8 RB=20 RC=1 RE=0.3 CJE=12p VJE=0.7 MJE=0.35 CJC=5p VJC=0.6 MJC=0.4 TF=0.5n TR=40n XTB=1.4)\n"
PNP = NPN.replace("QX NPN", "QY PNP")
NMOS = ".model MX NMOS (LEVEL=1 VTO=0.9 KP=80u LAMBDA=0.02 GAMMA=0.5 PHI=0.65 RD=5 RS=5 IS=1e-15)\n"
PMOS = ".model MY PMOS (LEVEL=1 VTO=-0.9 KP=30u LAMBDA=0.03 GAMMA=0.4 PHI=0.65 IS=1e-15)\n"

REST = {
    "diode forward": ("V1 1 0 5\nR1 1 2 1k\nD1 2 0 DX\n" + DIODE, 27),
    "diode forward, hot": ("V1 1 0 5\nR1 1 2 1k\nD1 2 0 DX\n" + DIODE, 100),
    "diode forward, cold": ("V1 1 0 5\nR1 1 2 1k\nD1 2 0 DX\n" + DIODE, -40),
    "bridge": ("V1 a b 12\nD1 a p DX\nD2 b p DX\nD3 n a DX\nD4 n b DX\nRL p n 470\nR0 n 0 1\n" + DIODE, 27),
    "npn with divider": ("VCC c 0 12\nR1 c b 47k\nR2 b 0 10k\nRC c o 4.7k\nRE e 0 1k\nQ1 o b e QX\n" + NPN, 27),
    "npn with divider, hot": ("VCC c 0 12\nR1 c b 47k\nR2 b 0 10k\nRC c o 4.7k\nRE e 0 1k\nQ1 o b e QX\n" + NPN, 85),
    "npn saturated": ("VCC c 0 5\nRB c b 10k\nRC c o 1k\nQ1 o b 0 QX\n" + NPN, 27),
    "npn strong current": ("VCC c 0 5\nRB c b 330\nRC c o 10\nQ1 o b 0 QX\n" + NPN, 27),
    "npn reversed": ("VCC c 0 5\nRB c b 100k\nRE c e 1k\nQ1 0 b e QX\n" + NPN, 27),
    "complementary pair": ("VCC c 0 9\nVEE d 0 -9\nVI i 0 1.3\nRB i b 1k\nQ1 c b o QX\nQ2 d b o QY\nRL o 0 100\n" + NPN + PNP, 27),
    "current mirror": ("VCC c 0 10\nR1 c b 10k\nQ1 b b 0 QX\nQ2 o b 0 QX\nR2 c o 2k\n" + NPN, 27),
    "nmos saturation with body": ("VD d 0 5\nVG g 0 3\nRS s 0 2k\nM1 d g s 0 MX W=20u L=2u\n" + NMOS, 27),
    "nmos triode": ("VD c 0 5\nR1 c d 50k\nVG g 0 5\nM1 d g 0 0 MX W=20u L=2u\n" + NMOS, 27),
    "cmos inverter near its middle": ("VDD v 0 5\nVI i 0 2.2\nM1 o i 0 0 MX W=10u L=2u\nM2 o i v v MY W=20u L=2u\nR1 o 0 1meg\n" + NMOS + PMOS, 27),
}
AC = {
    "npn stage": ("VCC c 0 12\nVI i 0 DC 0 AC 1\nRS i x 600\nC1 x b 1u\nR1 c b 47k\nR2 b 0 10k\nRC c o 4.7k\nRE e 0 1k\nCE e 0 47u\nQ1 o b e QX\n" + NPN, "o"),
    "diode as a capacitor": ("V1 1 0 DC -5 AC 1\nR1 1 2 10k\nD1 2 0 DX\n" + DIODE, "2"),
}
NOISE = ("VCC c 0 12\nVI i 0 DC 0 AC 1\nRS i x 600\nC1 x b 1u\nR1 c b 47k\nR2 b 0 10k\nRC c o 4.7k\nRE e 0 1k\nCE e 0 47u\nQ1 o b e QX\n" + NPN, "o", "VI")
TIME = {
    "rectifier": ("V1 1 0 SIN(0 10 50)\nRS 1 2 2\nD1 2 3 DX\nC1 3 0 100u\nR1 3 0 500\n" + DIODE, "3", 60e-3, 20e-6),
    "switched transistor": ("VCC c 0 5\nVI i 0 PULSE(0 5 100n 10n 10n 1u 2.5u)\nRB i b 4.7k\nRC c o 1k\nQ1 o b 0 QX\n" + NPN, "o", 2.5e-6, 1e-9),
    "swinging circuit": ("V1 1 0 PULSE(0 1 1u 1n 1n 1 2)\nR1 1 2 20\nL1 2 3 100u\nC1 3 0 10n\n", "3", 60e-6, 50e-9),
}


def run(body, commands, temperature=27):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "c.cir"
        path.write_text(f"reference\n{body}{OPTIONS}.temp {temperature}\n.control\nset numdgt=12\nset width=200\nset filetype=ascii\nset wr_singlescale\n{commands}\nquit\n.endc\n.end\n", encoding="ascii")
        done = subprocess.run(["ngspice", "-b", str(path)], capture_output=True, text=True, cwd=folder, timeout=300)
        out = Path(folder) / "out.txt"
        if not out.exists():
            raise SystemExit(done.stdout[-2000:] + done.stderr[-2000:])
        return [[float(x) for x in line.split()] for line in out.read_text().splitlines() if line.strip()]


def nodes(body):
    """Every node of the cards, without ground."""
    count = {"V": 2, "R": 2, "C": 2, "L": 2, "D": 2, "Q": 3, "M": 4}
    return sorted({n for line in body.splitlines() if line[0] in count for n in line.split()[1: 1 + count[line[0]]]} - {"0"})


def main():
    version = re.search(r"ngspice-\d+", subprocess.run(["ngspice", "--version"], capture_output=True, text=True).stdout)[0]
    out = {"program": version, "options": OPTIONS.strip(), "rest": {}, "ac": {}, "noise": {}, "time": {}}
    for name, (body, temperature) in REST.items():
        names = nodes(body)
        row = run(body, f"op\nwrdata out.txt {' '.join(f'v({n})' for n in names)}", temperature)[0]
        out["rest"][name] = {"netlist": body, "temperature": temperature, "v": dict(zip(names, row[1:], strict=True))}
    for name, (body, node) in AC.items():
        rows = run(body, f"ac dec 2 10 100meg\nwrdata out.txt v({node})")
        out["ac"][name] = {"netlist": body, "node": node, "frequency": [r[0] for r in rows], "real": [r[1] for r in rows], "imaginary": [r[2] for r in rows]}
    body, node, source = NOISE
    rows = run(body, f"noise v({node}) {source} dec 2 10 10meg\nsetplot noise1\nwrdata out.txt onoise_spectrum")
    out["noise"] = {"netlist": body, "node": node, "source": source, "frequency": [r[0] for r in rows], "density": [r[1] for r in rows]}
    for name, (body, node, stop, step) in TIME.items():
        rows = run(body, f"tran {step} {stop} 0 {step}\nlinearize v({node})\nwrdata out.txt v({node})")
        pick = rows[:: max(1, len(rows) // 100)]
        out["time"][name] = {"netlist": body, "node": node, "stop": stop, "step": step, "t": [r[0] for r in pick], "v": [r[1] for r in pick]}
    (HERE / "ngspice-reference.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(version, {k: len(v) for k, v in out.items() if isinstance(v, dict)})


if __name__ == "__main__":
    main()

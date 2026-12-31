"""Compiles the test programs with avr-gcc 7.3.0 and avr-libc 2.0.0 and stores them in programs.json. Run by hand: python make.py

avr-gcc is a separate program. What it adds to a program comes from avr-libc (BSD style licence) and libgcc (with its runtime exception).
"""
import base64
import json
import subprocess
import tempfile
from pathlib import Path

here, out = Path(__file__).parent, {}
with tempfile.TemporaryDirectory() as folder:
    for source in sorted(here.glob("*.c")):
        elf, hexa = Path(folder) / "p.elf", Path(folder) / "p.hex"
        debug = source.stem == "debug"
        subprocess.run(["avr-gcc", "-mmcu=atmega328p", "-DF_CPU=16000000UL", "-Os", *(["-gdwarf-4"] if debug else ["-g0"]), "-std=gnu99", "-Wall", source.name, "-o", str(elf)], check=True, cwd=here)
        subprocess.run(["avr-objcopy", "-O", "ihex", "-R", ".eeprom", str(elf), str(hexa)], check=True)
        text = base64.b64encode(elf.read_bytes()).decode()
        out[source.stem] = ["elf:", *(text[k:k + 120] for k in range(0, len(text), 120))] if debug else hexa.read_text().split()
(here / "programs.json").write_text(json.dumps(out, indent=0) + "\n")

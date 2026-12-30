"""A solar plant from the drawing to the meter (Phase 4).

    layout.py       areas, keep-outs -> modules in space
    wiring.py       modules -> strings, combiners, inverters, cable lengths
    shade.py        which part of each module loses the direct light, for any direction of the sun
    electrical.py   module curves, strings with bypass diodes, inverter inputs
    simulate.py     weather hour by hour through all of it, with every loss named
"""

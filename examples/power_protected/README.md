# The sample plant with a complete protection scheme

The plant of `examples/power_v1`, an authored example and not a real site, with its relays, fuses and differential zones.
One gap is left on purpose and the study reports it: an earth fault at board A has no backup when the zone of the board fails. Step 9 of the note explains it.
All settings are for learning. Nothing here is a setting for a real plant, and the fuse is not the fuse of any maker.

The reasons behind every number: `docs/learning/protection-worked-example.md`.

In the program: copy this folder into your projects folder, open `power_protected`, choose Calculation, Protection coordination, Execute, and click
the faults on the drawing one after the other. The study case `T1 maintenance` shows the same with T1 out.

    uv run qe power plant examples/power_protected/network.json --study-command examples/power_protected/scheme.json --out out
    uv run qe power plant examples/power_protected/network.json --study-command examples/power_protected/scheme.json --scenario T1-out --out out

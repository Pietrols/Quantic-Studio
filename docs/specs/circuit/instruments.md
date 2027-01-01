# Virtual instruments (WP-6.26)

Parts of the drawing that read. Code: `qe_circuit/circuit/instruments.py` and `parts.py` (what they do to the circuit), `qe_circuit/meters.py` (what they show), `Instruments.tsx` and `bode.ts` (the screen).

## 1. The parts

| Type | Terminals | Load, when `loading` is on | Usual value |
| --- | --- | --- | --- |
| `voltmeter` | p, n | resistance and capacitance between p and n | 10 megohm, 100 pF |
| `ammeter` | p, n | resistance in the path | 0.037 ohm |
| `oscilloscope` | ch1 to ch4, com | the same for each channel, to com | 1 megohm, 14 pF |
| `signal_generator` | p, n | resistance at the output | 50 ohm |
| `power_meter` | p, n (current); vp, vn (voltage) | resistance in the current path, resistance across the voltage path | none |
| `bode_plotter` | in, out, com | as the oscilloscope | 1 megohm, 14 pF |

Sources of the usual values: `docs/sources/entries/circuit-instruments-2027-01-01.yaml`. Voltmeter and ammeter without fields are ideal, so models from before this version give the numbers they gave. The editor places them with the usual values (`typical` in the catalogue).

The resistances inside make thermal noise in the noise study, like any resistor. Current is positive from `p` to `n`. The power meter shows positive power when the load is behind `n`.

## 2. Three studies

`POST .../circuits/runs` takes `study`; the terminal takes `--study`.

| Study | Reads | Waveforms |
| --- | --- | --- |
| `transient` | the end of a run over time | yes |
| `operating_point` | the point of rest: capacitors charged, coils at rest | no |
| `ac` | the Bode plotters, small signals around the point of rest | no |

The readings are in `result.values.instruments`: for each instrument `element`, `type`, `title`, `state`, `window_s`, `rows` (`name`, `of`, `value`, `unit`, `text`), `face` (what stands on the sheet) and `note`; for a Bode plotter also `curve` and `corners`. The text is made by the engine, so browser and terminal cannot differ.

## 3. Which part of a run counts

1. The second half of the run gives the middle between least and greatest value.
2. Each climb through that middle begins a period. It must come from 10 percent of the swing below to 10 percent above, so ripple counts once.
3. If the last two periods are equally long within 1 percent, the signal repeats. All whole periods in the second half that are equally long are read.
4. Otherwise the last tenth of the run is read.

`state` says which it was: `repeats`, `steady`, or `moving` with a note. `moving` also means that the last two periods differ by more than 1 percent in their effective value.

Both paths of the power meter are read over the same periods.

| Reading | Formula |
| --- | --- |
| Mean | 1/T integral x dt |
| Effective | sqrt(1/T integral x^2 dt), with the direct part |
| Active power | 1/T integral v i dt |
| Apparent power | effective voltage times effective current |
| Power factor | active / apparent |

The integrals are exact for straight lines between the recorded rows. For a sine with N rows in a period the effective value is then too small by about (2 pi / N)^2 / 12: 0.03 percent for 100 rows. Below 40 rows a note asks for a smaller largest step.

## 4. Bode plotter

`size = 20 log10 |v(out) / v(in)|`, both against `com`. A corner frequency is the nearest one on each side of the greatest value where the size is 3.01 dB lower. When the greatest value lies at the edge of the range and the curve still climbs there by more than 3 dB per decade, no corner is given.

The test signal comes from the sources with a value for `ac`. If no source has one, the only signal generator gives it, else the only voltage source, and the result says so. With more than one the study is refused.

Circuits with ideal switches, logic or signal blocks have no small-signal answer around a point of rest. The study is refused and names the element.

## 5. On the screen

- The sheet shows the newest reading of each instrument, from whatever study. After a change of the circuit the words "before the change" stand under it. Moving a part on the sheet changes nothing.
- The page Instruments shows one stored run with all its readings.
- The cursor of the Bode diagram moves with the arrow keys, `C` goes to a corner, a frequency can be typed as `1k5`.

Not in this version: a report of the instruments, sweeps with a real signal at each frequency, and probes with a divider (enter their load as resistance and capacitance).

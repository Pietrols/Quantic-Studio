# Circuits in a project, and their runs (WP-6.04)

## 1. The document

`circuits.json` holds models and drawings side by side. Both parts follow the contracts of CC-24; the document adds nothing to them.

```
{"schema_version": "1.0.0", "circuits": [{"model": {...}, "diagram": {...}}]}
```

- A circuit is known by the `model_id` of its model. It names a folder of results, so it begins with a letter or digit and holds at most 80 letters, digits, dots, dashes and underscores.
- **Saved** is what keeps its form: valid parts, IDs used once, and a drawing that shows only what exists. An unfinished circuit can be saved.
- **Run** is what also compiles: every input has a line, every field has a value within its limits. All open inputs are told together, and so are all wrong fields.

## 2. Life of a run

```
check the etag  ->  compile  ->  queued  ->  running (progress = share of the simulated time)  ->  one end
```

| End | lifecycle | convergence | valid | Waveforms |
| --- | --- | --- | --- | --- |
| reached the stop time | completed | converged | yes | kept |
| the solver could not go on | completed | not_converged | no | kept up to there, as evidence |
| time or size limit | completed | not_converged | no | kept up to there, with `TIME_LIMIT` or `WAVEFORM_LIMIT` |
| cancelled | cancelled | not_evaluated | no | removed |
| the process died | failed | not_evaluated | no | removed |

A run may calculate for five times the limit of the service, ten minutes by default. It ends by itself ten seconds before, so its values are not lost. Waveforms stop at 1 GB.

While a run works, its waveforms are in `.pending-<run>`. Only a finished run gives them their name, and only then the result is written. A folder that a dead server left is removed by the next run of the circuit.

## 3. Current or stale

The input hash is the fingerprint of the model, the same in the terminal and in the service. Position on the drawing, display names and the order of lists do not count. A result is stale as soon as the saved model has another fingerprint.

## 4. Looking at waveforms

| Address | Gives | For |
| --- | --- | --- |
| `view` | the least and the greatest value of each group of rows | a screen |
| `rows`, `csv` | every value as recorded | readings, other programs |

A number that is shown as a reading is never taken from the view.

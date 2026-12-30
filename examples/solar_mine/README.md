# Solar plant at a mine

A made-up mill at a mine in the Copperbelt, with 400 V, load shedding, a battery and a generator. All data are invented for this
example: modules, inverter, prices, demand and the twelve average days of weather. Do not use them for a real plant.

| File | Holds |
|---|---|
| `network.json` | 11 kV supply, transformer, 400 V board and the load of the mill |
| `solar.json` | two designs of the same field (rows, trackers), one set of conditions, one operation, two studies |
| `solar/average-days.json` | the weather, made from twelve monthly sums |

Open it: `uv run qe-api --project-root examples`, start the web app, open the project `solar_mine` and choose **Solar**.

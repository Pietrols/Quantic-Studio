# Hypothetical power station on network v1

An authored example, not a real site: two generators with their transformers, a 220 kV yard with a town load, and two parallel
lines of 120 km to the national grid. All data are invented round numbers.

    uv run qe power loadflow examples/power_station_v1/network.json --study-command examples/power_station_v1/loadflow.json --out out
    uv run qe power plant examples/power_station_v1/network.json --study-command examples/power_station_v1/transient-stability.json --out out
    uv run qe power plant examples/power_station_v1/network.json --study-command examples/power_station_v1/stability-with-controls.json --out out
    uv run qe power plant examples/power_station_v1/network.json --study-command examples/power_station_v1/optimal-power-flow.json --out out

stability-with-controls.json adds salient-pole rotors, voltage regulators, one stabiliser and hydro governors to the same fault.

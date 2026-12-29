"""Size of a station battery from its duty cycle.

A battery gives less charge when it is emptied fast. The curve of a reference cell says how much current it can hold for a
time t down to the end voltage. K(t) = rated ampere-hours / that current is the capacity needed per ampere.

    order the load into periods with constant current A1, A2, ...
    for every section, which ends with one period:
        size = sum over its periods of (A(p) - A(p-1)) K(time from the start of p to the end of the section)
    the largest section counts; loads that may come at any moment are added to it
    cells in series from the voltage window, then factors for temperature, reserve and ageing

The sections matter: a short high load at the end can need more than the whole day before it. The method is old and public:
E. A. Hoxie, AIEE Transactions 1954; IEEE 485 describes it too, but we do not own that standard. No value from it is used:
curve and factors come from the user.
"""
import math

from qe_power.native.study import StudyError, axis, chart, column, fact, table

SHORTEST = 1.0  # minutes: the voltage dip of a very short load is that of a load of about a minute
ASSUMPTIONS = [
    "Every load that lasts less than a minute counts as a full minute",
    "A load given in watts draws its largest current, at the lowest battery voltage",
    "The cell scales with its size: twice the ampere-hours give twice the current at the same voltage",
    "Between the points of the curve, time and current are interpolated on logarithmic scales",
    "The voltage drop in the cables to the loads is not calculated. Allow for it in the lowest battery voltage",
]


def hours_per_ampere(command, minutes):
    """K(t) in hours: ampere-hours of the reference cell for each ampere it must deliver during t."""
    curve = sorted((p["minutes"], p["amperes"]) for p in command["curve"])
    if minutes < curve[0][0] * (1 - 1e-9) or minutes > curve[-1][0] * (1 + 1e-9):
        raise StudyError(f"The cell curve covers {curve[0][0]:g} to {curve[-1][0]:g} min, but the duty cycle needs {minutes:g} min. Add a point from the data sheet")
    for (t0, i0), (t1, i1) in zip(curve, curve[1:], strict=False):
        if minutes <= t1:
            part = math.log(minutes / t0) / math.log(t1 / t0)
            return command["cell_ah"] / (i0 * (i1 / i0) ** part)
    return command["cell_ah"] / curve[-1][1]


def periods(loads):
    """[(start, end, amperes)] with constant current, from the first to the last fixed load."""
    edges = sorted({t for _, start, length in loads for t in (start, start + length)})
    return [(a, b, sum(i for i, start, length in loads if start <= a + 1e-9 and start + length >= b - 1e-9)) for a, b in zip(edges, edges[1:], strict=False)]


def section_size(command, parts):
    """(ampere-hours, working) for the section that ends with the last of these periods."""
    end, before, total, working = parts[-1][1], 0.0, 0.0, []
    for start, _, amperes in parts:
        step = amperes - before
        if step:
            k = hours_per_ampere(command, end - start)
            total += step * k
            working.append((start, end - start, step, k, step * k))
        before = amperes
    return total, working


def battery_study(model, command, grid_ids, progress):
    curve = sorted((p["minutes"], p["amperes"]) for p in command["curve"])
    if any(b[1] >= a[1] for a, b in zip(curve, curve[1:], strict=False)):
        raise StudyError("The cell curve must fall: a cell holds a smaller current for a longer time")
    cells = math.floor(command["v_max_v"] / command["charge_v_per_cell"] + 1e-9)
    if cells < 1:
        raise StudyError("The highest voltage is below the charging voltage of one cell")
    end_voltage = command["v_min_v"] / cells
    if command["curve_end_v"] < end_voltage - 1e-9:
        raise StudyError(f"The loads need {end_voltage:.3f} V per cell at the end, but the curve goes down to {command['curve_end_v']:g} V. Take the curve for {end_voltage:.3f} V or higher")

    def amperes(load):
        return load["value"] if load["unit"] == "A" else load["value"] / command["v_min_v"]

    fixed = [(amperes(r), r["start_min"], max(r["duration_min"], SHORTEST)) for r in command["loads"] if not r["any_time"]]
    loose = [(r["name"], amperes(r), max(r["duration_min"], SHORTEST)) for r in command["loads"] if r["any_time"]]
    parts = periods(fixed)
    sections = [section_size(command, parts[:k]) for k in range(1, len(parts) + 1)]
    progress(1, 1, "sections")
    worst = max(range(len(sections)), key=lambda k: sections[k][0]) if sections else None
    base = sections[worst][0] if sections else 0.0
    extra = [(name, i, t, hours_per_ampere(command, t), i * hours_per_ampere(command, t)) for name, i, t in loose]
    plain = base + sum(e[4] for e in extra)
    needed = plain * command["temperature_factor"] * command["reserve_factor"] * command["ageing_factor"]
    strings = max(1, math.ceil(needed / command["cell_ah"] - 1e-9))
    return {
        "method": "duty_cycle_sections",
        "summary": [fact("Capacity needed", needed, "Ah", 1), fact("Cells in series", cells, "", 0), fact("Strings of the reference cell", strings, "", 0), fact("Installed", strings * command["cell_ah"], "Ah", 0),
                    fact("End voltage per cell", end_voltage, "V"), fact("Section that decides", None if worst is None else f"ends after {parts[worst][1]:g} min")],
        "tables": [
            table("Load periods", [column("From", "min", 1), column("To", "min", 1), column("Current", "A", 1)], [(None, list(p)) for p in parts]),
            table("Sections", [column("Section", "", 0), column("Ends after", "min", 1), column("Capacity", "Ah", 1), column("Remark")], [(None, [k + 1, parts[k][1], s[0], "decides" if k == worst else ""]) for k, s in enumerate(sections)]),
            table("Working of the section that decides", [column("From", "min", 1), column("Until the end", "min", 1), column("Change of current", "A", 1), column("K", "Ah/A"), column("Capacity", "Ah", 1)],
                  [(None, list(w)) for w in sections[worst][1]] if sections else []),
            table("Loads that may come at any moment", [column("Load"), column("Current", "A", 1), column("Duration", "min", 1), column("K", "Ah/A"), column("Capacity", "Ah", 1)], [(None, list(e)) for e in extra],
                  "Added to the section that decides, because they can come at its worst moment."),
        ],
        "charts": [chart("Duty cycle", axis("Time", "min"), axis("Current", "A"), [("Fixed loads", [t for a, b, _ in parts for t in (a, b)], [i for _, _, i in parts for _ in (0, 1)])])] if parts else [],
        "working": ["K(t) = rated Ah / current the cell holds for t", "Section = sum of (A(p) - A(p-1)) K(time to the end of the section)",
                    f"Cells = highest voltage / charging voltage per cell = {command['v_max_v']:g} / {command['charge_v_per_cell']:g}, rounded down",
                    f"{plain:.1f} Ah x {command['temperature_factor']:g} (temperature) x {command['reserve_factor']:g} (reserve) x {command['ageing_factor']:g} (ageing) = {needed:.1f} Ah"],
        "assumptions": ASSUMPTIONS,
    }, []

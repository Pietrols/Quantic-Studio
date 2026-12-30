"""Capacitor placement: which banks, where, and is it worth the money?

    for a trial (steps at each candidate place):
        run a load flow at every load level
        cost = present value of the losses over the planning period + price of the banks
        fault = how far voltages lie outside their band, summed
    a trial is better when its fault is smaller, or when the fault is equal and the cost is lower

    few trials: calculate all of them, so the answer is the best one on the list
    many:       from nothing, make the best single change until none helps; then the same from the full list
"""
import math
from dataclasses import replace
from itertools import product

import numpy as np

from qe_power.native.core import compile_model
from qe_power.native.loadflow.newton import solve_nr
from qe_power.native.loadflow.options import Options
from qe_power.native.loadflow.report import without_supply
from qe_power.native.protection.through import ThroughFault
from qe_power.native.study import StudyError, axis, chart, column, fact, prepared, table

ALL_TRIALS = 600  # up to here every combination is calculated
SAME = 1e-9  # per unit of voltage: faults closer than this count as equal
SETTINGS = Options(1e-6, 50, consider_q_limits=True, max_iterations_outer=100)
ASSUMPTIONS = [
    "Banks stay switched on at every load level, with the same number of steps",
    "Tap positions stay where they are, and generators keep their schedule",
    "Only losses are priced. Charges for reactive energy or for maximum demand are not in the comparison",
    "All loads in service follow the load level together, at constant power factor",
]


def present_value(yearly, years, interest_percent):
    """Sum of yearly / (1 + i)^k for k = 1 to the last year; paid at the end of each year."""
    i = interest_percent / 100
    return yearly * (years if i == 0 else (1 - (1 + i) ** -years) / i)


class _Case:
    """One load level: the network with its loads scaled, ready for any set of banks."""

    def __init__(self, model, grid_ids, level):
        scale = level["load_percent"] / 100
        loads = [row | {"p_mw": row["p_mw"] * scale, "q_mvar": row["q_mvar"] * scale} for row in model["loads"]]
        outcome = compile_model({**model, "loads": loads}, grid_ids)
        if outcome.value is None:
            raise StudyError(diagnostics=outcome.diagnostics)
        self.level, self.snapshot, self.start = level, outcome.value, None

    def solve(self, banks):
        shot = self.snapshot
        found = solve_nr(replace(shot, shunts=(*shot.shunts, *banks)), SETTINGS, self.start)
        if not found.valid and self.start is not None:
            found = solve_nr(replace(shot, shunts=(*shot.shunts, *banks)), SETTINGS)
        if not found.valid:
            return None
        if self.start is None:
            self.start = found.voltage
        return np.abs(found.voltage), sum(f["loss_mw"] for f in found.flows.values())


class _Search:
    def __init__(self, model, command, grid_ids, progress):
        self.command, self.progress = command, progress
        self.cases = [_Case(model, grid_ids, level) for level in command["levels"]]
        shot = self.cases[0].snapshot
        missing = [p["terminal_id"] for p in command["places"] if p["terminal_id"] not in shot.terminal_to_node]
        if missing:
            raise StudyError(f"Not in service in this study: {', '.join(missing)}")
        self.nodes = [shot.terminal_to_node[p["terminal_id"]] for p in command["places"]]
        self.most = [p["max_steps"] for p in command["places"]]
        self.watched = sorted(set(shot.terminal_to_node.values()))
        self.seen = {}

    def trial(self, steps):
        """(fault, cost, per level (magnitudes, loss)). A load flow that fails has an infinite fault."""
        if steps not in self.seen:
            size = self.command["step_mvar"] / self.cases[0].snapshot.base_mva
            banks = [(node, 1j * size * n) for node, n in zip(self.nodes, steps, strict=True) if n]
            solved = [case.solve(banks) for case in self.cases]
            if any(s is None for s in solved):
                self.seen[steps] = math.inf, math.inf, None
            else:
                low, high = self.command["v_min_pu"], self.command["v_max_pu"]
                volts = np.array([s[0][self.watched] for s in solved])
                volts = np.where(volts > 0, volts, np.nan)  # terminals without supply are no fault of a bank
                fault = float(np.nansum(np.maximum(low - volts, 0) + np.maximum(volts - high, 0)))
                self.seen[steps] = fault, self.price(steps) + self.losses_value(solved), solved
            self.progress(len(self.seen), 0, " + ".join(str(n) for n in steps))
        return self.seen[steps]

    def price(self, steps):
        c = self.command
        return sum(c["place_cost"] + n * c["step_cost"] for n in steps if n)

    def losses_mwh(self, solved):
        return sum(case.level["hours"] * s[1] for case, s in zip(self.cases, solved, strict=True))

    def losses_value(self, solved):
        c = self.command
        return present_value(self.losses_mwh(solved) * c["energy_cost_per_mwh"], c["years"], c["interest_percent"])

    def better(self, new, old):
        a, b = self.trial(new), self.trial(old)
        if math.isinf(a[0]):
            return False
        if abs(a[0] - b[0]) > SAME:
            return a[0] < b[0]
        return a[1] < b[1] - 1e-9 * abs(b[1])

    def best_of(self, trials):
        best = None
        for trial in trials:
            if best is None or self.better(trial, best):
                best = trial
        return best

    def around(self, steps):
        """Every trial one change away: one step more or less, or one step moved to another place."""
        for k, n in enumerate(steps):
            if n < self.most[k]:
                yield steps[:k] + (n + 1,) + steps[k + 1:]
            if n:
                fewer = steps[:k] + (n - 1,) + steps[k + 1:]
                yield fewer
                yield steps[:k] + (0,) + steps[k + 1:]  # giving up a place saves its fixed price
                for j, m in enumerate(fewer):
                    if j != k and m < self.most[j]:
                        yield fewer[:j] + (m + 1,) + fewer[j + 1:]

    def climb(self, steps):
        path = [steps]
        while True:
            following = self.best_of([path[-1], *self.around(path[-1])])
            if following == path[-1]:
                return path
            path.append(following)

    def run(self):
        """(best steps, path to it, whether every combination was calculated)."""
        nothing = (0,) * len(self.most)
        if math.prod(n + 1 for n in self.most) <= ALL_TRIALS:
            best = self.best_of(product(*(range(n + 1) for n in self.most)))
            return best, [nothing, best] if best != nothing else [nothing], True
        paths = [self.climb(nothing), self.climb(tuple(self.most))]
        path = paths[1] if self.better(paths[1][-1], paths[0][-1]) else paths[0]
        return path[-1], path, False


def _resonance(model, command, grid_ids, steps):
    """Order where each bank and the network resonate in parallel: sqrt(Sk'' / Qc), with one bank on its own."""
    orders = {}
    try:
        faults = ThroughFault(model, {"case": "max", "voltage_pu": 1.0}, grid_ids)
    except StudyError:
        return orders  # the network has no fault data, so the hint is left out
    level = {t["id"]: t["nominal_kv"] for t in model["terminals"]}
    for place, n in zip(command["places"], steps, strict=True):
        if n:
            name = place["terminal_id"]
            power = math.sqrt(3) * level[name] * faults.at(name)[0]
            orders[name] = math.sqrt(power / (n * command["step_mvar"])) if power else None
    return orders


def capacitor_study(model, command, grid_ids, progress):
    whole, notes = prepared(model, grid_ids)
    search = _Search(model, command, grid_ids, progress)
    nothing = (0,) * len(search.most)
    if math.isinf(search.trial(nothing)[0]):
        raise StudyError("The load flow without new banks does not converge at one of the load levels")
    # Which terminals have supply follows from the topology, so it is the same at every load level and with every bank.
    alive = search.trial(nothing)[2][0][0] > 0
    lost = [p["terminal_id"] for p, node in zip(command["places"], search.nodes, strict=True) if not alive[node]]
    if lost:
        raise StudyError(f"No supply at {', '.join(lost)}, so a bank there does nothing. Close the switch or take the place off the list")
    dead = without_supply(model, {"terminals": [{"terminal_id": t, "supplied": bool(alive[k])} for t, k in whole.terminal_to_node.items()]})
    best, path, complete = search.run()
    (fault, cost, solved), (fault_before, cost_before, before) = search.trial(best), search.trial(nothing)
    names = {}
    for name, node in whole.terminal_to_node.items():
        names.setdefault(node, name)
    low, high = command["v_min_pu"], command["v_max_pu"]
    violations = list(dead)
    for case, (volts, _) in zip(search.cases, solved, strict=True):
        for node in search.watched:
            v = float(volts[node])
            if v > 0 and not low - 1e-9 <= v <= high + 1e-9:
                violations.append({"element_id": names[node], "kind": f"voltage at {case.level['load_percent']:g} % load", "value": v, "limit": low if v < low else high, "unit": "pu"})
    saved = search.losses_mwh(before) - search.losses_mwh(solved)
    price = search.price(best)
    yearly = saved * command["energy_cost_per_mwh"]
    orders, unit = _resonance(model, command, grid_ids, best), command["step_mvar"]

    def extreme(result):
        volts = [(float(result[0][n]), names[n]) for n in search.watched if result[0][n] > 0]
        return min(volts), max(volts)

    levels = []
    for case, old, new in zip(search.cases, before, solved, strict=True):
        (a, _), (b, _) = extreme(old)
        (c, weak), (d, strong) = extreme(new)
        levels.append((None, [case.level["load_percent"], case.level["hours"], 1000 * old[1], 1000 * new[1], a, c, weak, b, d, strong]))
    messages = []
    if dead:
        messages.append(f"Without supply: {', '.join(row['element_id'] for row in dead)}. Voltages, losses and money below are those of the supplied part only")
    if not any(best):
        messages.append("No bank on the list pays for itself, and the voltages need none" if fault_before <= SAME else "No bank on the list improves the voltages")
    if not complete:
        messages.append(f"{len(search.seen)} trials calculated, not all. No single change improves the answer, but a very different set could still be better")
    if fault > SAME:
        messages.append("Some voltages stay outside the band with every set that was tried")
    for name, order in orders.items():
        if order:
            messages.append(f"{name}: the bank and the network resonate near order {order:.1f}. Run the harmonic study before you buy it")
    return {
        "method": "exhaustive" if complete else "local_search", "limits_checked": True, "violations": violations,
        "summary": [fact("New capacitors", unit * sum(best), "Mvar"), fact("Price", price, "", 0), fact("Losses saved per year", saved, "MWh", 1), fact("Money saved per year", yearly, "", 0),
                    fact("Gain over the period, present value", cost_before - cost, "", 0), fact("Paid back after, without interest", price / yearly if price and yearly > 0 else None, "years", 1)],
        "tables": [
            table("Banks to install", [column("Terminal"), column("Steps", "", 0), column("Size", "Mvar"), column("Price", "", 0), column("Resonance near order", "", 1)],
                  [(p["terminal_id"], [p["terminal_id"], n, n * unit, command["place_cost"] + n * command["step_cost"], orders.get(p["terminal_id"])]) for p, n in zip(command["places"], best, strict=True) if n]),
            table("Load levels", [column("Load", "%", 0), column("Hours per year", "", 0), column("Losses now", "kW", 1), column("Losses then", "kW", 1), column("Lowest voltage now", "pu", 4), column("Then", "pu", 4), column("At"),
                                  column("Highest voltage now", "pu", 4), column("Then", "pu", 4), column("At")], levels),
            table("Money over the planning period", [column("Item"), column("Without", "", 0), column("With", "", 0)],
                  [(None, ["Losses, present value", search.losses_value(before), search.losses_value(solved)]), (None, ["Banks", 0, price]), (None, ["Together", cost_before, cost])],
                  "In the currency of the prices you entered."),
            table("Steps of the search", [column("Change", "", 0), *(column(p["terminal_id"], "steps", 0) for p in command["places"]), column("Voltage outside the band", "pu", 4), column("Cost", "", 0)],
                  [(None, [k, *steps, search.trial(steps)[0], search.trial(steps)[1]]) for k, steps in enumerate(path)], "All combinations were calculated; the first and the best are shown." if complete else "Each line is the best single change of the line before."),
        ],
        "charts": [chart("Losses by load level", axis("Load", "%"), axis("Losses", "kW"), [
            (name, *zip(*sorted((case.level["load_percent"], 1000 * r[1]) for case, r in zip(search.cases, result, strict=True)), strict=True)) for name, result in (("Now", before), ("With the banks", solved))])],
        "messages": messages,
        "working": ["Cost = price of the banks + sum over the years of (losses per year x energy price) / (1 + i)^year",
                    f"{command['years']} years at {command['interest_percent']:g} %: one unit of money per year is worth {present_value(1, command['years'], command['interest_percent']):.3f} today",
                    "Resonance near order sqrt(Sk'' / Qc)"],
        "assumptions": ASSUMPTIONS,
    }, notes

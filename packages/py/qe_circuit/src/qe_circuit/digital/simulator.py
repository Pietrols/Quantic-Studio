"""Event-driven simulation of digital circuits (WP-6.35).

Time is a whole number of picoseconds, so equal times are equal and nothing is rounded twice. All events of one instant are taken in the
order in which they were made. Outputs without a delay act at the same instant but one turn later (a delta), so every part of a turn sees
the same levels, whatever the order of the drawing.

    take the next instant -> set drivers -> resolve the nodes that changed -> ask the parts that read them -> they plan new events
"""
from __future__ import annotations

import heapq

from qe_circuit.base import Element, P
from qe_circuit.errors import CircuitError

from .values import plain, resolve

PS = 1e-12
NEVER = 1e9               # s; longer than any run, and still a whole number of picoseconds
DELTAS = 10_000           # turns at one instant before the loop counts as endless
EVENTS = 50_000_000
NOTES = 1_000             # most reports that are kept


def picoseconds(seconds, part=None, field="delay"):
    out = round(max(min(seconds, NEVER), -NEVER) / PS)
    if part is not None and seconds > 0 and out == 0:
        part.fail(field, "is shorter than 1 ps, the smallest time of the digital engine")
    return out


DELAYS = {"rise": P(0.0, "s", low=0, high=1e3, help="Delay until the output goes high"), "fall": P(0.0, "s", low=0, high=1e3, help="Delay until the output goes low")}


class Node:
    """A digital node with everything that drives it. `owner` is a pin of the circuit side: then the voltage there decides what is read."""

    def __init__(self, name):
        self.name, self.drivers, self.readers, self.owner = name, {}, [], None
        self.value, self.driven, self.clash = "U", "U", None


class Output:
    """One output of one part, with the changes that are planned for it."""

    def __init__(self, part, port, node):
        self.part, self.port, self.node, self.value, self.plan = part, port, node, "U", []


class Logic(Element):
    """A digital part. `reads` and `drives` name its terminals; a terminal may be in both."""
    reads: tuple = ()
    drives: tuple = ()
    memory = False            # parts with memory are asked only after everything else has settled at the start
    sees_drivers = False      # asked again also when one of several drivers of its node changes and the level stays
    optional: dict = {}       # value of a terminal that is left open: {"reset": "0"}
    P: dict = {}

    def begin(self, sim):
        """Called once at the start, before the first evaluate."""

    def evaluate(self, sim, changed):
        """`changed` holds the terminals whose level is new; it is empty for the first call."""
        raise NotImplementedError

    def wake(self, sim, tag):
        """A time asked for with sim.wake has come."""

    # Short forms for the parts:

    def level(self, name):
        """0, 1 or X at a terminal."""
        node = self.at.get(name)
        if node is None:
            return self.optional.get(name, "X")
        return plain(node.value)

    def levels(self, names):
        return [self.level(n) for n in names]

    def put(self, sim, port, value, kind="inertial"):
        """Drives an output after the delay for this direction."""
        out = self.out.get(port)
        if out is None:
            return
        rise, fall = self.delays
        sim.plan(out, value, rise if value in "1H" else fall if value in "0L" else min(rise, fall), kind)

    def finish(self, sim):
        """The run is over at sim.now; a part that computed ahead comes back to this time."""

    def explain(self):
        """(equation, substituted, result) for the working, from the levels of this instant."""
        def said(ports):
            return ", ".join(f"{k} = {self.at[k].value}" for k in ports if k in self.at)
        return self.title, said(self.reads)[:300] or "no inputs", said(self.drives)[:300] or "no outputs"

    def report(self, sim, code, message, field="timing"):
        sim.report(code, f"{message}", self.path, field)


class Simulator:
    def __init__(self, parts, nodes, on_change=None):
        """parts: Logic elements; nodes: {name: [(path, terminal), ...]}."""
        self.parts = sorted(parts, key=lambda p: p.path)
        self.now, self.count, self.order, self.queue = 0, 0, 0, []
        self.on_change = on_change                       # on_change(time, node) after every turn in which a node changed
        self.reports, self.missed, self.swallowed = [], 0, 0
        self.moves = 0                                   # changes of any node, to see whether there is something new
        self.nodes = {name: Node(name) for name in nodes}
        at = {tuple(end): self.nodes[name] for name, ends in nodes.items() for end in ends}
        for number, part in enumerate(self.parts):
            part.number = number
            part.at = {t: at[part.path, t] for t in part.terminals if (part.path, t) in at}
            part.delays = tuple(picoseconds(part.p.get(k, 0.0), part, k) for k in ("rise", "fall"))
            part.out = {}
            for port in part.drives:
                node = part.at.get(port)
                if node is not None:
                    part.out[port] = node.drivers[part.path, port] = Output(part, port, node)
            for port in part.reads:
                if port in part.at:
                    part.at[port].readers.append((part, port))
        self.settled = self.awake = self.started = False

    def add_node(self, name):
        self.nodes[name] = Node(name)
        return self.nodes[name]

    def start(self):
        """The levels at t = 0. First everything without memory settles, then the parts with memory look at their inputs for the first time.
        So a reset that is low from the start is never taken for unknown, and a clock that is high from the start is no edge."""
        self.settle()
        self.awaken()

    def restart(self):
        """Forgets everything, as if nothing had happened yet."""
        self.now, self.queue, self.reports, self.missed, self.swallowed, self.count = 0, [], [], 0, 0, 0
        self.settled = self.awake = self.started = False
        for node in self.nodes.values():
            node.value = node.driven = "U"
            node.clash = None
            for output in node.drivers.values():
                output.value = "U"
                output.plan.clear()

    def settle(self):
        self.settled = True
        for part in self.parts:
            part.begin(self)
        self._resolve(self.nodes.values(), {})
        for part in self.parts:
            if not part.memory:
                part.evaluate(self, frozenset())
        self.run(self.now)

    def awaken(self):
        self.awake = True
        for part in self.parts:
            if part.memory:
                part.evaluate(self, frozenset())
        self.run(self.now)
        self.started = True

    def finish(self, now):
        """The end of the run."""
        self.now = max(self.now, now)
        for part in self.parts:
            part.finish(self)

    # ---- planning ---------------------------------------------------------------------------------------------------------------------

    def plan(self, output, value, delay=0, kind="inertial"):
        """inertial: a new value replaces what is planned, so a pulse shorter than the delay does not get through.
        transport: a wire that passes every pulse; only later plans are dropped."""
        time, plan = self.now + delay, output.plan
        if kind == "inertial":
            if plan:
                if plan[-1][2] == value and len(plan) == 1:
                    return                                # the same is on its way already
                if output.value == value:
                    self.swallowed += 1
                plan.clear()
            if output.value == value:
                return
        else:
            while plan and plan[-1][0] >= time:
                plan.pop()
            if (plan[-1][2] if plan else output.value) == value:
                return
        self.order += 1
        item = (time, self.order, value)
        plan.append(item)
        heapq.heappush(self.queue, (time, self.order, output, item))

    def wake(self, part, time, tag=None):
        """Calls part.wake at a time from now on. Returns a handle that cancel takes."""
        self.order += 1
        handle = [part, tag]
        heapq.heappush(self.queue, (max(time, self.now), self.order, None, handle))
        return handle

    @staticmethod
    def cancel(handle):
        if handle:
            handle[0] = None

    def report(self, code, message, element, field):
        if len(self.reports) < NOTES:
            self.reports.append({"t_ps": self.now, "code": code, "message": message, "element": element, "field": field})
        else:
            self.missed += 1

    # ---- the run ------------------------------------------------------------------------------------------------------------------------

    def next_time(self):
        """Time of the next event that still counts, or None."""
        q = self.queue
        while q:
            _, _, output, item = q[0]
            if (item in output.plan) if output is not None else item[0] is not None:
                return q[0][0]
            heapq.heappop(q)
        return None

    def run(self, until):
        """All events up to and including `until`."""
        turn, here, turning = 0, None, set()
        while (time := self.next_time()) is not None and time <= until:
            turn = turn + 1 if time == here else 0
            here = self.now = time
            moved, woken = {}, []
            last = self.order                             # what is planned from here on belongs to the next turn
            while self.queue and self.queue[0][0] == time and self.queue[0][1] <= last:
                _, _, output, item = heapq.heappop(self.queue)
                if output is None:
                    if item[0] is not None:
                        woken.append(item)
                elif item in output.plan:
                    del output.plan[: output.plan.index(item) + 1]
                    output.value = item[2]
                    moved[id(output.node)] = output.node
                self.count += 1
            if self.count > EVENTS:
                raise CircuitError("EVENT_LIMIT", f"More than {EVENTS} digital events before t = {time * PS:.9g} s", "solver", "stop_s", "solver")
            changed = {}
            self._resolve(moved.values(), changed)
            if turn > DELTAS - 50:
                turning |= {_short(o.part.path) for n in moved.values() for o in n.drivers.values()}
            if turn > DELTAS:
                names = sorted(turning)
                raise CircuitError("ENDLESS_LOOP", f"At t = {time * PS:.9g} s these parts change each other without end and without any delay: {', '.join(names[:8])}. "
                                   "Give one of them a delay, or break the loop.", next(iter(moved.values())).name if moved else "digital", "rise", "nodes")
            for part, tag in woken:
                part.wake(self, tag)
            for part in sorted(changed, key=lambda p: p.number):
                if self.awake or not part.memory:
                    part.evaluate(self, frozenset(changed[part]))
        self.now = max(self.now, until)

    def _resolve(self, nodes, changed):
        fresh = []
        for node in nodes:
            for part, port in node.readers:
                if part.sees_drivers:
                    changed.setdefault(part, []).append(port)
            driven = resolve(o.value for o in node.drivers.values())
            if driven == "X" and sum(o.value in "01" for o in node.drivers.values()) > 1:
                self._clash(node)
            elif node.clash is not None:
                node.clash = None
            node.driven = driven
            if node.owner is None and driven != node.value:
                node.value = driven
                fresh.append(node)
        self._tell(fresh, changed)

    def _tell(self, nodes, changed):
        for node in nodes:
            self.moves += 1
            for part, port in node.readers:
                changed.setdefault(part, []).append(port)
            if self.on_change:
                self.on_change(self.now, node)

    def _clash(self, node):
        high, low = ([f"{_short(o.part.path)}.{o.port}" for o in node.drivers.values() if o.value == v] for v in "10")
        if node.clash != (high, low):
            node.clash = high, low
            self.report("BUS_CONFLICT", f"{', '.join(high)} drive {_short(node.name)} high while {', '.join(low)} drive it low", node.name, "terminals")

    def read(self, nodes_and_levels):
        """New levels that the circuit side sees at its pins, given as (node, level). Acts at the present instant."""
        changed, fresh = {}, []
        for node, level in nodes_and_levels:
            if node.value != level:
                node.value = level
                fresh.append(node)
        self._tell(fresh, changed)
        for part in sorted(changed, key=lambda p: p.number):
            if self.awake or not part.memory:
                part.evaluate(self, frozenset(changed[part]))
        self.run(self.now)


def _short(path):
    return path.partition("/")[2] or path

"""Analog channels: a raw number from outside becomes a value in a tag, with a quality (docs/specs/controller-channels.md).

A channel lives in continuous time. Its raw value changes at events; between two events the filter follows its closed formula, so what
the controller reads does not depend on how often it looks. Only the deadband and the last value that was passed on depend on the looks.

    raw --> no value yet? stale? --> limits --> straight line --> filter --> deadband --> tag
"""
from __future__ import annotations

import math
import sys

from qe_core.validation import diagnostic

from . import values as T
from .ir.machine import DamagedState

PARTS = ("scaling", "limits", "filter_ms", "deadband", "stale_after_ms", "quality_tag_id")
PORTS = ("value", "updates")  # beside the raw value, which has no port
GOOD, NO_VALUE, STALE, UNDER, OVER, RANGE = "GOOD", "NO_VALUE", "STALE", "UNDER", "OVER", "RANGE"
REASONS = (GOOD, NO_VALUE, STALE, UNDER, OVER, RANGE)
QUALITY = {"string": 8}  # the type of the quality as a signal


def line(x, x0, x1, y0, y1):
    """The straight line through two points (Bentley 2005, equation 2.1, p. 10). At the two points it gives exactly their values."""
    if x == x1:
        return float(y1)
    return y0 + (x - x0) * ((y1 - y0) / (x1 - x0))


def to_value(row, raw):
    s = row.get("scaling")
    return line(raw, s["raw_low"], s["raw_high"], s["low"], s["high"]) if s else raw


def to_raw(row, value):
    s = row["scaling"]
    return line(value, s["low"], s["high"], s["raw_low"], s["raw_high"])


class Input:
    """An analog input. `row` is a channel of the prepared run: its parts, `kind` (type of the tag) and `events` [(ms, port or None, value)]."""

    def __init__(self, row):
        self.row, self.id, self.tag, self.quality_tag = row, row["id"], row["tag"], row["quality_tag"]
        self.position = 0  # events that have happened
        self.raw, self.updating = None, True  # outside: the raw value, and whether new ones arrive
        self.forget()

    def forget(self):
        """The controller is switched on: nothing has arrived yet."""
        self.seen = self.got = None  # the last raw value that arrived, and when
        self.x = self.y = self.since = None  # filter: where it goes, where it was at `since`; y is None while the value is bad
        self.out, self.good, self.why = None, False, NO_VALUE  # the last value given to the tag, whether it was a good one, and the quality

    # outside -----------------------------------------------------------------------------------
    def until(self, now, on=True):
        """All events up to the time `now`. While the controller is off (`on` is False) the world goes on and nothing arrives."""
        events = self.row["events"]
        while self.position < len(events) and events[self.position][0] <= now:
            at, port, value = events[self.position]
            self.position += 1
            if port == "updates":
                if value and not self.updating and on and self.raw is not None:
                    self.receive(at, self.raw)
                elif not value and self.updating and on and self.raw is not None:
                    self.got = at
                self.updating = value
            else:
                self.raw = value
                if self.updating and on:
                    self.receive(at, value)

    def switch_on(self, now):
        self.forget()
        if self.updating and self.raw is not None:
            self.receive(now, self.raw)

    def receive(self, at, raw):
        """A raw value arrives after another one, or after a break."""
        broken = self.y is None or self.stale(at)
        before = None if broken else self.filtered(at)
        self.seen, self.got = raw, at
        if self.reason(raw) is not None:
            self.x = self.y = self.since = None
            return
        self.x = float(to_value(self.row, raw)) if "scaling" in self.row or "filter_ms" in self.row else raw
        self.y, self.since = self.x if broken else before, at

    # inside ------------------------------------------------------------------------------------
    def stale(self, now):
        limit = self.row.get("stale_after_ms")
        return limit is not None and not self.updating and self.got is not None and now - self.got >= limit

    def reason(self, raw):
        """Why a raw value is bad, or None."""
        limits = self.row.get("limits", {})
        if "under" in limits and raw < limits["under"]:
            return UNDER
        if "over" in limits and raw > limits["over"]:
            return OVER
        return None if self.fitting(to_value(self.row, raw)) is not None else RANGE

    def fitting(self, value):
        """The value as the tag holds it, or None when it cannot."""
        if self.row["kind"] in ("REAL", "LREAL"):
            value = float(value)
            value = T.round32(value) if self.row["kind"] == "REAL" and math.isfinite(value) else value
            return value if math.isfinite(value) else None
        return T.given(value, self.row["kind"], {})

    def filtered(self, now):
        """First order element with a time constant (Bentley 2005, equation 4.5, p. 52): for a constant input it closes the gap by exp(-t / tau)."""
        tau = self.row.get("filter_ms")
        if tau is None or self.y == self.x:
            return self.x
        return self.x + (self.y - self.x) * math.exp(-(now - self.since) / tau)

    def look(self, now):
        """The value for the tag, or None to leave it. The quality is then in `why`. `until(now)` came before."""
        if self.seen is None:
            self.why = NO_VALUE
            return None
        if self.updating:
            self.got = now
        why = STALE if self.stale(now) else self.reason(self.seen)
        if why is None:
            value = self.fitting(self.filtered(now))
            step = self.row.get("deadband")
            if not self.good or self.out is None or step is None or abs(value - self.out) >= step:
                self.out = value
            self.good, self.why = True, GOOD
            return self.out
        self.good, self.why = False, why
        answer = self.row.get("limits", {}).get("answer", "last")
        if answer != "last":
            limits = self.row["limits"]
            self.out = self.fitting(limits["value"] if answer == "value" else self.row["scaling"][answer])
        return self.out

    # checkpoint --------------------------------------------------------------------------------
    FIELDS = ("position", "raw", "updating", "seen", "got", "x", "y", "since", "out", "good", "why")

    def state(self):
        return {name: getattr(self, name) for name in self.FIELDS}

    def load(self, state):
        def number(value):
            return type(value) in (int, float) and abs(value) <= sys.float_info.max  # also of a whole number that no float holds
        if not isinstance(state, dict) or set(state) != set(self.FIELDS) or type(state["position"]) is not int or not 0 <= state["position"] <= len(self.row["events"]) \
                or type(state["updating"]) is not bool or type(state["good"]) is not bool or state["why"] not in REASONS:
            raise DamagedState(f"Channel {self.id} has a wrong state")
        for name in ("raw", "seen", "got", "x", "y", "since", "out"):
            value = state[name]
            if value is not None and not number(value):
                raise DamagedState(f"Channel {self.id} has a wrong state")
        if (state["y"] is None) != (state["x"] is None) or (state["y"] is None) != (state["since"] is None) or (state["seen"] is None) != (state["got"] is None) \
                or state["out"] is not None and self.fitting(state["out"]) != state["out"]:
            raise DamagedState(f"Channel {self.id} has a wrong state")
        for name, value in state.items():
            setattr(self, name, value)


def active(controller):
    """The channels of a controller that do something of their own: [(module, channel)]."""
    return [(m, c) for m in controller["io_modules"] for c in m["channels"] if c["tag_id"] is not None and any(p in c for p in PARTS)]


def labels(rows):
    """A name for each channel that no other one has."""
    names = [c["name"] for _, c in rows]
    full = [f"{m['name']} {c['name']}" for m, c in rows]
    return {c["id"]: c["name"] if names.count(c["name"]) == 1 else f if full.count(f) == 1 else c["id"] for (_, c), f in zip(rows, full)}


def base(model, kind):
    """The elementary type behind aliases."""
    known = {t["name"].upper(): t["type"] for t in model["data_types"] if t["kind"] == "alias"}
    while isinstance(kind, str) and kind.upper() in known:
        kind = known[kind.upper()]
    return kind.upper()


def link(model, controller, tags, writers, driven):
    """(channels of a run, what the result says about them, diagnostics). `tags` are the tags of the run, `writers` those that programs write, `driven` those that a motor starter gives."""
    rows, found, about, errors = active(controller), [], [], []
    known = {t["id"]: t for r in controller["resources"] for t in r["tags"]}
    names = labels(rows)
    for _, channel in rows:
        quality = channel.get("quality_tag_id")
        for tag, field in ((channel["tag_id"], "tag_id"), (quality, "quality_tag_id")):
            if channel["direction"] == "input" and (tag in writers or tag in driven):
                errors.append(diagnostic("CHANNEL_CONFLICT", f"Channel {names[channel['id']]} gives tag {known[tag]['name']} its value, and a {'program' if tag in writers else 'motor starter'} does so too. One of them has to go",
                                         "channels", channel["id"], field))
        used = [t for t in (channel["tag_id"], quality) if t in tags]
        if not used:  # nothing in this run reads or writes it
            continue
        row = {"id": channel["id"], "direction": channel["direction"], "tag": channel["tag_id"] if channel["tag_id"] in tags else None, "quality_tag": quality if quality in tags else None,
               "kind": base(model, known[channel["tag_id"]]["type"]), **{p: channel[p] for p in PARTS if p in channel and p != "quality_tag_id"}}
        found.append(row | ({"events": []} if channel["direction"] == "input" else {}))
        about.append({"id": channel["id"], "label": names[channel["id"]], "direction": channel["direction"], "tag": known[channel["tag_id"]]["name"], "unit": known[channel["tag_id"]].get("unit"),
                      "quality_tag": known[quality]["name"] if quality else None, "parts": {p: channel[p] for p in PARTS if p in channel and p != "quality_tag_id"}})
    return [f for f in found if f["direction"] == "input" or f["tag"] is not None], about, errors


def take(row, i, event, name, issue):
    """Adds event `i` of a study to a channel, or returns the diagnostic that refuses it."""
    found, wrong = _event(row, event.get("port"), event["value"])
    if wrong:
        code, field, text = wrong
        return issue(code, f"events.{i}.{field}", text, name)
    row["events"].append([event["time_ms"], *found])
    return None


def late(rows, last, name, warning):
    """A remark when values arrive after the last look of the run."""
    times = sorted(e[0] for row in rows for e in row.get("events", ()) if e[0] > last)
    return [warning("EVENT_TOO_LATE", "events", f"The channels are read at {last} ms for the last time. The {len(times)} event{'s' if len(times) > 1 else ''} of channels from {times[0]} ms on change{'' if len(times) > 1 else 's'} nothing", name)] if times else []


def sort(rows):
    for row in rows:
        row.get("events", []).sort(key=lambda e: e[0])  # events of one time keep the order of the study


def _event(row, port, value):
    """(event of a channel, None) or (None, (code, field, text))."""
    if port is not None and port not in PORTS:
        return None, ("EVENT_TARGET", "port", "An event of a channel has no port for a raw value, `value` for engineering units, or `updates` for whether new values arrive")
    if port == "updates":
        return (("updates", value), None) if isinstance(value, bool) else (None, ("EVENT_VALUE", "value", "Whether new values arrive is true or false"))
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None, ("EVENT_VALUE", "value", "A channel takes a number")
    try:
        whole = float(value)
    except OverflowError:
        whole = math.inf
    if port == "value":
        if "scaling" not in row:
            return None, ("EVENT_TARGET", "port", "This channel has no scaling, so give its raw value")
        whole = to_raw(row, whole)
    elif "scaling" not in row and "filter_ms" not in row:
        fitting = T.given(value, row["kind"], {})
        return ((None, fitting), None) if fitting is not None else (None, ("EVENT_VALUE", "value", f"Without scaling the raw value goes into the tag, and it does not fit {row['kind']}"))
    if not math.isfinite(whole):
        return None, ("EVENT_VALUE", "value", "The raw value must be a finite number")
    return (None, whole), None


class Book:
    """What a result says about its channels: raw value and quality as signals, and a summary. Without channels it says nothing."""

    def __init__(self, prepared, inputs, signals, tags):
        self.about, self.signals, self.inputs, self.outputs = prepared["about"].get("channels", []), signals, [], []
        label = {c["id"]: c["label"] for c in self.about}
        for channel in inputs:
            row = {"channel": channel, "label": label[channel.id], "told": 0, "quality": NO_VALUE, "at": 0, "bad": 0, "first": None, "reasons": {}}
            signals.add(f"{row['label']} raw", "input", "LREAL", None)
            signals.add(f"{row['label']} quality", "input", QUALITY, NO_VALUE)
            self.inputs.append(row)
        for row in prepared["run"].get("channels", []):
            if row["direction"] == "output":
                found = {"row": row, "label": label[row["id"]], "raw": None, "outside": None}
                self.outputs.append(found)
                found["raw"] = self.leaves(found, 0, tags)
                signals.add(f"{found['label']} raw", "output", "LREAL", found["raw"])

    def see(self, now):
        """After the channels were looked at, or the controller went off."""
        for row in self.inputs:
            channel = row["channel"]
            for at, port, value in channel.row["events"][row["told"]:channel.position]:
                if port is None:
                    self.signals.see(f"{row['label']} raw", "input", at, value)
            row["told"] = channel.position
            self.count(row, now)
            row["quality"] = channel.why
            self.signals.see(f"{row['label']} quality", "input", now, channel.why)

    def count(self, row, now):
        if row["quality"] != GOOD and now > row["at"]:
            row["bad"] += now - row["at"]
            row["first"] = row["at"] if row["first"] is None else row["first"]
            row["reasons"][row["quality"]] = row["reasons"].get(row["quality"], 0) + now - row["at"]
        row["at"] = now

    def leaves(self, found, now, tags):
        row = found["row"]
        raw, s = float(to_raw(row, tags[row["tag"]])), row["scaling"]
        if not min(s["raw_low"], s["raw_high"]) <= raw <= max(s["raw_low"], s["raw_high"]) and found["outside"] is None:
            found["outside"] = now, raw
        return raw

    def give(self, now, tags):
        """After programs gave new values to the tags."""
        for found in self.outputs:
            found["raw"] = self.leaves(found, now, tags)
            self.signals.see(f"{found['label']} raw", "output", now, found["raw"])

    def done(self, now, tags):
        """({channels of the result}, [(time, code, field, text) of remarks])."""
        if not self.about:
            return {}, []
        state = {}
        for row in self.inputs:
            self.count(row, now)
            c = row["channel"]
            state[c.id] = {"raw": c.raw, "value": tags.get(c.tag), "quality": row["quality"], "bad_ms": row["bad"], "first_bad_ms": row["first"], "reasons": row["reasons"], "updated_ms": c.got}
        for found in self.outputs:
            state[found["row"]["id"]] = {"raw": found["raw"], "value": tags[found["row"]["tag"]]}
        remarks = [(at, "CHANNEL_OUTSIDE", "channels", f"Channel {f['label']} leaves its card with the raw value {raw:g} from {at} ms on, outside the two points of its scaling ({f['row']['scaling']['raw_low']:g} and {f['row']['scaling']['raw_high']:g}). "
                    "Real cards stop at an end of their own") for f in self.outputs if f["outside"] for at, raw in [f["outside"]]]
        return {"channels": [c | state[c["id"]] for c in self.about if c["id"] in state]}, remarks

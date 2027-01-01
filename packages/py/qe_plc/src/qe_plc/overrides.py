"""Overrides that a study holds from one time to another (docs/specs/controller-overrides.md).

A tag, or an input or output without a tag, keeps a value whatever the programs, the plant or the channels give. It is a part of the study, so it
belongs to the hash, and the result says when each one acted and how often something else was wanted.
"""
from __future__ import annotations

from bisect import bisect_right

from . import values as T

FEEDBACK = ("contactor_feedback", "overload_ok")


def same(a, b):
    return type(a) is type(b) and a == b


def take(study, parts, labels, refuse):
    """(rows of the run, rows for the result, diagnostics). `parts` are the linked programs with their places. The form of the rows is checked."""
    rows, about, errors, spans = [], [], [], {}
    for i, row in enumerate(study.get("overrides", ())):
        target, port = row["target_id"], row.get("port")
        tag = f"{target}.{port}" if port is not None else target if target in parts.rows else None
        if tag not in parts.ports:
            errors.append(refuse("OVERRIDE_TARGET", f"overrides.{i}.target_id", "Must name a tag of this run, or the running program with an input or output that has no tag as port"))
            continue
        place = parts.ports[tag]
        value = T.given(row["value"], place["type"], parts.documents[place["document"]]["types"])
        if value is None:
            errors.append(refuse("OVERRIDE_VALUE", f"overrides.{i}.value", f"The value does not fit {T.text(place['type'])}"))
            continue
        start, end = row["from_ms"], row.get("until_ms")
        if start >= study["duration_ms"]:
            errors.append(refuse("OVERRIDE_TIME", f"overrides.{i}.from_ms", f"The study ends at {study['duration_ms']} ms, before this override begins"))
            continue
        if any(start < (b if b is not None else start + 1) and a < (end if end is not None else a + 1) for a, b in spans.setdefault(tag, [])):
            errors.append(refuse("OVERRIDE_TWICE", f"overrides.{i}.from_ms", f"Another override holds {labels[tag]} at the same time"))
            continue
        spans[tag].append((start, end))
        rows.append({"tag": tag, "value": value, "from_ms": start, "until_ms": end})
        about.append({"label": labels[tag], "value": value, "from_ms": start, "until_ms": end})
    order = sorted(range(len(rows)), key=lambda k: rows[k]["from_ms"])
    return [rows[k] for k in order], [about[k] for k in order], errors


class Schedule:
    """Which overrides act at a time, and what the outside gives a tag without them."""

    def __init__(self, run):
        self.rows, self.start = run.get("overrides", ()), {t["id"]: t["value"] for t in run["tags"]}
        self.programs = {tag for p in run["programs"] for _, tag in p["writes"]}
        # What something inside the run writes keeps its value after the release until the next time it is written.
        self.written = self.programs | {p[port] for p in run["processes"] for port in FEEDBACK} \
            | {c[part] for c in run.get("channels", ()) if c["direction"] == "input" for part in ("tag", "quality_tag")}
        self.times, self.values = {}, {}
        for at, target, value in run["events"] if self.rows else ():
            self.times.setdefault(target, []).append(at)
            self.values.setdefault(target, []).append(value)

    def at(self, now):
        """{tag: value} of the overrides that act at this time. An override ends at its last time and does not act then any more."""
        return {r["tag"]: r["value"] for r in self.rows if r["from_ms"] <= now and (r["until_ms"] is None or now < r["until_ms"])}

    def outside(self, tag, now):
        k = bisect_right(self.times.get(tag, ()), now)
        return self.values[tag][k - 1] if k else self.start[tag]

    def released(self, before, held, now):
        """The values that come back from outside for what was held until now."""
        return [(tag, self.outside(tag, now)) for tag in before if tag not in held and tag not in self.written]


class Book:
    """When each override acted, and how often something else gave its tag another value."""

    def __init__(self, prepared):
        self.about = prepared["about"].get("overrides", [])
        self.rows = [{"tag": r["tag"], "value": r["value"], "acted": None, "ended": None, "differed": 0, "first": None} for r in prepared["run"].get("overrides", ())]
        self.active = {}

    def see(self, now, held):
        """From `now` on exactly these tags are held."""
        for tag in [t for t in self.active if t not in held or not same(self.active[t]["value"], held[t])]:
            self.active.pop(tag)["ended"] = now
        for tag, value in held.items():
            if tag not in self.active:
                row = next(r for r in self.rows if r["tag"] == tag and r["acted"] is None and same(r["value"], value))
                row["acted"], self.active[tag] = now, row

    def wanted(self, tag, value, now):
        """Something gave a held tag this value."""
        row = self.active[tag]
        if not same(value, row["value"]):
            row["differed"] += 1
            row["first"] = now if row["first"] is None else row["first"]

    def done(self):
        """({overrides of the result}, [(time, code, field, text)]). Without overrides the result says nothing about them."""
        if not self.about:
            return {}, []
        rows = [{**a, "value": T.portable(a["value"]), "acted_from_ms": r["acted"], "acted_until_ms": r["ended"], "differed": r["differed"], "first_differed_ms": r["first"]} for a, r in zip(self.about, self.rows)]
        names = list(dict.fromkeys(r["label"] for r in rows))
        said = ", ".join(names[:10]) + (f" and {len(names) - 10} more" if len(names) > 10 else "")
        remarks = [(0, "OVERRIDDEN", "overrides", f"This study holds {said} by hand. The result shows the controller with {'these overrides' if len(rows) > 1 else 'this override'}, and is no evidence for the program without {'them' if len(rows) > 1 else 'it'}")]
        idle = [r for r in rows if r["acted_from_ms"] is None]
        remarks += [(r["from_ms"], "OVERRIDE_NEVER", "overrides", f"The override of {r['label']} from {r['from_ms']} ms{'' if r['until_ms'] is None else f' to {r['until_ms']} ms'} never acted, because nothing was read between") for r in idle[:20]]
        return {"overrides": rows}, remarks

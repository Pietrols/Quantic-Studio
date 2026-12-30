"""Local planar screening geometry. Coordinates are metres east and south."""

import argparse
import json
import math
from itertools import pairwise
from pathlib import Path
from typing import Annotated

from pydantic import Field, model_validator

from .resources import Record

Point = tuple[float, float]


def edges(points):
    return pairwise([*points, points[0]])


def cross(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def intersects(a, b, c, d):
    def sign(x):
        return 0 if abs(x) < 1e-9 else (1 if x > 0 else -1)

    if any(
        max(a[i], b[i]) < min(c[i], d[i]) or max(c[i], d[i]) < min(a[i], b[i])
        for i in (0, 1)
    ):
        return False
    return (
        sign(cross(a, b, c)) * sign(cross(a, b, d)) <= 0
        and sign(cross(c, d, a)) * sign(cross(c, d, b)) <= 0
    )


def point_segment_distance(point, a, b):
    """Shortest Euclidean distance to a closed line segment, in metres."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    if not length2:
        return math.dist(point, a)
    t = max(0.0, min(1.0, ((point[0] - a[0]) * dx + (point[1] - a[1]) * dy) / length2))
    return math.dist(point, (a[0] + t * dx, a[1] + t * dy))


def segment_distance(a, b, c, d):
    if intersects(a, b, c, d):
        return 0.0
    return min(
        point_segment_distance(a, c, d),
        point_segment_distance(b, c, d),
        point_segment_distance(c, a, b),
        point_segment_distance(d, a, b),
    )


def inside(pt, polygon):
    x, y = pt
    return (
        sum(
            (a[1] > y) != (b[1] > y)
            and x < a[0] + (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1])
            for a, b in edges(polygon)
        )
        % 2
        == 1
    )


def corners(rect):
    return [
        (rect.x, rect.y),
        (rect.x + rect.width, rect.y),
        (rect.x + rect.width, rect.y + rect.depth),
        (rect.x, rect.y + rect.depth),
    ]


class Polygon(Record):
    points: list[Point] = Field(min_length=3, max_length=100)

    @model_validator(mode="after")
    def simple(self):
        if len(set(self.points)) != len(self.points):
            raise ValueError("Polygon has repeated vertices")
        if not all(math.isfinite(v) for point in self.points for v in point):
            raise ValueError("Polygon coordinates must be finite")
        pairs = list(edges(self.points))
        if abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in pairs)) < 1e-9:
            raise ValueError("Polygon area is zero")
        for i, (a, b) in enumerate(pairs):
            for j, (c, d) in enumerate(pairs):
                if (
                    i < j
                    and j - i not in (1, len(pairs) - 1)
                    and intersects(a, b, c, d)
                ):
                    raise ValueError("Polygon crosses itself")
        return self

    def contains(self, rect):
        bound = corners(rect)
        return all(inside(p, self.points) for p in bound) and not any(
            intersects(a, b, c, d)
            for a, b in edges(bound)
            for c, d in edges(self.points)
        )

    def clearance(self, rect):
        """Minimum unsigned edge distance; use only after containment is verified."""
        return min(
            segment_distance(a, b, c, d)
            for a, b in edges(corners(rect))
            for c, d in edges(self.points)
        )

    def conflicts(self, rect):
        bound = corners(rect)
        return (
            any(inside(p, self.points) for p in bound)
            or any(inside(p, bound) for p in self.points)
            or any(
                intersects(a, b, c, d)
                for a, b in edges(bound)
                for c, d in edges(self.points)
            )
        )


class Fill(Record):
    gap_east_m: Annotated[float, Field(ge=0)]
    gap_south_m: Annotated[float, Field(ge=0)]
    count: int = Field(gt=0, le=100)


def fill(study, spec):
    """Try row-major sites using the first string's physical and electrical template."""
    from .design import Study

    d = study.design
    template = d.strings[0].model_dump()
    m = d.setback_m
    x0 = y0 = m
    x1, y1 = d.width_m - m, d.depth_m - m
    if d.boundary:
        x, y = zip(*d.boundary.points)
        x0, y0 = max(x0, min(x) + m), max(y0, min(y) + m)
        x1, y1 = min(x1, max(x) - m), min(y1, max(y) - m)
    dx, dy = template["width"] + spec.gap_east_m, template["depth"] + spec.gap_south_m
    nx = max(0, math.floor((x1 - x0 - template["width"]) / dx) + 1)
    ny = max(0, math.floor((y1 - y0 - template["depth"]) / dy) + 1)
    if nx * ny > 10000:
        raise ValueError("Too many candidate sites; reduce the layout extent")
    data = study.model_dump()
    strings = []
    for j in range(ny):
        for i in range(nx):
            candidate = template | {
                "id": f"F{len(strings) + 1}",
                "x": x0 + i * dx,
                "y": y0 + j * dy,
            }
            data["design"]["strings"] = [*strings, candidate]
            try:
                Study.model_validate(data)
            except ValueError:
                continue
            strings.append(candidate)
            if len(strings) == spec.count:
                break
        if len(strings) == spec.count:
            break
    if not strings:
        raise ValueError("No valid string sites for the selected template")
    data["design"]["strings"] = strings
    result = Study.model_validate(data)
    return result, {
        "requested": spec.count,
        "placed": len(strings),
        "modules": sum(s.modules for s in result.design.strings),
        "dc_kwp": sum(s.modules for s in result.design.strings) * d.module_w / 1000,
        "warning": "Routes and MPPT use the template; replace them with actual cable and equipment design.",
    }


if __name__ == "__main__":
    from .design import Study

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--count", type=int, required=True)
    parser.add_argument("--gap-east-m", type=float, required=True)
    parser.add_argument("--gap-south-m", type=float, required=True)
    args = parser.parse_args()
    study = Study.model_validate_json(args.study.read_bytes())
    if not study.resource.redistribute or not study.resource.cache:
        parser.error("Permissions do not allow portable project writing")
    result, summary = fill(
        study,
        Fill(
            count=args.count, gap_east_m=args.gap_east_m, gap_south_m=args.gap_south_m
        ),
    )
    with args.out.open("x") as target:
        target.write(result.model_dump_json(indent=2))
    print(json.dumps(summary))

import pytest

from apps.solar.resources import Resource, parse

CSV = """start,end,ghi_wm2,dni_wm2,dhi_wm2,air_c,demand_kw,critical_kw,grid
2024-02-29T11:00+02:00,2024-02-29T11:30+02:00,500,0,500,20,8,4,1"""


def resource(text=CSV):
    return Resource(
        supplier="Synthetic",
        revision="1",
        licence="CC0",
        grid="test",
        elevation_m=0,
        timezone="Africa/Lusaka",
        read=True,
        cache=True,
        redistribute=True,
        csv_text=text,
    )


def test_equivalent_intervals():
    a, ma = parse(resource())
    b, mb = parse(
        resource(
            CSV.replace("_kw", "_kwh")
            .replace(",8,4,", ",4,2,")
            .replace("T11:", "T09:")
            .replace("+02:00", "Z")
        )
    )
    assert a == b
    assert ma["canonical_sha256"] == mb["canonical_sha256"]
    assert ma["raw_sha256"] != mb["raw_sha256"]


@pytest.mark.parametrize(
    "text",
    [
        CSV.replace("+02:00", ""),
        CSV.replace("500", "nan"),
        CSV + "\n" + CSV.splitlines()[1],
        CSV.replace("8,4", "2,4"),
        CSV.replace("demand_kw", "energy"),
        CSV.replace("11:30", "11:00"),
    ],
)
def test_invalid(text):
    with pytest.raises(ValueError):
        parse(resource(text))


def test_repeated_local_hour_boundaries():
    from datetime import UTC, datetime
    from zoneinfo import ZoneInfo

    from apps.solar.resources import hour_boundary

    zone = ZoneInfo("America/New_York")
    first = datetime(2024, 11, 3, 5, 30, tzinfo=UTC)
    repeated = datetime(2024, 11, 3, 6, tzinfo=UTC)
    assert hour_boundary(first, zone) == repeated
    assert hour_boundary(repeated, zone) == datetime(2024, 11, 3, 7, tzinfo=UTC)


def test_quality_is_declared_and_hash_distinguishes_flags():
    header, row = CSV.splitlines()
    a, meta = parse(resource(header + ",quality\n" + row + ",estimated"))
    b, other = parse(resource(header + ",quality\n" + row + ",measured"))
    assert a[0].quality == "estimated"
    assert b[0].quality == "measured"
    assert meta["quality_hours"] == {"estimated": 0.5}
    assert meta["canonical_sha256"] != other["canonical_sha256"]
    for invalid in ["", "missing", "rejected"]:
        with pytest.raises(ValueError, match="quality"):
            parse(resource(header + ",quality\n" + row + "," + invalid))


def test_spring_forward_and_half_hour_offset():
    from datetime import UTC, datetime
    from zoneinfo import ZoneInfo

    from apps.solar.resources import hour_boundary

    ny = ZoneInfo("America/New_York")
    assert hour_boundary(datetime(2024, 3, 10, 6, 45, tzinfo=UTC), ny) == datetime(
        2024, 3, 10, 7, tzinfo=UTC
    )
    lord_howe = ZoneInfo("Australia/Lord_Howe")
    assert hour_boundary(
        datetime(2024, 4, 6, 14, 45, tzinfo=UTC), lord_howe
    ) == datetime(2024, 4, 6, 15, tzinfo=UTC)
    assert hour_boundary(
        datetime(2024, 4, 6, 15, 15, tzinfo=UTC), lord_howe
    ) == datetime(2024, 4, 6, 15, 30, tzinfo=UTC)

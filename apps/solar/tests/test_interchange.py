import json
from zipfile import ZipFile

import pytest

from apps.solar.interchange import pack, unpack
from apps.solar.tests.test_design import Study, demo


def test_portable_roundtrip_and_rights(tmp_path):
    study = Study.model_validate(demo())
    source = tmp_path / "a.zip"
    info = pack(study, source)
    assert info["dropped_fields"] == []
    assert unpack(source) == study
    study.resource.redistribute = False
    with pytest.raises(ValueError, match="rights"):
        pack(study, tmp_path / "denied.zip")
    with ZipFile(tmp_path / "broken.zip", "w") as archive:
        archive.writestr("study.json", study.model_dump_json(indent=2))
        archive.writestr("manifest.json", json.dumps(info))
    with pytest.raises(ValueError):
        unpack(tmp_path / "broken.zip")


def test_portable_does_not_silently_drop_fields(tmp_path):
    study = Study.model_validate(demo())
    data = study.model_dump()
    data["unsupported"] = 12
    with ZipFile(tmp_path / "unknown.zip", "w") as archive:
        archive.writestr("study.json", json.dumps(data))
        archive.writestr("manifest.json", "{}")
    with pytest.raises(ValueError, match="unsupported"):
        unpack(tmp_path / "unknown.zip")

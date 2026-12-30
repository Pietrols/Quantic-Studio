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


def test_replay_archive_detects_forged_result_even_with_rehashed_manifest(tmp_path):
    from apps.solar.interchange import pack_run, verify_run
    from apps.solar.resources import digest

    study = Study.model_validate(demo())
    source = tmp_path / "run.zip"
    manifest = pack_run(study, source)
    result = json.loads(verify_run(source))
    assert result["run_id"] == manifest["run_id"]
    with ZipFile(source) as archive:
        project = archive.read("study.json")
    result["totals_kwh"]["ac"] += 1
    forged = json.dumps(result, sort_keys=True, separators=(",", ":")).encode()
    manifest["result_sha256"] = digest(forged)
    fake = tmp_path / "fake.zip"
    with ZipFile(fake, "w") as archive:
        archive.writestr("study.json", project)
        archive.writestr("manifest.json", json.dumps(manifest))
        archive.writestr("result.json", forged)
    with pytest.raises(ValueError, match="does not match local model replay"):
        verify_run(fake)


def test_replay_archive_enforces_permissions(tmp_path):
    from apps.solar.interchange import pack_run

    study = Study.model_validate(demo())
    study.resource.cache = False
    path = tmp_path / "denied.zip"
    with pytest.raises(ValueError, match="rights"):
        pack_run(study, path)
    assert not path.exists()

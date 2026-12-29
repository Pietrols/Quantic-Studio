import json
import shutil
from pathlib import Path

import pytest

from apps.solar.legacy import migrate, replay


def test_baseline(tmp_path):
    folder = tmp_path / "project"
    shutil.copytree(Path("examples/pv/fixed_tilt"), folder)
    (folder / "unrelated.txt").write_bytes(b"unchanged")
    before = {p: p.read_bytes() for p in folder.iterdir() if p.is_file()}
    bundle = json.loads(json.dumps(migrate(folder)))
    assert bundle["baseline"] == replay(bundle)
    assert bundle["baseline"]["ac_energy_wh"] == pytest.approx(
        267.58726012068104, rel=1e-12
    )
    assert before == {p: p.read_bytes() for p in folder.iterdir() if p.is_file()}
    bundle["files"]["data"] = "AA=="
    with pytest.raises(ValueError, match="hash"):
        replay(bundle)

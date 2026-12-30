"""Equipment from the open library and from PAN and OND files. The files here are written by hand with made-up data (Phase 4, equipment)."""
import numpy as np
import pytest
from plant_cases import plant
from qe_core.solar import validate_solar
from qe_pv.adapters.pvlib.library import (
    FileProblem,
    library_inverter,
    library_module,
    read_ond,
    read_pan,
    search,
)
from qe_pv.adapters.pvlib.models import best_point, fit_diode
from qe_pv.plant.inverter import Converter

PAN = """PVObject_=pvModule
  Version=6.80
  Flags=$00900043

  PVObject_Commercial=pvCommercial
    Manufacturer=Nobody
    Model=Test 545 half cells
    DataSource=hand
    Width=1.134
    Height=2.278
    Depth=0.035
  End of PVObject pvCommercial

  Technol=mtSiMono
  NCelS=72
  NCelP=2
  NDiode=3
  SubModuleLayout=slTwinHalfCells
  GRef=1000
  TRef=25.0
  PNom=545.0
  BifacialityFactor=0.700
  Isc=13.850
  Voc=49.90
  Imp=13.050
  Vmp=41.80
  muISC=6.23
  muVocSpec=-130.0
  muPmpReq=-0.340
  RShunt=600
  Rp_0=2400
  Rp_Exp=5.50
  RSerie=0.180
  Gamma=1.030
  muGamma=-0.0004
  VMaxIEC=1500
End of PVObject pvModule
"""
OND = """PVObject_=pvGInverter
  Version=6.81
  PVObject_Commercial=pvCommercial
    Manufacturer=Nobody
    Model=Test 100
    DataSource=hand
  End of PVObject pvCommercial
  Converter=TConverter
    PNomConv=100.000
    PMaxOUT=110.000
    VOutConv=400
    VMppMin=500
    VMPPMax=1000
    VAbsMax=1100
    PSeuil=400.0
    IMaxDC=300.0
    NbInputs=10
    NbMPPT=5
    VNomEff="600.0,800.0,"
    EfficMax=98.60
    ProfilPIOV1=TCubicProfile
      NPtsMax=11
      NPtsEff=4
      Point_1=400.0,0.0
      Point_2=5300.0,5000.0
      Point_3=51000.0,50000.0
      Point_4=102000.0,100000.0
    End of TCubicProfile
    ProfilPIOV2=TCubicProfile
      NPtsMax=11
      NPtsEff=4
      Point_1=400.0,0.0
      Point_2=5400.0,5000.0
      Point_3=51200.0,50000.0
      Point_4=102400.0,100000.0
    End of TCubicProfile
    TPMax=30.0
    TPNom=45.0
    TPLim1=60.0
    PLim1=66.000
  End of TConverter
  Night_Loss=3.00
End of PVObject pvGInverter
"""


def complaints(module=None, inverter=None):
    d = plant()
    site = {k: v for k, v in d["site"].items()} | {"name": "T", "time_zone": "Africa/Lusaka", "underlay": None}
    return validate_solar({"schema_version": "1.0.0", "site": site, "modules": [module] if module else [], "inverters": [inverter] if inverter else [], "designs": [], "conditions": [], "operations": [], "studies": []})


def test_pan_file():
    m, notes = read_pan(PAN)
    assert complaints(module=m) == [] and notes == []
    assert m["name"] == "Nobody Test 545 half cells" and m["length_m"] == 2.278 and m["v_system_max_v"] == 1500 and m["bifaciality_percent"] == 70
    assert m["cells"] == {"in_series": 72, "across": 6, "along": 24, "diodes": 3, "half_cut": True}
    assert m["alpha_isc_percent_per_k"] == pytest.approx(6.23e-3 / 13.85 * 100, abs=1e-5) and m["beta_voc_percent_per_k"] == pytest.approx(-0.13 / 49.9 * 100, abs=1e-5)
    d = m["diode"]
    a = d["ideality"] * 72 * 8.617333262e-5 * 298.15
    # Open and short circuit of the file must come out of the equation.
    assert d["i_light_a"] - d["i_dark_a"] * np.expm1(49.9 / a) - 49.9 / 600 == pytest.approx(0, abs=1e-9)
    inner = 13.85 * 0.18
    assert d["i_light_a"] - d["i_dark_a"] * np.expm1(inner / a) - inner / 600 == pytest.approx(13.85, abs=1e-9)
    with pytest.raises(FileProblem, match="Voc"):
        read_pan(PAN.replace("Voc=49.90", "Other=1"))


def test_ond_file():
    i, notes = read_ond(OND)
    assert complaints(inverter=i) == [] and len(notes) == 1 and "divided evenly" in notes[0]
    assert (i["p_ac_kw"], i["p_ac_max_kw"], i["v_mpp_min_v"], i["v_mpp_max_v"], i["v_dc_max_v"], i["mppt_count"], i["i_dc_max_a"], i["night_w"], i["p_dc_start_kw"]) == (100, 110, 500, 1000, 1100, 5, 60, 3, 0.4)
    assert [c["v_dc_v"] for c in i["efficiency"]] == [600, 800]
    assert i["derating"] == [[30, 100], [45, pytest.approx(90.909)], [60, 60]]
    out = Converter(i).output(np.array([51.0, 51.2, 51.1]), np.array([600.0, 800.0, 700.0]))
    assert out == pytest.approx([50, 50, (50 + 50 * 0.1 / 51 + 50 - 45 * 0.1 / 45.8) / 2], abs=0.01)


def test_library():
    found = search("modules", "canadian CS6U 320")
    assert found["total"] >= 1 and all("canadian" in r["name"].lower() for r in found["rows"])
    m, notes = library_module(found["rows"][0]["name"])
    assert complaints(module=m) == [] and len(notes) >= 2
    diode, miss = fit_diode(m)
    assert miss < 0.5 and best_point(diode, 1000.0, 25.0)[0] == pytest.approx(m["p_mpp_w"], rel=5e-3)
    with pytest.raises(KeyError):
        library_module("nothing")


@pytest.mark.parametrize("words", ["SMA STP 60", "Fronius Symo 24", "ABB TRIO"])
def test_library_inverters(words):
    rows = search("inverters", words)["rows"]
    assert rows
    i, _ = library_inverter(rows[0]["name"])
    assert complaints(inverter=i) == []
    assert 0.93 < max(p[1] for c in i["efficiency"] for p in c["points"]) / 100 < 1


def test_every_library_module_of_a_sample_fits():
    from qe_pv.adapters.pvlib.library import _table

    names = list(_table("CECMod").index)[::700]
    bad = []
    for name in names:
        m, _ = library_module(name)
        if complaints(module=m) or fit_diode(m)[1] > 2:
            bad.append(name)
    assert len(bad) <= len(names) // 15, bad


def test_every_kind_of_cell_has_its_own_numbers():
    """Energy gap and shunt exponent by technology, as the source entry lists them."""
    from qe_pv.adapters.pvlib.models import GAP, SHUNT, fit_diode
    module = {"i_sc_a": 1.9, "v_oc_v": 88.0, "i_mpp_a": 1.64, "v_mpp_v": 67.1, "p_mpp_w": 110.0, "alpha_isc_percent_per_k": 0.04, "beta_voc_percent_per_k": -0.28, "gamma_pmpp_percent_per_k": -0.29, "cells": {"in_series": 100}}
    found = {t: fit_diode(module | {"technology": t})[0] for t in GAP}
    assert {t: (m["gap_ev"], m["r_shunt_exponent"]) for t, m in found.items()} == {"mono": (1.121, 5.5), "poly": (1.121, 5.5), "cdte": (1.475, 2.0), "cis": (1.010, 5.5), "a_si": (1.75, 5.5)} and set(SHUNT) == set(GAP)

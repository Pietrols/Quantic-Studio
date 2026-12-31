"""Machines with rotor circuits, regulators and governors against separate formulations of the same physics (WP-3.31, CC-19)."""
import numpy as np
import pytest
from qe_core.studies.plant import validate_plant_command, validate_study_result
from qe_power.native.dynamics.rotor import AT, Rotors, circuits
from qe_power.native.study import run_plant_study
from scipy.integrate import solve_ivp
from scipy.signal import TransferFunction, freqresp
from test_transient_stability import command, line, one_machine

W0 = 2 * np.pi * 50
NONE = dict.fromkeys(("xd_subtransient_pu", "td0_subtransient_s", "xq_transient_pu", "tq0_transient_s", "xq_subtransient_pu", "tq0_subtransient_s", "saturation_1_0", "saturation_1_2"))
ROUND = {"machine_id": "sg", "xd_pu": 1.8, "xq_pu": 1.7, "xl_pu": 0.15, "ra_pu": 0.003, "td0_transient_s": 6.0, "xd_subtransient_pu": 0.22, "td0_subtransient_s": 0.035,
         "xq_transient_pu": 0.55, "tq0_transient_s": 0.8, "xq_subtransient_pu": 0.24, "tq0_subtransient_s": 0.06, "saturation_1_0": 0.12, "saturation_1_2": 0.45}
FIELD = {"machine_id": "sg", "xd_pu": 1.8, "xq_pu": 1.7, "xl_pu": 0.15, "ra_pu": 0.0, "td0_transient_s": 6.0, **NONE}
REGULATOR = {"machine_id": "sg", "gain": 100, "measuring_s": 0.02, "lead_s": 1.0, "lag_s": 10.0, "exciter_s": 0.05, "field_min_pu": -4, "field_max_pu": 5}
STABILISER = {"machine_id": "sg", "gain": 10, "washout_s": 2, "lead_1_s": 0.15, "lag_1_s": 0.03, "lead_2_s": 0, "lag_2_s": 0, "limit_pu": 0.1}
STEAM = {"machine_id": "sg", "kind": "steam", "droop_pu": 0.05, "servo_s": 0.2, "gate_min_pu": 0, "gate_max_pu": 1.05, "lead_s": 2.1, "reheat_s": 7, "water_s": None, "temporary_droop_pu": None, "reset_s": None}
HYDRO = {"machine_id": "sg", "kind": "hydro", "droop_pu": 0.05, "servo_s": 0.3, "gate_min_pu": 0, "gate_max_pu": 1.0, "lead_s": None, "reheat_s": None, "water_s": 1.5, "temporary_droop_pu": 0.4, "reset_s": 6}


def solve(model, **options):
    result, notes = run_plant_study(model, command(**options))
    assert result is not None, [d.message for d in notes]
    assert validate_study_result(result) == []
    return result, {f["label"]: f["value"] for f in result["summary"]}


def curve(result, title, name="sg"):
    lines = next(c for c in result["charts"] if c["title"] == title)["series"]
    found = next(s for s in lines if s["name"] == name)
    return np.array(found["x"]), np.array(found["y"])


def test_a_field_that_never_changes_is_the_classical_model():
    """With no dampers, an endless field time constant and Xq = Xd', the flux behind Xd' stands still."""
    plain, old = solve(one_machine(), opened_element_ids=["B"])
    rotor = FIELD | {"xq_pu": 0.3, "td0_transient_s": 1e9}
    full, new = solve(one_machine(), opened_element_ids=["B"], rotor_circuits=[rotor])
    assert new["Critical clearing time"] == pytest.approx(old["Critical clearing time"], abs=1.5e-4)
    (t, a), (s, b) = curve(plain, "Rotor angle"), curve(full, "Rotor angle")
    # The classical angle is that of E', the other that of the q axis; both are the same here.
    np.testing.assert_allclose(np.interp(s, t, a), b, atol=0.02)
    assert (plain["method"], full["method"]) == ("classical_model", "rotor_circuits")


def test_open_circuit_time_constants_from_the_inductance_matrix():
    """Rotor currents as unknowns: d(L i)/dt = -w0 R i. Its decay must be that of the flux form with an open stator."""
    p = circuits(ROUND | {"xd_transient_pu": 0.3}, "sg", W0)
    for a, b1, r1, b2, r2, times in ((p["xad"], p["bfd"], p["rfd"], p["b1d"], p["r1d"], (6.0, 0.035)), (p["xaq"], p["b1q"], p["r1q"], p["b2q"], p["r2q"], (0.8, 0.06))):
        inductance = np.array([[a + 1 / b1, a], [a, a + 1 / b2]])
        expected = np.sort(np.linalg.eigvals(-W0 * np.diag([r1, r2]) @ np.linalg.inv(inductance)).real)
        mutual = 1 / (1 / a + b1 + b2)
        flux = -W0 * np.diag([r1 * b1, r2 * b2]) @ (np.eye(2) - mutual * np.array([[b1, b2], [b1, b2]]))
        np.testing.assert_allclose(np.sort(np.linalg.eigvals(flux).real), expected, rtol=1e-9)
        # The classical definitions neglect one circuit at a time, which is right within a tenth or so.
        np.testing.assert_allclose(np.sort(-1 / expected), np.sort(times), rtol=0.25)


def test_reactances_return_from_the_circuits():
    p, data = circuits(ROUND | {"xd_transient_pu": 0.3}, "sg", W0), ROUND
    assert p["xl"] + 1 / (1 / p["xad"] + p["bfd"]) == pytest.approx(0.3)
    assert p["xl"] + 1 / (1 / p["xad"] + p["bfd"] + p["b1d"]) == pytest.approx(data["xd_subtransient_pu"])
    assert p["xl"] + 1 / (1 / p["xaq"] + p["b1q"]) == pytest.approx(data["xq_transient_pu"])
    assert p["xl"] + 1 / (1 / p["xaq"] + p["b1q"] + p["b2q"]) == pytest.approx(data["xq_subtransient_pu"])


def rotors(**parts):
    row = {"id": "sg", "data": FIELD | {"xd_transient_pu": 0.3}, "regulator": None, "stabiliser": None, "governor": None, "h": 4, "d": 0, "a": 1.0, "share": 1.0}
    return Rotors([row | parts], W0)


@pytest.mark.parametrize("data", [FIELD, ROUND | {"saturation_1_0": None, "saturation_1_2": None}, ROUND])
def test_steady_state_from_the_phasor_diagram(data):
    r = rotors(data=data | {"xd_transient_pu": 0.3})
    voltage, power = 1.01 * np.exp(0.2j), 0.8 + 0.3j
    state = r.start(np.array([voltage]), np.array([power]))
    k = r._k[0]
    current = np.conj(power / voltage)
    behind = abs(voltage + (data["ra_pu"] + 0.15j) * current)
    extra = data["saturation_1_0"] * np.exp(np.log(1.2 * data["saturation_1_2"] / data["saturation_1_0"]) / 0.2 * (behind - 1)) if data["saturation_1_0"] else 0
    assert k == pytest.approx(behind / (behind + extra))
    if data["saturation_1_0"]:
        assert float(r.factor(np.array([1.0]))[0]) == pytest.approx(1 / 1.12) and float(r.factor(np.array([1.2]))[0]) == pytest.approx(1 / 1.45)
    axis = voltage + (data["ra_pu"] + 1j * (0.15 + k * 1.55)) * current
    assert state[AT["angle"], 0] == pytest.approx(np.angle(axis))
    i_d = abs(current) * np.sin(np.angle(axis) - np.angle(current))
    # Excitation: |E_Q| + (Xd - Xq) Id at the present saturation, and the unsaturated reactance turns field current into Efd.
    assert r.field0[0] == pytest.approx((abs(axis) + k * (1.65 - 1.55) * i_d) / k)
    z = np.array([[0.05 + 0.4j]])
    slope, sent, (size, _, _, _) = r.slopes(state, z, np.array([voltage]) - z[0] * current)
    assert np.abs(slope).max() < 1e-8 and sent[0] == pytest.approx(current) and size[0] == pytest.approx(1.01)


def two_axis(clearing, duration, avr, governor, p=0.8):
    """The same plant written with the voltages E'q and E'd behind transient reactances (another choice of states), purely reactive network."""
    xd, xq, xd1, xq1, td, tq, xe = 1.8, 1.7, 0.3, 0.55, 6.0, 0.8, 0.2
    angle = np.arcsin(p * xe / 1.02)
    v = 1.02 * np.exp(1j * angle)
    i = (v - 1) / (1j * xe)
    delta = np.angle(v + 1j * xq * i)
    turn = np.exp(-1j * (delta - np.pi / 2))
    (vd, vq), (id_, iq) = ((v * turn).real, (v * turn).imag), ((i * turn).real, (i * turn).imag)
    eq, ed = vq + xd1 * id_, vd - xq1 * iq
    efd = eq + (xd - xd1) * id_
    size, gain = abs(v), avr["gain"]
    reference = efd / gain + size

    def stator(y, faulted):
        d, q, e = y[0], y[2], y[3]
        x, grid = (0, 0) if faulted else (xe, 1)
        gd, gq = grid * np.sin(d), grid * np.cos(d)  # vd = E sin d - xe iq = E'd + X'q iq, vq = E cos d + xe id = E'q - X'd id
        current_q, current_d = (gd - e) / (xq1 + x), (q - gq) / (xd1 + x)
        return current_d, current_q, e + xq1 * current_q, q - xd1 * current_d

    def slope(t, y, faulted):
        i_d, i_q, v_d, v_q = stator(y, faulted)
        seen, inner, field, gate, turbine, droop = y[4:]
        error = reference - seen
        led = inner + avr["lead_s"] / avr["lag_s"] * (error - inner)
        rise = (gain * led - field) / avr["exciter_s"]
        if (field >= avr["field_max_pu"] and rise > 0) or (field <= avr["field_min_pu"] and rise < 0):
            rise = 0
        call = -y[1] / governor["droop_pu"]
        if governor["kind"] == "hydro":
            lag = governor["reset_s"] * governor["temporary_droop_pu"] / governor["droop_pu"]
            passed, d_droop = droop + governor["reset_s"] / lag * (call - droop), (call - droop) / lag
        else:
            passed, d_droop = call, 0
        move = (p + passed - gate) / governor["servo_s"]
        if (gate >= governor["gate_max_pu"] and move > 0) or (gate <= governor["gate_min_pu"] and move < 0):
            move = 0
        if governor["kind"] == "hydro":
            power, d_turbine = 3 * turbine - 2 * gate, (gate - turbine) / (governor["water_s"] / 2)
        else:
            power, d_turbine = turbine + governor["lead_s"] / governor["reheat_s"] * (gate - turbine), (gate - turbine) / governor["reheat_s"]
        torque = v_d * i_d + v_q * i_q
        return [W0 * y[1], (power - torque) / 8, (field - y[2] - (xd - xd1) * i_d) / td, (-y[3] + (xq - xq1) * i_q) / tq,
                (np.hypot(v_d, v_q) - seen) / avr["measuring_s"], (error - inner) / avr["lag_s"], rise, move, d_turbine, d_droop]

    y = [delta, 0, eq, ed, size, efd / gain, efd, p, p, 0]
    first = solve_ivp(slope, (0, clearing), y, args=(True,), method="Radau", rtol=1e-9, atol=1e-11, dense_output=True)
    second = solve_ivp(slope, (clearing, duration), first.y[:, -1], args=(False,), method="Radau", rtol=1e-9, atol=1e-11, dense_output=True, max_step=0.01)
    return lambda t: np.where(t <= clearing, first.sol(np.minimum(t, clearing)), second.sol(np.maximum(t, clearing)))


@pytest.mark.parametrize("governor", [STEAM, HYDRO], ids=["steam", "hydro"])
def test_a_fault_ride_through_equals_the_two_axis_form(governor):
    rotor = FIELD | {"xq_transient_pu": 0.55, "tq0_transient_s": 0.8}
    result, facts = solve(one_machine(), rotor_circuits=[rotor], regulators=[REGULATOR], governors=[governor], clearing_s=0.12, duration_s=4, find_critical_time=False)
    assert facts["Outcome"] == "stable"
    other = two_axis(0.12, 4, REGULATOR, governor)
    for title, index, scale, tolerance in (("Rotor angle", 0, 180 / np.pi, 0.02), ("Field voltage", 6, 1, 2e-3), ("Speed deviation", 1, 100, 1e-3)):
        t, seen = curve(result, title)
        np.testing.assert_allclose(seen, other(t)[index] * scale, atol=tolerance, err_msg=title)
    assert curve(result, "Field voltage")[1].max() == pytest.approx(5)  # the ceiling was reached, and held


@pytest.mark.parametrize("w", [0.05, 0.5, 3.0, 20.0])
def test_controls_have_their_transfer_functions(w):
    """Small swings of speed or voltage through the control equations alone, against num / den written from the block diagrams."""
    r = rotors(regulator=REGULATOR | {"field_min_pu": -99, "field_max_pu": 99}, stabiliser=STABILISER | {"lead_2_s": 0.1, "lag_2_s": 0.04, "limit_pu": 99}, governor=HYDRO | {"gate_max_pu": 9})
    rest = r.start(np.array([1.0 + 0j]), np.array([0.5 + 0.1j]))
    mask = r.used()
    controls = np.array([AT[k] for k in ("measured", "lead", "exciter", "washout", "stage1", "stage2", "gate", "turbine", "droop")])
    assert mask[controls].all()

    def f(x, speed, size):
        state = rest.copy()
        state[controls, 0], state[AT["speed"], 0] = x, speed
        field, power, slope = r.controls(state, np.array([size + 0j]))
        return slope[controls, 0], np.array([field[0], power[0]])

    x0, h = rest[controls, 0], 1e-5
    a = np.array([(f(x0 + h * e, 0, 1)[0] - f(x0 - h * e, 0, 1)[0]) / (2 * h) for e in np.eye(9)]).T
    c = np.array([(f(x0 + h * e, 0, 1)[1] - f(x0 - h * e, 0, 1)[1]) / (2 * h) for e in np.eye(9)]).T
    pull = [((f(x0, h, 1)[k] - f(x0, -h, 1)[k]) / (2 * h), (f(x0, 0, 1 + h)[k] - f(x0, 0, 1 - h)[k]) / (2 * h)) for k in (0, 1)]
    seen = [c @ np.linalg.solve(1j * w * np.eye(9) - a, pull[0][k]) + pull[1][k] for k in (0, 1)]

    def through(*blocks):
        num, den = [1.0], [1.0]
        for n, d in blocks:
            num, den = np.polymul(num, n), np.polymul(den, d)
        return freqresp(TransferFunction(num, den), [w])[1][0]

    exciter = [([100], [1]), ([1.0, 1], [10.0, 1]), ([1], [0.05, 1])]
    assert seen[1][0] == pytest.approx(-through(([1], [0.02, 1]), *exciter), rel=1e-6)
    assert seen[0][0] == pytest.approx(through(([10 * 2.0, 0], [2.0, 1]), ([0.15, 1], [0.03, 1]), ([0.1, 1], [0.04, 1]), *exciter), rel=1e-6)
    assert seen[0][1] == pytest.approx(-through(([1 / 0.05], [1]), ([6.0, 1], [6 * 0.4 / 0.05, 1]), ([1], [0.3, 1]), ([-1.5, 1], [0.75, 1])), rel=1e-6)


def test_a_fast_regulator_takes_damping_away_and_a_stabiliser_gives_it_back():
    weak = one_machine(90) | {"lines": [line("A", "G", "N", 0.9), line("B", "G", "N", 0.9)]}
    fast = REGULATOR | {"gain": 200, "lead_s": 0, "lag_s": 0, "exciter_s": 0}

    def damping(**parts):
        result, facts = solve(weak, rotor_circuits=[ROUND], find_critical_time=False, duration_s=1, clearing_s=0.01, **parts)
        return facts["Least damped oscillation"], result
    alone, _ = damping()
    bad, result = damping(regulators=[fast])
    good, _ = damping(regulators=[fast], stabilisers=[STABILISER])
    assert bad < 0 < alone and good > alone
    assert any("grows without any fault" in v["kind"] for v in result["violations"])


def test_two_machines_without_a_grid_and_one_of_them_classical():
    model = one_machine(60)
    model["external_grids"] = []
    model["synchronous_machines"][0] |= {"control": "slack", "va_setpoint_degree": 0}
    model["synchronous_machines"].append({"id": "b", "name": "b", "bus": {"terminal": "N"}, "control": "voltage", "p_mw": 50, "v_setpoint_pu": 1.0, "sn_mva": 80, "vn_kv": 110})
    model["loads"] = [{"id": "D", "name": "D", "bus": {"terminal": "N"}, "model": "constant_power", "p_mw": 110, "q_mvar": 20}]
    machines = [{"machine_id": "sg", "inertia_h_s": 4, "xd_transient_pu": 0.3, "damping_pu": 0}, {"machine_id": "b", "inertia_h_s": 3, "xd_transient_pu": 0.25, "damping_pu": 0}]
    result, facts = solve(model, machines=machines, rotor_circuits=[ROUND], regulators=[REGULATOR], governors=[STEAM], clearing_s=0.05, find_critical_time=False)
    assert facts["Outcome"] == "stable" and not any("without any fault" in v["kind"] for v in result["violations"])
    rows = {r["cells"][0]: r["cells"] for r in next(t for t in result["tables"] if t["title"] == "Rotor angles")["rows"]}
    assert rows["sg"][5] is None and rows["b"][5] > 1
    # Angles are given against the centre of inertia: the weights are H times the rating.
    (_, a), (_, b) = curve(result, "Rotor angle"), curve(result, "Rotor angle", "b")
    np.testing.assert_allclose(4 * 100 * a + 3 * 80 * b, 0, atol=1e-6)


def test_every_machine_may_have_rotor_circuits_and_other_ratings():
    """The same machine on half the rating with halved reactances and doubled inertia is the same machine."""
    first, one = solve(one_machine(), rotor_circuits=[ROUND], regulators=[REGULATOR], find_critical_time=False)
    model = one_machine()
    model["synchronous_machines"][0] |= {"sn_mva": 50}
    half = ROUND | {k: ROUND[k] / 2 for k in ("xd_pu", "xq_pu", "xl_pu", "ra_pu", "xd_subtransient_pu", "xq_transient_pu", "xq_subtransient_pu")}
    second, two = solve(model, machines=[{"machine_id": "sg", "inertia_h_s": 8, "xd_transient_pu": 0.15, "damping_pu": 0}], rotor_circuits=[half], regulators=[REGULATOR], find_critical_time=False)
    np.testing.assert_allclose(curve(first, "Rotor angle")[1], curve(second, "Rotor angle")[1], atol=0.01)


@pytest.mark.parametrize("change,word", [
    ({"rotor_circuits": [ROUND | {"xd_subtransient_pu": 0.35}]}, "must fall in the order"),
    ({"rotor_circuits": [ROUND | {"tq0_transient_s": None}]}, "needs both"),
    ({"rotor_circuits": [ROUND | {"saturation_1_2": 0.05}]}, "saturation"),
    ({"rotor_circuits": [ROUND], "regulators": [REGULATOR | {"field_max_pu": 1.2}]}, "outside its limits"),
    ({"rotor_circuits": [ROUND], "governors": [STEAM | {"gate_max_pu": 0.5}]}, "turbine power"),
])
def test_impossible_machines_are_named(change, word):
    result, notes = run_plant_study(one_machine(), command(**change))
    assert result is None and any(word in d.message and "sg" in d.message for d in notes), [d.message for d in notes]


@pytest.mark.parametrize("change,word", [
    ({"rotor_circuits": [ROUND | {"machine_id": "other"}]}, "machine data"),
    ({"regulators": [REGULATOR]}, "rotor circuits"),
    ({"rotor_circuits": [ROUND], "stabilisers": [STABILISER]}, "voltage regulator"),
    ({"rotor_circuits": [ROUND, ROUND]}, "twice"),
    ({"rotor_circuits": [ROUND], "regulators": [REGULATOR | {"field_min_pu": 6}]}, "ceiling"),
])
def test_contract_rules_between_the_lists(change, word):
    assert any(word in d.message for d in validate_plant_command(command(**change), one_machine()))


def test_a_command_without_the_new_lists_is_still_complete():
    assert validate_plant_command(command(), one_machine()) == []


def test_a_fast_transducer_at_the_limit_of_the_exciter_is_simulated_to_the_end(monkeypatch):
    """LSODA alone never gets past 20 ms here, because it keeps steps of 1e-9 s. The answer is checked with an explicit method of high order."""
    from qe_power.native import dynamics

    fast = {"rotor_circuits": [ROUND], "regulators": [REGULATOR | {"measuring_s": 0.001}], "governors": [STEAM], "opened_element_ids": ["B"], "clearing_s": 0.05, "find_critical_time": False}
    ours, facts = solve(one_machine(60), **fast)
    monkeypatch.setattr(dynamics._Motion, "METHOD", {"method": "DOP853", "rtol": 1e-9, "atol": 1e-10})
    exact, _ = solve(one_machine(60), **fast)
    assert facts["Outcome"] == "stable"
    for title in ("Rotor angle", "Field voltage"):
        (t, a), (s, b) = curve(ours, title), curve(exact, title)
        np.testing.assert_allclose(np.interp(s, t, a), b, atol=2e-3 * np.max(np.abs(b)))


def test_a_study_that_would_take_for_ever_says_how_far_it_came(monkeypatch):
    from qe_power.native import dynamics

    monkeypatch.setattr(dynamics, "EFFORT", 300)
    result, notes = run_plant_study(one_machine(), command(rotor_circuits=[ROUND], regulators=[REGULATOR]))
    assert result is None and "stopped" in notes[0].message and "nothing is known about stability" in notes[0].message

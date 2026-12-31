"""IEC 60909 on the native fault engine (WP-3.21).

The method is a change of data, then the same engine: impedances get their correction
factors, the voltage at the fault becomes c Un, and the peak, breaking, steady-state and
thermal currents follow from the initial current.

IEC 60909-0 itself is not owned (decision D18). Every value below comes from:
  Kasikci, Short Circuits in Power Systems, 1st ed (Wiley-VCH, 2002), by printed page;
  Das, Power System Analysis, 1st ed (Marcel Dekker, 2002), by equation of chapter 8.
Where only a curve is printed, the result is null with a reason, never an estimate.
"""
import math
from copy import deepcopy

from qe_core.validation import diagnostic

from qe_power.native.core.equipment import flat, nameplate_impedance, need
from qe_power.native.guard import above

EQUIVALENT_FREQUENCY = 0.4  # 20 Hz at 50 Hz and 24 Hz at 60 Hz, Kasikci p. 99
# (constant, slope, exponent) of mu = a + b exp(-c I/Ir), Kasikci p. 100 and Das eq. 8.22.
MU = {0.02: (0.84, 0.26, 0.26), 0.05: (0.71, 0.51, 0.30), 0.10: (0.62, 0.72, 0.32), 0.25: (0.56, 0.94, 0.38)}
# (constant, slope) of q = a + b ln(m), Das eq. 8.36. For 0.25 s Kasikci p. 102 prints the slope 0.12
# where Das prints 0.10; the smaller slope gives the larger q below 1 MW per pole pair.
Q = {0.02: (1.03, 0.12), 0.05: (0.79, 0.12), 0.10: (0.57, 0.12), 0.25: (0.26, 0.10)}


def voltage_factor(nominal_kv, case, lv_tolerance_percent):
    """c from Kasikci Table 1.1 p. 8; the low-voltage minimum 0.95 is decision D10."""
    if case == "max":
        return 1.05 if nominal_kv <= 1 and lv_tolerance_percent == 6 else 1.1
    return 0.95 if nominal_kv <= 1 else 1.0


def transformer_factor(c_max, x_pu):
    """KT = 0.95 cmax / (1 + 0.6 xT), Kasikci eq. 9.14 p. 79."""
    return 0.95 * c_max / (1 + 0.6 * x_pu)


def unit_factor(nominal_kv, rated_kv, ratio, c_max, x_generator, x_transformer, cos_phi, on_load_taps, generator_range):
    """Factor of a generator with its own transformer for faults on the network side.

    With on-load taps: KS = (UnQ / UrG / tr)^2 cmax / (1 + |xd'' - xT| sin(phi)), Kasikci eq. 9.9 p. 78, Das eq. 8.18.
    Without:           KSO = UnQ / (UrG (1 + pG) tr) cmax / (1 + xd'' sin(phi)), Kasikci eq. 9.11 p. 78 with pT = 0.
    ratio is tr, rated HV over rated LV voltage of the transformer. Both reactances are on their own ratings.
    """
    sine = math.sqrt(1 - cos_phi ** 2)
    if on_load_taps:
        return (nominal_kv / rated_kv / ratio) ** 2 * c_max / (1 + abs(x_generator - x_transformer) * sine)
    return nominal_kv / (rated_kv * (1 + generator_range)) / ratio * c_max / (1 + x_generator * sine)


def generator_factor(nominal_kv, rated_kv, c_max, x_pu, cos_phi):
    """KG = (Un / UrG) cmax / (1 + xd'' sin(phi)), Kasikci eq. 9.3 p. 76 and Das eq. 8.11."""
    return nominal_kv / rated_kv * c_max / (1 + x_pu * math.sqrt(1 - cos_phi ** 2))


def fictitious_resistance(rated_kv, sn_mva):
    """RGf / Xd'' for the peak current, Das eq. 8.12. It includes the decay of the first half cycle."""
    if rated_kv <= 1:
        return 0.15
    return 0.05 if sn_mva >= 100 else 0.07


def kappa_of(rx):
    """kappa = 1.02 + 0.98 exp(-3 R/X), Kasikci eq. 11.23 p. 98."""
    return 1.02 + 0.98 * math.exp(-3 * rx)


def mu_of(ratio, t_min):
    """Decay of a synchronous machine. Ratio is Ik'' over rated current; up to 2 there is none (Das eq. 8.23)."""
    a, b, c = MU[t_min]
    return 1.0 if ratio <= 2 else min(1.0, a + b * math.exp(-c * ratio))


def q_of(mw_per_pole_pair, t_min):
    a, b = Q[t_min]
    return min(1.0, max(0.0, a + b * math.log(mw_per_pole_pair)))


def thermal_m(kappa, frequency_hz, duration_s):
    """m of the thermal equivalent current, Kasikci eq. 13.2 p. 117; the limit for kappa = 2 is 2."""
    a = 2 * frequency_hz * duration_s * math.log(kappa - 1) if kappa < 2 else 0.0
    return 2.0 if a == 0 else math.expm1(2 * a) / a


SCALED = {
    "transformers_2w": ("uk_percent", "pcu_kw", "r_pu", "x_pu", "uk0_percent", "ur0_percent", "x0_magnetising_pu"),
    "synchronous_machines": ("xdss_pu", "rdss_ohm", "x2_pu", "x0_pu"),
}


def power_station_units(model):
    """({transformer id: (generator id, terminals on the generator side)}, errors).

    The generator side is all that hangs together when the unit transformer is taken out: the generator terminal and the
    auxiliary supply. Faults there need other factors than faults in the network.
    """
    units, errors, live = {}, [], lambda kind: [r for r in model[kind] if not r.get("out_of_service")]
    transformers = {r["id"]: r for r in live("transformers_2w")}

    def refuse(kind, row, text):
        errors.append(diagnostic("POWER_STATION_UNIT", f"{row['id']}: {text}", kind, row["id"], "power_station_unit"))

    links = [(row["id"], [row[s]["terminal"] for s in ("from", "to", "hv", "lv", "tv") if s in row])
             for kind in ("switches", "lines", "series_reactors", "transformers_2w", "transformers_3w") for row in live(kind) if row.get("closed", True)]
    for machine in live("synchronous_machines"):
        name = machine.get("power_station_transformer_id")
        if not name:
            continue
        if name not in transformers:
            refuse("synchronous_machines", machine, f"{name} is not a two-winding transformer in service")
        elif name in units:
            refuse("synchronous_machines", machine, f"{name} already belongs to {units[name][0]}; the sources give a factor for one generator only")
        else:
            side, grown = {machine["bus"]["terminal"]}, True
            while grown:
                reached = {t for element, ends in links if element != name and side & set(ends) for t in ends}
                grown, side = not reached <= side, side | reached
            ends = {s: transformers[name][s]["terminal"] for s in ("hv", "lv")}
            if ends["lv"] not in side:
                refuse("synchronous_machines", machine, f"the generator does not reach the LV side of {name}")
            elif ends["hv"] in side:
                refuse("synchronous_machines", machine, f"another path connects the generator to the HV side of {name}, so generator and transformer are no unit")
            else:
                units[name] = machine["id"], side
    for name, row in transformers.items():
        if flat(model, "transformers_2w", row).get("power_station_unit") and name not in units and not errors:
            refuse("transformers_2w", row, "no generator in service names this unit transformer in power_station_transformer_id")
    return units, errors


def lift(model, units, inside):
    """Voltage of a fault on the generator side over c Un: such a fault is driven by c UrG."""
    if inside is None:
        return 1.0
    row = next(m for m in model["synchronous_machines"] if m["id"] == units[inside][0])
    return need(flat(model, "synchronous_machines", row), "vn_kv")[0] / next(t["nominal_kv"] for t in model["terminals"] if t["id"] == row["bus"]["terminal"])


def corrected(model, command, units=None, inside=None):
    """(model with IEC impedances, factors applied, errors). The input model is not touched.

    units: result of power_station_units. inside: the unit transformer whose generator side holds the fault, or None.
    """
    result, factors, errors = deepcopy(model), [], []
    units, partner = units or {}, {}
    level = {t["id"]: t["nominal_kv"] for t in model["terminals"]}
    maximum = command["case"] == "max"

    def c_max(terminal):
        chosen = command.get("lv_correction_c_max")
        return chosen if chosen and level[terminal] <= 1 else voltage_factor(level[terminal], "max", command["lv_tolerance_percent"])

    def apply(kind, row, data, fields, name, factor):
        for field in fields:
            if data.get(field) is not None:
                data[field] *= factor
        factors.append({"element_id": row["id"], "factor": name, "value": factor})

    def rated_machine(row, data):
        x, vn, sn, cos_phi = need(data, "xdss_pu", "vn_kv", "sn_mva", "cos_phi")
        if data.get("rdss_ohm") is None:
            data["rdss_ohm"] = fictitious_resistance(vn, sn) * x * vn ** 2 / sn
        return x, vn, cos_phi

    def unit(row, data):
        """Factors of (generator, transformer) for this fault place."""
        name = units[row["id"]][0]
        machine = next(m for m in model["synchronous_machines"] if m["id"] == name)
        plate = dict(flat(model, "synchronous_machines", machine))
        x, vn, cos_phi = rated_machine(machine, plate)
        network, terminal = level[row["hv"]["terminal"]], c_max(row["hv"]["terminal"])
        on_load, reach = bool(data.get("oltc")), (plate.get("voltage_control_range_percent") or 0) / 100
        if inside == row["id"]:
            # Fault at the generator or its auxiliaries: KG as in Das eq. 8.14, and the network feeds through the plain
            # transformer impedance. Das eq. 8.16 multiplies it by cmax, which gives a smaller current.
            return generator_factor(vn, vn * (1 if on_load else 1 + reach), terminal, x, cos_phi), 1.0
        hv, lv = need(data, "vn_hv_kv", "vn_lv_kv")
        factor = unit_factor(network, vn, hv / lv, terminal, x, nameplate_impedance(data).imag, cos_phi, on_load, reach)
        return factor, factor

    def two_winding(kind, row, data):
        if row["id"] in units:
            partner[units[row["id"]][0]], factor = unit(row, data)
            if inside != row["id"]:
                apply(kind, row, data, SCALED[kind], "KS", factor)
        elif maximum:
            x = nameplate_impedance(data).imag
            apply(kind, row, data, SCALED[kind], "KT", transformer_factor(c_max(row["lv"]["terminal"]), x))

    def three_winding(kind, row, data):
        if not maximum:
            return
        # One factor per winding pair, Kasikci eqs. 9.16 to 9.18 p. 79.
        for pair, side in (("hl", "lv"), ("ht", "tv"), ("lt", "tv")):
            x, = need(data, f"x_{pair}_pu")
            apply(kind, row, data, (f"r_{pair}_pu", f"x_{pair}_pu", f"r0_{pair}_pu", f"x0_{pair}_pu"), f"KT {pair}",
                  transformer_factor(c_max(row[side]["terminal"]), x))

    def machine(kind, row, data):
        if row["id"] in partner:
            rated_machine(row, data)
            apply(kind, row, data, SCALED[kind], "KG of the unit" if inside == row["power_station_transformer_id"] else "KS", partner[row["id"]])
            return
        x, vn, cos_phi = rated_machine(row, data)
        vn *= 1 + (data.get("voltage_control_range_percent") or 0) / 100  # the highest lasting voltage takes the place of UrG, as in Kasikci eq. 9.11
        # KG applies to the zero-sequence impedance as well, Kasikci eq. 9.7 p. 77.
        apply(kind, row, data, SCALED[kind], "KG", generator_factor(level[row["bus"]["terminal"]], vn, c_max(row["bus"]["terminal"]), x, cos_phi))

    def line(kind, row, data):
        if maximum:
            return
        # Hot conductor: R = R20 (1 + 0.004 (theta - 20)), Kasikci p. 12.
        theta, = need(data, "end_temperature_celsius")
        apply(kind, row, data, ("r_ohm_per_km", "r_pu", "r0_ohm_per_km", "r0_pu"), "temperature", 1 + 0.004 * (theta - 20))

    # Transformers come before machines, because a unit transformer decides the factor of its generator.
    for kind, correct in (("lines", line), ("transformers_2w", two_winding), ("transformers_3w", three_winding), ("synchronous_machines", machine)):
        for k, row in enumerate(result[kind]):
            if row.get("out_of_service"):
                continue
            data = dict(flat(model, kind, row))
            if data.get("tap_neutral") is not None:
                data["tap_position"] = data["tap_neutral"]  # tap positions are not considered, Kasikci p. 8
            try:
                correct(kind, row, data)
            except ValueError as exc:
                errors.append(diagnostic("MISSING_FAULT_DATA", f"{row['id']}: {exc}", kind, row["id"], "short_circuit"))
            result[kind][k] = data
    return result, factors, errors


def rating_checks(model, command, faults):
    """Switch ratings against the current at their terminals. The whole busbar current is used, which is the safe side."""
    if command["case"] != "max" or command["fault_type"] != "three_phase":
        return []
    found, rows = {f["terminal_id"]: f for f in faults if f["iec"]}, []
    for switch in model["switches"]:
        places = [found[switch[s]["terminal"]] for s in ("from", "to") if switch[s]["terminal"] in found]
        if switch.get("out_of_service") or not places:
            continue

        def compare(check, duty, rating, note=""):
            place, value = max(((f["terminal_id"], duty(f)) for f in places), key=lambda v: v[1])
            rows.append({"element_id": switch["id"], "terminal_id": place, "check": check, "duty_ka": value, "rating_ka": rating,
                         "used_percent": 100 * value / rating, "sufficient": not above(value, rating), "note": note})

        if switch.get("rated_making_ka"):
            compare("making", lambda f: f["iec"]["ip_ka"], switch["rated_making_ka"], "peak current ip")
        if switch.get("rated_breaking_ka"):
            decayed = all(f["iec"]["ib_ka"] is not None for f in places)
            compare("breaking", lambda f: f["ik_ka"] if f["iec"]["ib_ka"] is None else f["iec"]["ib_ka"], switch["rated_breaking_ka"],
                    "symmetrical breaking current Ib" if decayed else "Ik'' instead of Ib, because the decay is not known")
        if switch.get("rated_short_time_ka"):
            # Same heat: Icw^2 Tcw = Ith^2 Tk. A shorter fault does not allow more than the rated current.
            hold, duration = switch.get("rated_short_time_s", 1.0), command["duration_s"]
            compare("short_time", lambda f: f["iec"]["ith_ka"], switch["rated_short_time_ka"] * math.sqrt(min(1.0, hold / duration)), f"Ith for {duration:g} s; rated for {hold:g} s")
    return rows


def duties(command, fault, frequency_hz):
    """Peak, breaking, steady-state and thermal currents of one solved fault place.

    fault: c, ik (kA), z_c (impedance at the equivalent frequency), ik_without_motors (kA) and
    machines, each with kind, id, ratio, share (complex Ik'' over the total) and drop (jX'' Ik'' over c).
    """
    unavailable = []
    ik, z_c = fault["ik"], fault["z_c"]
    rx = z_c.real / z_c.imag * EQUIVALENT_FREQUENCY  # Kasikci p. 99
    kappa = kappa_of(rx)
    motors = [m for m in fault["machines"] if m["kind"] == "asynchronous_machines"]
    # Near a generator: a machine above twice its rated current, or motors above 5 % (Das section 8.4).
    near_machine = any(m["ratio"] > 2 for m in fault["machines"] if m["kind"] == "synchronous_machines")
    near = near_machine or ik > 1.05 * fault["ik_without_motors"]
    balanced = command["fault_type"] == "three_phase"
    if not near:
        breaking = ik  # Kasikci p. 99: identical far from generators
    elif not balanced:
        breaking = None
        unavailable.append({"field": "ib_ka", "reason": "The owned sources give no breaking current for an unbalanced fault near a generator"})
    else:
        breaking, reasons, t_min = 1 + 0j, [], command["t_min_s"]
        for m in fault["machines"]:
            decay = mu_of(m["ratio"], t_min)
            if m["kind"] == "asynchronous_machines":
                if m["mw_per_pole_pair"] is None:
                    reasons.append(f"{m['id']} needs rated_p_mw and pole_pairs")
                    continue
                decay *= q_of(m["mw_per_pole_pair"], t_min)
            breaking -= m["drop"] * (1 - decay) * m["share"]  # Kasikci eq. 11.30 p. 101, Das eq. 8.30
        breaking = None if reasons else abs(breaking) * ik
        unavailable += [{"field": "ib_ka", "reason": text} for text in reasons]
    if near and not balanced:
        steady = None
        unavailable.append({"field": "ik_steady_ka", "reason": "The owned sources give no steady-state current for an unbalanced fault near a generator or large motors"})
    elif near_machine:
        steady = None
        unavailable.append({"field": "ik_steady_ka", "reason": "Near a generator the steady-state current needs the lambda curves, which the owned sources only print as graphs"})
    else:
        steady = fault["ik_without_motors"] if balanced and motors else ik  # motors do not feed it, Das eqs. 8.28 and 8.32
    m = thermal_m(kappa, frequency_hz, command["duration_s"])
    return {"c": fault["c"], "rx_ratio": float(rx), "kappa": kappa, "ip_ka": kappa * math.sqrt(2) * ik, "near_generator": bool(near),
            "ib_ka": None if breaking is None else float(breaking), "ik_steady_ka": None if steady is None else float(steady), "m": m, "n": 1.0, "ith_ka": ik * math.sqrt(m + 1), "unavailable": unavailable}


def assumptions(command, units=()):
    texts = [f"Voltage at the fault is c Un, with c for {command['case']}imum current and a low-voltage tolerance of {command['lv_tolerance_percent']} %",
             "Loads, shunts, positive-sequence charging and tap positions are not considered",
             "Factors follow Kasikci (2002) and Das (2002); IEC 60909-0 itself is not owned, so this is no certified standard calculation",
             "Peak current by the equivalent frequency method at 0.4 times the grid frequency",
             "Thermal current uses n = 1, which is exact far from generators and an upper bound near them"]
    chosen = command.get("lv_correction_c_max")
    if chosen:
        texts.append(f"Impedance corrections of low-voltage networks use cmax = {chosen:.2f}. The smaller value 1.05 gives the higher current")
    texts.append("KT is applied for the maximum current only, also to the zero-sequence impedance, not to neutral impedances" if command["case"] == "max"
                 else "Minimum case: KT = 1, lines at their end temperature, motors and converters left out")
    if units:
        texts.append("Power station units: factor KS for faults in the network, faults on the generator side are driven by c times the rated generator voltage and have their own factor, also in negative and zero sequence; the off-load tap range pT counts as zero")
    return texts

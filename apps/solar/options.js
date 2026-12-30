// Original, fictional teaching inputs. Opt-in only.
const presets = {
  iv: [
    "Module I-V curves",
    { source: "", below_lowest: "refuse", voltages_v: [], curves: [] },
    "Supply a common increasing voltage grid beginning at zero. Enter irradiance W/m², cell temperature °C, then a current A for each voltage. Each curve must end at zero current. Out-of-grid conditions are rejected. For light below the lowest curve, as at dawn, choose: refuse, zero (a little too low) or scale current (a little too high). Use one string per MPPT.",
  ],
  optics: [
    "Shading & trackers",
    {
      corrected_weather: false,
      horizon: [],
      obstacles: [],
      height_m: 2,
      pitch_m: 5,
      chord_m: 2,
      regular_level_rows: true,
      tracking: false,
      axis_azimuth: 0,
      stop_deg: 55,
      backtrack: true,
      bifaciality: 0,
      shade_model: "area",
      substrings: 3,
      optimiser_efficiency: 0.96,
    },
    "Azimuth clockwise from north. Regular level rows shade each other: pitch is the distance from row to row, chord the depth of a row along its slope, height that of its middle. Trackers and rear light need regular level rows. Obstacles use metres east and south.",
  ],
  battery: [
    "Battery dispatch",
    {
      coupling: "AC",
      strategy: "self_use",
      capacity_kwh: 10,
      initial_kwh: 1,
      reserve_kwh: 0,
      charge_kw: 2,
      discharge_kw: 3,
      charge_efficiency: 0.9,
      discharge_efficiency: 0.8,
      backup: false,
      peak_kw: 1,
      island_min_kwh: 0,
      island_kw: null,
      discharge_hours: [10, 17, 18],
    },
    "PV charging only. Discharge serves local loads. Check backup only if the battery inverter can form the voltage of an island. An empty battery cannot, and then the solar inverter stops too.",
  ],
  tariff: [
    "Tariff & costs",
    {
      currency: "ZMW",
      import_rate: 1,
      peak_rate: 2,
      peak_hours: [17, 18, 19],
      export_credit: 0.5,
      monthly_per_kw: 3,
      capital: 10000,
      annual_maintenance: 200,
      replacement_year: 0,
      replacement_cost: 0,
      discount_rate: 0.08,
    },
    "Fictional prices. Rates per kWh, demand per kW. A partial month uses its observed peak without prorating.",
  ],
  life: [
    "Lifetime projection",
    {
      years: 10,
      degradation: 0.01,
      dispersion: 0.002,
      seed: 1,
      module_replacement_year: 0,
      maintenance_hours: [],
    },
    "Requires one complete local year. Repeats its weather and demand. Use 0 for no replacement. Maintenance hours repeat daily.",
  ],
  uncertainty: [
    "Exceedance scenarios",
    {
      source: "",
      horizon: "annual",
      joint_samples: [],
    },
    "Complete local year required. Supply equally weighted, joint relative changes for variability, bias, measurement and model error. Results depend entirely on these scenarios.",
  ],
  island: [
    "Standalone & pumping",
    {
      bus: "regulated_dc",
      supply_efficiency: 0.96,
      bus_voltage_v: 400,
      bus_current_limit_a: 12,
      pump: null,
    },
    "Independent comparison without storage. Electrical demand has priority. Pump curve at fixed head only.",
  ],
};
const pumpExample = {
  source: "Fictional pump at specified head",
  head_m: 20,
  capacity_m3: 8,
  opening_m3: 1,
  withdrawal_m3h: 1,
  curve_kw_m3h: [
    [0, 0],
    [1, 2],
    [2, 3],
  ],
};
const choices = {
  coupling: ["AC", "DC"],
  strategy: ["self_use", "peak", "schedule", "reserve"],
  bus: ["standalone_ac", "regulated_dc"],
  shade_model: ["area", "series", "optimiser"],
  limit_unit: ["kW", "kVA"],
  iam: ["constant", "physical"],
  below_lowest: ["refuse", "zero", "scale_current"],
};
const vectors = {
  curves: "Irradiance, cell temperature, currents (A)",
  horizon: "Azimuth, elevation (°)",
  obstacles: "East, south, width, depth, height (m)",
  joint_samples: "Variability, bias, measurement, model",
  curve_kw_m3h: "kW, m³/h",
};
const obstacleFields = ["east_m", "south_m", "width_m", "depth_m", "height_m"];
function vectorInput(parent, obj, k) {
  const title = vectors[k] || label(k);
  const row = text("label", title);
  const input = document.createElement("textarea");
  input.setAttribute("aria-label", title);
  input.style.height = vectors[k] ? "74px" : "42px";
  input.placeholder = vectors[k]
    ? "One row per line"
    : k === "voltages_v"
      ? "Volts, comma separated"
      : "Hours, comma separated";
  input.value = vectors[k]
    ? obj[k]
        .map((v) =>
          (k === "obstacles" ? obstacleFields.map((f) => v[f]) : v).join(", "),
        )
        .join("\n")
    : obj[k].join(", ");
  input.onchange = () => {
    const values = input.value.trim()
      ? input.value
          .trim()
          .split(/\n/)
          .map((line) =>
            line.split(",").map((n) => (n.trim() ? Number(n) : NaN)),
          )
      : [];
    const length = {
      horizon: 2,
      obstacles: 5,
      joint_samples: 4,
      curve_kw_m3h: 2,
    }[k];
    if (
      values.some(
        (v) =>
          v.some((n) => !Number.isFinite(n)) || (length && v.length !== length),
      )
    ) {
      message("Invalid " + title + ". Previous values restored.", true);
      render();
      return;
    }
    edit(
      () =>
        (obj[k] =
          k === "obstacles"
            ? values.map((v) =>
                Object.fromEntries(obstacleFields.map((f, i) => [f, v[i]])),
              )
            : length || k === "curves"
              ? values
              : values.flat()),
    );
  };
  row.append(input);
  parent.append(row);
}
function optionsPanel(study) {
  const root = $("advanced");
  const open = new Set(
    [...root.querySelectorAll("details[open]")].map((el) => el.id),
  );
  root.replaceChildren(
    text(
      "p",
      "Optional studies use fictional starting values. Replace them with your own inputs.",
    ),
  );
  function toggle(parent, obj, key, example, title) {
    const row = text("label", title);
    row.className = "field";
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.checked = !!obj[key];
    cb.onchange = () =>
      edit(
        () => (obj[key] = cb.checked ? structuredClone(example) : null),
        true,
      );
    row.append(cb);
    parent.append(row);
  }
  for (const [key, [title, example, info]] of Object.entries(presets)) {
    const panel = document.createElement("details");
    panel.id = "setup-" + key;
    panel.open = open.has(panel.id);
    const box = text("div", "");
    box.className = "pad";
    panel.append(text("summary", (study[key] ? "✓ " : "") + title), box);
    root.append(panel);
    toggle(box, study, key, example, "Enable " + title);
    if (!study[key]) continue;
    box.append(text("p", info));
    fields(
      box,
      study[key],
      Object.keys(study[key]).filter((k) => k !== "pump"),
    );
    if (key === "island") {
      toggle(box, study.island, "pump", pumpExample, "Pump and tank");
      if (study.island.pump)
        fields(box, study.island.pump, Object.keys(study.island.pump));
    }
  }
}
function showAdvanced(box, s, page) {
  const a = s.analyses;
  const section = (title, headers, rows) => {
    const d = document.createElement("details"),
      wrap = text("div", "");
    wrap.className = "scroll";
    wrap.append(table(headers, rows));
    d.append(text("summary", title), wrap);
    box.append(d);
    return d;
  };
  if (s.inputs.battery)
    section(
      "Storage · kWh",
      ["Start", "Opening", "PV left", "Initial left", "Closing"],
      page.map((r) => [
        r.start,
        r.storage.opening_kwh,
        r.storage.solar_remaining_kwh,
        r.storage.initial_remaining_kwh,
        r.storage.closing_kwh,
      ]),
    );
  if (s.inputs.optics) {
    const sunSection = section(
      "Sun path and shading · current page",
      [
        "UTC",
        "String",
        "Sun °",
        "Azimuth °",
        "Tracker °",
        "Near shade",
        "Row shade",
        "Rear W/m²",
        "Mismatch W/m²",
      ],
      page.flatMap((r) =>
        Object.entries(r.strings).map(([id, v]) => [
          r.start,
          id,
          v.sun_elevation_deg,
          v.sun_azimuth_deg,
          v.tracker_deg,
          v.near_shade,
          v.row_shade,
          v.rear_effective_wm2,
          v.mismatch_wm2,
        ]),
      ),
    );
    const plot = document.createElement("canvas");
    plot.width = 720;
    plot.height = 270;
    plot.style.width = "100%";
    plot.setAttribute("role", "img");
    plot.setAttribute(
      "aria-label",
      "Solar elevation against azimuth for the displayed intervals. Exact values follow in the table.",
    );
    sunSection.insertBefore(plot, sunSection.lastChild);
    const ctx = plot.getContext("2d");
    const x = (angle) => 42 + (angle * 650) / 360,
      y = (angle) => 116 - angle * 1.1;
    ctx.fillStyle = "#f4faff";
    ctx.fillRect(0, 0, 720, 270);
    ctx.strokeStyle = "#8aa4b5";
    ctx.fillStyle = "#16405c";
    ctx.font = "12px sans-serif";
    for (const a of [-90, -45, 0, 45, 90]) {
      ctx.beginPath();
      ctx.moveTo(x(0), y(a));
      ctx.lineTo(x(360), y(a));
      ctx.stroke();
      ctx.fillText(a + "°", 4, y(a) + 4);
    }
    for (const [a, name] of [
      [0, "N"],
      [90, "E"],
      [180, "S"],
      [270, "W"],
      [360, "N"],
    ])
      ctx.fillText(name, x(a) - 4, 239);
    ctx.fillText("Azimuth clockwise from north", 250, 259);
    const horizon = [...s.inputs.optics.horizon].sort((a, b) => a[0] - b[0]);
    if (horizon.length) {
      const first = horizon[0],
        last = horizon.at(-1);
      const zero =
        last[1] +
        ((first[1] - last[1]) * (360 - last[0])) / (360 - last[0] + first[0]);
      ctx.strokeStyle = "#815023";
      ctx.beginPath();
      ctx.moveTo(x(0), y(zero));
      for (const [az, el] of horizon) ctx.lineTo(x(az), y(el));
      ctx.lineTo(x(360), y(zero));
      ctx.stroke();
    }
    for (const row of page) {
      const v = Object.values(row.strings)[0];
      if (!v) continue;
      ctx.fillStyle = v.horizon_blocked ? "#a34824" : "#146aa2";
      ctx.beginPath();
      ctx.arc(x(v.sun_azimuth_deg), y(v.sun_elevation_deg), 4, 0, 2 * Math.PI);
      ctx.fill();
    }
  }
  for (const [key, title] of [
    ["bill", "Bill"],
    ["uncertainty", "Scenario exceedance"],
    ["standalone", "Standalone comparison"],
  ]) {
    if (a[key])
      section(
        title,
        ["Quantity", "Value"],
        Object.entries(a[key])
          .filter(([, v]) => typeof v !== "object")
          .map(([k, v]) => [label(k), v]),
      );
  }
  if (a.projection)
    section(
      "Lifetime cash flow",
      ["Year", "Potential AC (kWh)", "Cash", "NPV"],
      a.projection.years.map((r) => [
        r.year,
        r.ac_kwh,
        r.cash ?? "–",
        r.npv ?? "–",
      ]),
    );
}

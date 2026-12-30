"use strict";
const $ = (id) => document.getElementById(id);
const text = (tag, value) => {
  const el = document.createElement(tag);
  el.textContent = value;
  return el;
};
const fmt = (n) =>
  Number(n.toFixed(4)).toLocaleString("en", { maximumFractionDigits: 4 });
const label = (k) =>
  k.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase());
let designs = [],
  active = 0,
  selected = 0,
  previous = [],
  results = new Map(),
  running = false,
  token;
const current = () => designs[active];
const plant = () => current().design;
const footprints = () => [...plant().strings, ...plant().exclusions];
const message = (s, bad = false) => {
  $("status").textContent = s;
  $("status").className = bad ? "error" : "";
};
const report = (err) => message(err.message, true);
async function request(url, body, method = body ? "POST" : "GET") {
  const res = await fetch(
    url,
    body
      ? {
          method,
          body: JSON.stringify(body),
          headers: { "Content-Type": "application/json" },
        }
      : { method },
  );
  if (!res.ok) {
    const { detail } = await res.json().catch(() => ({}));
    throw Error(
      Array.isArray(detail)
        ? detail.map((e) => e.loc.slice(1).join(".") + " " + e.msg).join(" | ")
        : detail || "Request failed " + res.status,
    );
  }
  return res.json();
}
function edit(action, full = false) {
  if (running) return;
  previous.push(structuredClone(current()));
  if (previous.length > 10) previous.shift();
  action();
  if (full) render();
  else {
    draw();
    show();
  }
  message("Edited · run again to update this design");
}
const unit = {
  latitude: "Latitude °",
  longitude: "Longitude °",
  tilt: "Tilt °",
  azimuth: "Azimuth °",
  width: "Width m",
  depth: "Depth m",
  x: "East m",
  y: "South m",
  soiling: "Soiling fraction",
  efficiency: "Inverter efficiency",
  pf: "Power factor",
  mppt: "MPPT",
  read: "Read permitted",
  cache: "Cache permitted",
  redistribute: "Redistribution",
  module_w: "Module W",
  ac_kw: "AC rating kW",
  cold_design_c: "Cold design cell °C",
  hot_design_c: "Hot design cell °C",
  iam: "Incidence-angle loss",
  island_min_kwh: "Island needs at least kWh",
  island_kw: "Largest island load kW",
  below_lowest: "Light below lowest curve",
};
// May stay empty: the study then says what it could not check.
const optional = [
  "ac_line_voltage_v",
  "cold_design_c",
  "hot_design_c",
  "island_kw",
];
function fields(parent, obj, keys) {
  for (const k of keys) {
    if (Array.isArray(obj[k])) {
      vectorInput(parent, obj, k);
      continue;
    }
    const row = text("label", unit[k] || label(k));
    row.className = "field";
    const v = obj[k],
      input = document.createElement(choices[k] ? "select" : "input");
    if (choices[k]) input.append(...choices[k].map((v) => new Option(v, v)));
    else
      input.type =
        typeof v === "number" || optional.includes(k)
          ? "number"
          : typeof v === "boolean"
            ? "checkbox"
            : "text";
    if (input.type === "checkbox") input.checked = v;
    else {
      input.value = v;
      input.step = "any";
    }
    input.onchange = () => {
      if (input.type === "number" && !Number.isFinite(input.valueAsNumber)) {
        if (optional.includes(k) && !input.value) {
          edit(() => {
            obj[k] = null;
          });
          return;
        }
        input.value = v;
        return;
      }
      edit(() => {
        obj[k] =
          input.type === "checkbox"
            ? input.checked
            : input.type === "number"
              ? input.valueAsNumber
              : input.value;
      });
    };
    row.append(input);
    parent.append(row);
  }
}
function group(title, obj, keys, open = false) {
  const panel = document.createElement("details"),
    box = document.createElement("div");
  panel.open = open;
  box.className = "pad";
  panel.append(text("summary", title), box);
  fields(box, obj, keys);
  $("props").append(panel);
}
function render() {
  const c = current(),
    d = plant();
  $("props").replaceChildren();
  group(
    "Site & delivery",
    d,
    [
      "name",
      "meter",
      "width_m",
      "depth_m",
      "setback_m",
      "export_limit",
      "limit_unit",
      "pf",
    ],
    true,
  );
  group(
    "Solar position",
    c,
    Object.keys(c).filter(
      (k) =>
        !["version", "design", "resource", ...Object.keys(presets)].includes(k),
    ),
  );
  group(
    "Equipment & losses",
    d,
    Object.keys(d).filter(
      (k) =>
        ![
          "variant",
          "strings",
          "exclusions",
          "boundary",
          "polygon_exclusions",
          "name",
          "meter",
          "width_m",
          "depth_m",
          "setback_m",
          "export_limit",
          "limit_unit",
          "pf",
        ].includes(k),
    ),
  );
  group(
    "Resource & permissions",
    c.resource,
    Object.keys(c.resource).filter(
      (k) => !["csv_text", "alignment"].includes(k),
    ),
  );
  optionsPanel(c);
  $("series").value = c.resource.csv_text;
  $("csv").value = "";
  $("variants").replaceChildren(
    ...designs.map((v, i) => new Option(v.design.variant, i)),
  );
  $("variants").value = active;
  $("sample").replaceChildren();
  selected = Math.min(Math.max(0, selected), footprints().length - 1);
  const item = footprints()[selected];
  $("string").replaceChildren();
  if (item) fields($("string"), item, Object.keys(item));
  $("boundary").value =
    d.boundary?.points.map((p) => p.join(",")).join("\n") || "";
  $("polygon-exclusions").value = (d.polygon_exclusions || [])
    .map((p) => p.points.map((x) => x.join(",")).join("\n"))
    .join("\n\n");
  draw();
  show();
}
function draw() {
  const d = plant(),
    svg = $("site");
  $("size").textContent = " · " + d.width_m + " × " + d.depth_m;
  $("selection").replaceChildren(
    ...footprints().map(
      (s, i) => new Option(s.id || "Exclusion " + (i + 1), i),
    ),
  );
  $("selection").value = selected;
  svg.replaceChildren();
  const w = Math.max(0.1, d.width_m),
    h = Math.max(0.1, d.depth_m);
  svg.setAttribute("viewBox", [-1, -1, w + 2, h + 2].join(" "));
  function shape(tag, attrs) {
    const el = document.createElementNS(svg.namespaceURI, tag);
    for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
    svg.append(el);
    return el;
  }
  shape("rect", {
    width: w,
    height: h,
    fill: "#eff8f0",
    stroke: "#678c83",
    "stroke-width": 0.07,
  });
  const m = d.setback_m;
  shape("rect", {
    x: m,
    y: m,
    width: Math.max(0, w - 2 * m),
    height: Math.max(0, h - 2 * m),
    fill: "none",
    stroke: "#85a396",
    "stroke-dasharray": ".25 .16",
    "stroke-width": 0.07,
  });
  for (const poly of [d.boundary, ...(d.polygon_exclusions || [])].filter(
    Boolean,
  )) {
    shape("polygon", {
      points: poly.points.map(([x, y]) => x + "," + y).join(" "),
      fill: poly === d.boundary ? "none" : "#98613f",
      stroke: "#98613f",
      "stroke-width": 0.12,
    });
  }
  footprints().forEach((s, i) => {
    shape("rect", {
      x: s.x,
      y: s.y,
      width: Math.max(0, s.width),
      height: Math.max(0, s.depth),
      fill: s.id ? "#225f90" : "#98613f",
      stroke: i === selected ? "#eda521" : "#16405c",
      "stroke-width": 0.14,
    });
    if (s.id)
      for (let j = 1; j < Math.min(s.modules, 100); j++) {
        const x = s.x + (j * s.width) / s.modules;
        shape("line", {
          x1: x,
          x2: x,
          y1: s.y,
          y2: s.y + s.depth,
          stroke: "#a1d8ff",
          "stroke-width": 0.04,
        });
      }
    shape("text", {
      x: s.x + s.width / 2,
      y: s.y + s.depth / 2,
      "font-size": Math.min(w / 38, s.depth * 0.45),
      "text-anchor": "middle",
      "dominant-baseline": "central",
      fill: "white",
    }).textContent = s.id || "Excluded";
  });
  for (const obstacle of current().optics?.obstacles || []) {
    shape("rect", {
      x: obstacle.east_m,
      y: obstacle.south_m,
      width: obstacle.width_m,
      height: obstacle.depth_m,
      fill: "#8c6550",
      "fill-opacity": 0.75,
      stroke: "#613924",
      "stroke-width": 0.08,
    }).append(document.createTextNode(""));
  }
  $("wiring").textContent =
    d.strings.map((s) => s.id + " → MPPT " + s.mppt).join("   |   ") +
    "   →   " +
    d.inverter +
    "   →   " +
    d.meter;
}
function table(headers, rows) {
  const t = document.createElement("table");
  const head = t.createTHead().insertRow();
  for (const v of headers) {
    const th = text("th", v);
    th.scope = "col";
    head.append(th);
  }
  const body = t.createTBody();
  for (const values of rows) {
    const tr = body.insertRow();
    for (const v of values) tr.append(text("td", typeof v === "number" ? fmt(v) : v));
  }
  return t;
}
const valid = (i) => {
  const r = results.get(i);
  return r?.frozen === JSON.stringify(designs[i]) ? r : null;
};
function show() {
  $("undo").disabled = !previous.length;
  const box = $("summary"),
    result = valid(active);
  $("transfer").replaceChildren();
  $("ledger").replaceChildren();
  $("page").replaceChildren();
  $("previous").disabled = $("next").disabled = $("handoff").disabled = !result;
  $("compare").replaceChildren(
    table(
      [
        "Variant",
        "State",
        "AC potential",
        "Used locally",
        "Import",
        "Export",
        "Unmet",
      ],
      designs.map((v, i) => {
        const r = valid(i),
          ok = r && (!result || result.summary.basis === r.summary.basis),
          p = r?.summary.totals_kwh;
        return [
          v.design.variant,
          !r
            ? results.has(i)
              ? "Stale"
              : "Unrun"
            : ok
              ? "Ready"
              : "Different basis",
          ...(ok
            ? [p.ac, p.self_use, p.grid_import, p.grid_export, p.unmet]
            : Array(5).fill("–")),
        ];
      }),
    ),
  );
  if (!result) {
    box.textContent = results.has(active)
      ? "Inputs changed. Rerun this design."
      : "Run this design to see results.";
    return;
  }
  const { summary: s, page, offset, token: id } = result,
    p = s.totals_kwh;
  const cards = text("div", "");
  cards.className = "grid";
  for (const [name, key] of [
    ["Potential AC", "ac"],
    ["Used locally", "self_use"],
    ["Grid import", "grid_import"],
    ["Export", "grid_export"],
    ["Critical unmet", "critical_unmet"],
    ["Clipping", "clipping"],
    ["Curtailment", "curtailed"],
    ["Outage loss", "outage_loss"],
  ]) {
    const card = text("div", name + " · kWh");
    card.className = "metric";
    card.append(text("strong", fmt(p[key])));
    cards.append(card);
  }
  const notes = text("section", "");
  notes.className = "notices";
  notes.append(text("h3", "Read this before you use the numbers"));
  const list = text("ul", "");
  list.append(...s.notices.map((note) => text("li", note)));
  notes.append(list);
  box.replaceChildren(
    ...(s.notices.length ? [notes] : []),
    cards,
    text(
      "p",
      s.provenance.intervals +
        " intervals · " +
        fmt(s.specific_kwh_kwp) +
        " kWh/kWp · " +
        (s.annual_ac_kwh === null
          ? "Partial calendar · annual yield unavailable"
          : "Complete local year") +
        " · Run " +
        s.run_id.slice(0, 12),
    ),
  );
  const months = text("div", "");
  months.className = "scroll";
  months.append(
    table(
      ["Local month", "Potential kWh", "Import", "Export", "Unmet"],
      Object.entries(s.monthly_kwh).map(([m, v]) => [
        m,
        v.ac,
        v.grid_import,
        v.grid_export,
        v.unmet,
      ]),
    ),
  );
  box.append(
    months,
    text(
      "p",
      "Screening only. Constant inverter efficiency and operating voltage. No network validation. Backup operation requires explicit capability.",
    ),
  );
  showAdvanced(box, s, page);
  const links = text("div", "");
  links.className = "row";
  if (current().resource.redistribute)
    for (const k of ["pdf", "md", "csv", "json"]) {
      const link = text("a", k.toUpperCase());
      link.href = "/runs/" + id + "/export/" + k;
      links.append(link);
    }
  else links.textContent = "Portable reports disabled by resource rights.";
  designs.forEach((other, i) => {
    const r = valid(i);
    if (
      i === active ||
      !r ||
      r.summary.basis !== s.basis ||
      !other.resource.redistribute ||
      !current().resource.redistribute
    )
      return;
    for (const k of ["pdf", "md"]) {
      const link = text(
        "a",
        "Compare with " + other.design.variant + " (" + k + ")",
      );
      link.href = "/compare/" + id + "/" + r.token + "/" + k;
      links.append(link);
    }
  });
  box.append(links);
  const peaks = text("p", "");
  for (const [key, i] of Object.entries(s.peaks)) {
    if (i === null) continue;
    const btn = text(
      "button",
      "Peak " + key.replace("_", " ") + " · #" + (i + 1),
    );
    btn.onclick = () => {
      $("index").value = i + 1;
      $("transfer").replaceChildren();
      $("index").closest("details").open = true;
      $("index").focus();
    };
    peaks.append(btn);
  }
  box.append(peaks);
  const bars = text("div", "");
  bars.className = "bars";
  const stages = [
    ["DC output", p.dc],
    ["Cable", p.cable],
    ["Conversion", p.conversion],
    ["Clipping", p.clipping],
    ["Potential AC", p.ac],
    ["Outage", p.outage_loss],
    ["Transformer", p.transformer],
    ["Curtailment", p.curtailed],
    ["On site", p.self_use],
    ["Grid export", p.grid_export],
  ];
  for (const [name, value] of stages) {
    const row = text("div", "");
    const track = text("div", ""),
      fill = text("div", "");
    fill.style.width = (p.dc ? (value / p.dc) * 100 : 0) + "%";
    track.append(fill);
    row.append(text("span", name), track, text("span", fmt(value)));
    bars.append(row);
  }
  const loss = text("details", "");
  loss.append(text("summary", "Energy by stage · kWh relative to DC"), bars);
  box.append(loss);
  $("ledger").append(
    table(
      ["#", "Start", "Grid", ...Object.keys(p).map(label)],
      page.map((r, i) => [
        offset + i + 1,
        r.start,
        r.grid ? "On" : "Out",
        ...Object.keys(p).map((k) => r.kw[k]),
      ]),
    ),
  );
  $("page").textContent =
    offset + 1 + "–" + (offset + page.length) + " of " + s.provenance.intervals;
  $("previous").disabled = !offset;
  $("next").disabled = offset + page.length >= s.provenance.intervals;
}
function reset(values) {
  designs = values.map((v) => {
    v.design = {
      ac_route_m: 0,
      ac_ohm_per_m: 0,
      ac_line_voltage_v: null,
      transformer_idle_kw: 0,
      cold_design_c: null,
      hot_design_c: null,
      iam: "constant",
      ...v.design,
    };
    if (v.battery)
      v.battery = { island_min_kwh: 0, island_kw: null, ...v.battery };
    if (v.iv) v.iv = { below_lowest: "refuse", ...v.iv };
    return v;
  });
  active = selected = 0;
  previous = [];
  results.clear();
  render();
}
async function start(empty) {
  const sample = await request("/demo");
  if (empty) {
    sample.resource.csv_text = sample.resource.csv_text.split("\n")[0] + "\n";
    sample.design.strings = [];
    sample.design.exclusions = [];
    sample.design.name = "Untitled";
  }
  reset([sample]);
  message(
    empty
      ? "Add strings and import intervals. Replace fictional site and equipment values."
      : "Synthetic Copperbelt case · all equipment and weather values are fictional.",
  );
}
$("new").onclick = () => start(true).catch(report);
$("example").onclick = () => start(false).catch(report);
$("variants").onchange = (e) => {
  active = +e.target.value;
  selected = 0;
  previous = [];
  render();
  message("Selected " + plant().variant);
};
$("selection").onchange = (e) => {
  selected = +e.target.value;
  render();
};
$("clone").onclick = () => {
  const c = structuredClone(current());
  let number = designs.length + 1;
  while (designs.some((v) => v.design.variant === "design" + number)) number++;
  c.design.variant = "design" + number;
  designs.push(c);
  active = designs.length - 1;
  previous = [];
  render();
  message("Cloned design. Change any property and run.");
};
$("undo").onclick = () => {
  designs[active] = previous.pop();
  render();
  message("Edit undone");
};
$("add").onclick = () =>
  edit(() => {
    const d = plant(),
      i = d.strings.length;
    let n = i + 1;
    while (d.strings.some((s) => s.id === "S" + n)) n++;
    const s = structuredClone(
      d.strings.at(-1) || {
        x: 1,
        y: 1,
        width: 16,
        depth: 3,
        modules: 10,
        mppt: "A",
        tilt: 15,
        azimuth: 0,
        route_m: 20,
        rise_m: 0,
      },
    );
    if (i) s.y += s.depth + 1;
    s.id = "S" + n;
    d.strings.push(s);
    selected = i;
  }, true);
$("apply-polygons").onclick = () => {
  const readPolygon = (source) => ({
    points: source
      .trim()
      .split(/\r?\n/)
      .map((line) => {
        const values = line.split(",").map((s) => s.trim());
        if (
          values.length !== 2 ||
          values.some((s) => !s || !Number.isFinite(Number(s)))
        )
          throw Error("Enter two finite coordinates per vertex");
        return values.map(Number);
      }),
  });
  try {
    const boundary = $("boundary").value.trim();
    const exclusions = $("polygon-exclusions").value.trim();
    const polygon = boundary ? readPolygon(boundary) : null;
    const holes = exclusions
      ? exclusions.split(/\r?\n\s*\r?\n/).map(readPolygon)
      : [];
    edit(() => {
      plant().boundary = polygon;
      plant().polygon_exclusions = holes;
    }, true);
  } catch (e) {
    report(e);
  }
};
$("fill-layout").onclick = async () => {
  if (running) return;
  const frozen = JSON.stringify(current()),
    index = active;
  try {
    const result = await request("/layout/fill", {
      study: current(),
      spec: {
        count: $("fill-count").valueAsNumber,
        gap_east_m: $("fill-east").valueAsNumber,
        gap_south_m: $("fill-south").valueAsNumber,
      },
    });
    if (running || active !== index || JSON.stringify(current()) !== frozen)
      return;
    edit(() => {
      plant().strings = result.strings;
      selected = 0;
    }, true);
    message(
      "Placed " +
        result.quantities.placed +
        " strings of " +
        result.quantities.requested +
        " requested. Review route estimates.",
    );
  } catch (e) {
    report(e);
  }
};
$("exclude").onclick = () =>
  edit(() => {
    plant().exclusions.push({ x: 1, y: 1, width: 2, depth: 2 });
    selected = footprints().length - 1;
  }, true);
$("remove").onclick = () =>
  edit(() => {
    const d = plant();
    if (selected < 0) return;
    if (selected < d.strings.length) d.strings.splice(selected, 1);
    else d.exclusions.splice(selected - d.strings.length, 1);
  }, true);
$("series").onchange = (e) =>
  edit(() => {
    current().resource.csv_text = e.target.value;
    delete current().resource.alignment;
    $("sample").replaceChildren();
  });
$("csv").onchange = async (e) => {
  const file = e.target.files[0];
  if (!file) return;
  if (file.size > 8000000) return message("CSV is too large", true);
  const c = current(),
    value = await file.text();
  if (c !== current()) return;
  edit(() => {
    c.resource.csv_text = value;
    delete c.resource.alignment;
    c.resource.supplier = "";
    c.resource.revision = "";
    c.resource.licence = "";
    c.resource.read = c.resource.cache = c.resource.redistribute = false;
  }, true);
  message(
    "Set the new source, revision, licence and permissions in Resource & permissions.",
  );
};
$("preview").onclick = async () => {
  try {
    const v = await request("/preview", current().resource);
    $("sample").textContent =
      v.intervals +
      " intervals\n" +
      v.start +
      " to " +
      v.end +
      "\n" +
      (v.quality_hours
        ? "Declared quality: " + Object.entries(v.quality_hours).map(([key, hours]) => key + " " + hours + " h").join(", ") + "\n"
        : "Quality: not supplied\n") +
      v.sample.map((r) => r.start + " · " + r.demand_kw + " kW" + (r.quality ? " · " + r.quality : "")).join("\n");
    message("Checked · " + v.raw_sha256);
  } catch (e) {
    report(e);
  }
};
$("save").onclick = () => {
  if (
    designs.some(
      (c) => !c.resource.read || !c.resource.cache || !c.resource.redistribute,
    )
  )
    return message("Project packaging blocked by resource rights", true);
  const a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob([JSON.stringify(designs, null, 2)], { type: "application/json" }),
  );
  a.download = "solar-project.json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
};
$("choose-project").onclick = () => $("open").click();
$("open").onchange = async (e) => {
  try {
    const data = JSON.parse(await e.target.files[0].text()),
      values = Array.isArray(data) ? data : [data];
    if (
      !values.length ||
      new Set(values.map((c) => c.design.variant)).size !== values.length
    )
      throw Error("Empty or duplicate designs");
    for (const value of values) await request("/validate", value);
    reset(values);
    $("open").value = "";
    message("Opened " + values.length + " design(s)");
  } catch (err) {
    report(err);
  }
};
$("run").onclick = async () => {
  running = true;
  token = null;
  const frozen = JSON.stringify(current());
  $("progress").hidden = false;
  $("progress").value = 0;
  for (const el of document.querySelectorAll("nav,aside,article"))
    el.inert = true;
  $("cancel").disabled = true;
  message("Checking design…");
  try {
    token = (await request("/runs", current())).token;
    $("cancel").disabled = false;
    for (;;) {
      const r = await request("/runs/" + token);
      if (r.status === "complete") {
        results.set(active, { ...r, token, frozen });
        show();
        message("Study complete · " + plant().variant);
        break;
      }
      if (r.status !== "running") {
        message(r.error || r.status, r.status === "failed");
        break;
      }
      const [done, total] = r.progress;
      $("progress").value = total ? (100 * done) / total : 0;
      message("Running · " + done + " / " + total);
      await new Promise((resolve) => setTimeout(resolve, 200));
    }
  } catch (e) {
    report(e);
  } finally {
    for (const el of document.querySelectorAll("nav,aside,article"))
      el.inert = false;
    $("cancel").disabled = true;
    $("progress").hidden = true;
    running = false;
  }
};
$("cancel").onclick = () =>
  request("/runs/" + token, null, "DELETE").catch(report);
async function paginate(step) {
  const r = valid(active);
  const data = await request(
    "/runs/" + r.token + "?offset=" + (r.offset + step),
  );
  if (r === valid(active)) {
    Object.assign(r, data);
    show();
  }
}
$("previous").onclick = () => paginate(-25).catch(report);
$("next").onclick = () => paginate(25).catch(report);
$("handoff").onclick = async () => {
  $("transfer").replaceChildren();
  const r = valid(active),
    params = new URLSearchParams({
      terminal: $("terminal").value,
      revision: $("revision").value,
      index: +$("index").value - 1,
    });
  try {
    const data = await request("/runs/" + r.token + "/snapshot?" + params);
    if (r === valid(active)
      && params.get("terminal") === $("terminal").value
      && params.get("revision") === $("revision").value
      && params.get("index") === String(+$("index").value - 1))
      $("transfer").textContent = JSON.stringify(data, null, 2);
  } catch (e) {
    report(e);
  }
};
start(false).catch(report);

for (const name of ["terminal", "revision", "index"])
  $(name).oninput = () => $("transfer").replaceChildren();

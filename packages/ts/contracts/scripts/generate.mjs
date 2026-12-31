import { readFile, writeFile, readdir } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { compile } from "json-schema-to-typescript";
const root = fileURLToPath(new URL("../../../../contracts/", import.meta.url));
const output = fileURLToPath(new URL("../src/generated.ts", import.meta.url));
const schemas = new Map();
async function scan(path) {
  for (const item of await readdir(path, { withFileTypes: true })) {
    const p = path + "/" + item.name;
    if (item.isDirectory()) await scan(p);
    else if (item.name.endsWith(".schema.json")) {
      const schema = JSON.parse(await readFile(p, "utf8"));
      schemas.set(schema.$id, schema);
    }
  }
}
await scan(root);
function inline(value) {
  if (Array.isArray(value)) return value.map(inline);
  if (value && typeof value === "object") {
    if (value.$ref?.startsWith("urn:")) {
      const ref = schemas.get(value.$ref);
      if (!ref) throw new Error("Unknown contract " + value.$ref);
      return inline(ref);
    }
    return Object.fromEntries(
      Object.entries(value).map(([k, v]) => [k, inline(v)]),
    );
  }
  return value;
}
let text =
  "// Generated from repository contracts. Run pnpm generate after a Contract Change.\n";
for (const [name, path] of [
  ["PowerNetwork", "power/network"],
  ["LoadflowResult", "power/loadflow-result"],
  ["ShortcircuitResult", "power/shortcircuit-result"],
  ["MotorstartResult", "power/motorstart-result"],
  ["ProjectManifest", "project/manifest"],
]) {
  const schema = JSON.parse(
    await readFile(root + "/" + path + ".schema.json", "utf8"),
  );
  text += await compile({ ...inline(schema), title: name }, name, {
    bannerComment: "",
    additionalProperties: false,
    declareExternallyReferenced: true,
  });
  if (name === "PowerNetwork")
    text +=
      "\nexport const powerNetworkSchema = " +
      JSON.stringify(schema, null, 2) +
      " as const;\n";
}
const legacy = JSON.parse(
  await readFile(root + "/v0.1/power/network.schema.json", "utf8"),
);
let legacyText = await compile(
  { ...legacy, title: "LegacyPowerNetwork" },
  "LegacyPowerNetwork",
  { bannerComment: "", additionalProperties: false },
);
legacyText +=
  "\nexport const legacyPowerNetworkSchema = " +
  JSON.stringify(legacy, null, 2) +
  " as const;\n";
const outputs = [
  [output, text],
  [output.replace("generated.ts", "legacy.ts"), legacyText],
];
for (const [path, content] of outputs) {
  if (process.argv.includes("--check")) {
    if ((await readFile(path, "utf8")) !== content)
      throw new Error("Generated contract types are stale; run pnpm generate");
  } else await writeFile(path, content);
}
console.log(
  "Generated contract types " +
    (process.argv.includes("--check") ? "match source schemas." : "written."),
);

// New independently versioned time contracts keep public power types unchanged.
await import('./generate-time.mjs');

const networkV1 = JSON.parse(await readFile(root + "/power/network-v1.schema.json", "utf8"));
const networkV1Text = await compile(networkV1, "PowerNetworkV1", {bannerComment: "// Generated from network-v1.schema.json. Do not edit.", additionalProperties: false})
  + "\nexport const powerNetworkV1Schema = " + JSON.stringify(networkV1, null, 2) + " as const;\n";
const networkV1Path = output.replace("generated.ts", "network-v1.ts");
if (process.argv.includes("--check")) {
  if (await readFile(networkV1Path, "utf8") !== networkV1Text) throw new Error("Stale network v1 type");
} else await writeFile(networkV1Path, networkV1Text);

for (const [name, path, folder, withSchema] of [
  ["PowerDiagramV1", "project/diagram", "diagram"],
  ["PowerStudyCaseV1", "studies/study-case", "studies"],
  ["LoadFlowCommandV1", "studies/load-flow-command", "studies"],
  ["StudyRunEnvelopeV1", "studies/run-envelope", "studies"],
  ["ContingencyCommandV1", "studies/contingency-command", "studies/contingency"],
  ["ContingencyResultV1", "studies/contingency-result", "studies/contingency"],
  ["ShortCircuitCommandV1", "studies/short-circuit-command", "studies/shortcircuit"],
  ["ShortCircuitResultV1", "studies/short-circuit-result", "studies/shortcircuit"],
  ["MotorStartingCommandV1", "studies/motor-starting-command", "studies/plant", true],
  ["HarmonicCommandV1", "studies/harmonic-command", "studies/plant", true],
  ["ProtectionCommandV1", "studies/protection-command", "studies/plant", true],
  ["ArcFlashCommandV1", "studies/arc-flash-command", "studies/plant", true],
  ["AnsiDutyCommandV1", "studies/ansi-duty-command", "studies/plant", true],
  ["VoltageStabilityCommandV1", "studies/voltage-stability-command", "studies/plant", true],
  ["UnbalancedLoadFlowCommandV1", "studies/unbalanced-load-flow-command", "studies/plant", true],
  ["TransientStabilityCommandV1", "studies/transient-stability-command", "studies/plant", true],
  ["OptimalPowerFlowCommandV1", "studies/optimal-power-flow-command", "studies/plant", true],
  ["CapacitorPlacementCommandV1", "studies/capacitor-placement-command", "studies/plant", true],
  ["BatterySizingCommandV1", "studies/battery-sizing-command", "studies/plant", true],
  ["StudyResultV1", "studies/study-result", "studies/plant"],
  ["AutomationProjectV1", "automation/project", "automation", true],
  ["AutomationDiagramV1", "automation/diagram", "automation", true],
  ["AutomationCapabilityProfileV1", "automation/capability-profile", "automation", true],
  ["SimulationModelV1", "simulation/model", "simulation", true],
  ["SimulationDiagramV1", "simulation/diagram", "simulation", true],
  ["SimulationResultV1", "simulation/result", "simulation", true],
  ["SimulationWaveformHeaderV1", "simulation/waveform-header", "simulation", true],
]) {
  const schema = JSON.parse(await readFile(root + "/" + path + ".schema.json", "utf8"));
  const { mkdir } = await import("node:fs/promises");
  const directory = output.replace("generated.ts", folder);
  await mkdir(directory, { recursive: true });
  const target = directory + "/" + name + ".ts";
  const data = await compile(inline(schema), name, {bannerComment: "// Generated from versioned repository contract.", additionalProperties: false})
    + (withSchema ? `\nexport const ${name[0].toLowerCase()}${name.slice(1)}Schema = ${JSON.stringify(schema, null, 2)} as const;\n` : "");
  if (process.argv.includes("--check")) {
    if (await readFile(target, "utf8") !== data) throw Error("Stale generated " + name);
  } else await writeFile(target, data);
}

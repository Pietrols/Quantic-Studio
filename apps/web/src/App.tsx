/** The first workspaces of solar PV and PLC. Power projects open in the power workbench at `/` (WP-3.59). */
import { useEffect, useState } from "react";
import { api, ApiError, type Diagnostic, type ModelInfo, type ProjectInfo } from "./api";
import { PVWorkspace } from "./workspaces/pv";
import { PLCWorkspace } from "./workspaces/plc";

const SUITES = [
  { prefix: "power", name: "Power systems", planned: false,
    view: "POWER MODEL / VERSION 0.2", scope: "Power systems | Opens in the power workbench" },
  { prefix: "automation", name: "Industrial automation", planned: false,
    view: "AUTOMATION WORKSPACE / PLC PROGRAM", scope: "Industrial automation | Simulated scans only" },
  { prefix: "circuit", name: "Electronics & control", planned: true,
    view: "CIRCUIT MODEL", scope: "Electronics and control | Planned" },
  { prefix: "pv", name: "Solar PV", planned: false,
    view: "SOLAR PV WORKSPACE / SITE MODEL", scope: "Solar PV | Offline fixed-tilt yield" },
];

function textError(error: unknown): Diagnostic[] {
  return error instanceof ApiError
    ? error.diagnostics
    : [{ code: "REQUEST_FAILED", message: error instanceof Error ? error.message : String(error) }];
}

export function App() {
  const [paths, setPaths] = useState<string[]>([]),
    [path, setPath] = useState(""),
    [info, setInfo] = useState<ProjectInfo>(),
    [infoPath, setInfoPath] = useState(""),
    [modelId, setModelId] = useState(""),
    [model, setModel] = useState<ModelInfo>(),
    [notice, setNotice] = useState("Connecting to local project API..."),
    [issues, setIssues] = useState<Diagnostic[]>([]),
    [studyId, setStudyId] = useState(""),
    [formats, setFormats] = useState(["markdown"]),
    [format, setFormat] = useState("markdown");

  useEffect(() => {
    let active = true;
    Promise.all([api.projects(), api.health()])
      .then(([projects, health]) => {
        if (!active) return;
        setPaths(projects.projects);
        setPath(projects.projects.includes("multi_domain") ? "multi_domain" : projects.projects[0] || "");
        setFormats(health.report_formats);
        setNotice("Connected to local API");
      })
      .catch((e) => {
        if (!active) return;
        setIssues(textError(e));
        setNotice("Start the local API to open a project");
      });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (!path) return;
    let active = true;
    // Forget the previous project's model before the new model list arrives (WP-1.16).
    setModelId("");
    setModel(undefined);
    setInfo(undefined);
    api
      .project(path)
      .then((value) => {
        if (!active) return;
        setInfo(value);
        setInfoPath(path);
        // The models that have a workspace here come first.
        const first = value.models.find((m) => ["pv.site", "automation.plc"].includes(m.model_type)) ?? value.models[0];
        setModelId(first?.model_id ?? "");
        setIssues(value.diagnostics);
      })
      .catch((e) => active && setIssues(textError(e)));
    return () => { active = false; };
  }, [path]);

  useEffect(() => {
    // Only request a model that belongs to the loaded project (WP-1.16).
    if (!path || !modelId || infoPath !== path || !info?.models.some((m) => m.model_id === modelId)) return;
    let active = true;
    setModel(undefined);
    setNotice("Opening model...");
    api
      .model(path, modelId)
      .then((value) => {
        if (!active) return;
        setModel(value);
        setIssues(value.diagnostics);
        setStudyId(info?.studies.find((s) => s.model_id === modelId)?.study_id || "");
        setNotice("Model opened");
      })
      .catch((e) => active && setIssues(textError(e)));
    return () => { active = false; };
  }, [path, modelId, info, infoPath]);

  const suite = model?.model_type.split(".")[0];
  const current = SUITES.find((s) => s.prefix === suite);
  const file = info?.models.find((m) => m.model_id === modelId)?.file;
  return (
    <div className="app-shell">
      <aside className="rail">
        <a className="brand" href="#workspace" aria-label="Quantic Studio">
          <span className="brand-mark">Q</span>
          <span>QUANTIC<strong>STUDIO</strong></span>
        </a>
        <a href="/">Power workbench</a>
        <div className="rail-label">ENGINEERING SUITES</div>
        {SUITES.map((s, i) => (
          <div key={s.prefix} className={`suite ${s === current ? "active" : ""} ${s.planned ? "future" : ""}`} aria-current={s === current ? "true" : undefined}>
            <span>{String(i + 1).padStart(2, "0")}</span>
            {s.name}
            {s.planned && <small>Planned</small>}
          </div>
        ))}
        <div className="rail-label">PROJECT</div>
        <label className="rail-field">
          Open project
          <select aria-label="Project" value={path} onChange={(e) => setPath(e.target.value)}>
            <option value="">Select project</option>
            {paths.map((p) => <option key={p}>{p}</option>)}
          </select>
        </label>
        <div className="model-list" aria-label="Project models">
          {info?.models.map((m) => (
            <button key={m.model_id} className={m.model_id === modelId ? "model active" : "model"} onClick={() => setModelId(m.model_id)}>
              <span className="model-dot" />
              <span>{m.model_id}<small>{m.model_type}</small></span>
            </button>
          ))}
        </div>
        <div className="rail-footer">
          <span className="online-dot" />
          Local project service
          <br />
          <small>Versioned models. Traceable results.</small>
        </div>
      </aside>
      <main id="workspace">
        <header className="workspace-header">
          <div>
            <div className="eyebrow">{current?.view ?? "PROJECT MODEL"}</div>
            <h1>{info?.name || "Open an engineering project"}</h1>
          </div>
        </header>
        <section className="toolbar">
          <div className="model-heading">
            <strong>{modelId || "No model"}</strong>
            <span>{model?.model_type ?? "Model data"}</span>
          </div>
          <label>
            Study
            <select aria-label="Study" value={studyId} disabled={!model} onChange={(e) => setStudyId(e.target.value)}>
              {info?.studies.filter((s) => s.model_id === modelId).map((s) => <option key={s.study_id} value={s.study_id}>{s.study_id}</option>)}
            </select>
          </label>
          <label>
            Report
            <select aria-label="Report format" value={format} onChange={(e) => setFormat(e.target.value)}>
              {formats.map((f) => <option key={f} value={f}>{f === "pdf" ? "PDF" : "Markdown"}</option>)}
            </select>
          </label>
        </section>
        <div className="status-line" role="status"><span className="online-dot" />{notice}</div>
        <div className="work-area suite-view">
          <section className="canvas-area" aria-label="Engineering diagram">
            {model?.model_type === "pv.site" && model.data.schema_version === "0.1.0" && info ? (
              <PVWorkspace key={`${path}:${modelId}`} projectPath={path} project={info}
                model={model} studyId={studyId} reportFormat={format} />
            ) : model?.model_type === "automation.plc" && model.data.schema_version === "0.1.0" && info ? (
              <PLCWorkspace key={`${path}:${modelId}`} projectPath={path} project={info}
                model={model} studyId={studyId} reportFormat={format} />
            ) : model?.model_type === "power.network" ? (
              <div className="foreign-model">
                <h2>This power model opens in the power workbench</h2>
                <p>
                  It is stored in the first format, version 0.2. In the <a href="/">power workbench</a> choose File, then
                  Import network, and take the file {file} from the project folder {path}. The import makes a new project and
                  lists what was converted. The stored model here is not changed.
                </p>
                <pre>{JSON.stringify(model.data, null, 2)}</pre>
              </div>
            ) : model ? (
              <div className="foreign-model">
                <h2>Stored model</h2>
                <p>{model.model_type} is retained in this project. It has no editor on this page.</p>
                <pre>{JSON.stringify(model.data, null, 2)}</pre>
              </div>
            ) : (
              <div className="empty">
                <span className="empty-icon">Q</span>
                <h2>One project, specialised models</h2>
                <p>Start the local API, then select a project with a solar PV or PLC model.</p>
                <code>uv run qe-api --project-root examples</code>
              </div>
            )}
          </section>
        </div>
        {issues.length ? (
          <section className="diagnostics" aria-label="Diagnostics">
            <h2>Diagnostics <span>{issues.length}</span></h2>
            {issues.map((d, i) => (
              <div key={i} className={"diagnostic " + (d.severity || "error")}>
                <strong>{d.code}</strong>
                <span>{d.element_ref ? `${d.element_ref.element_type}:${d.element_ref.element_id}.${d.element_ref.field} - ` : ""}{d.message}</span>
              </div>
            ))}
          </section>
        ) : null}
        <footer className="workspace-footer">
          Quantic Studio <span>{current?.scope ?? "Project data"}</span>
          <span>Solver data and limitations remain visible in every report.</span>
        </footer>
      </main>
    </div>
  );
}

"""Background runs: queued, running, then exactly one terminal state, stored once."""
import threading
import time
import uuid
from importlib.metadata import version

from qe_core.results import ResultStore, study_input_hash

from qe_api.runner import WorkerError

ENGINE = "qe_power.native"
SOLVED = {"converged", "partial", "completed"}
MAX_ACTIVE, KEEP_FINISHED = 16, 200


class Job:
    def __init__(self, project, folder, payload, revision):
        self.id = f"run-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}-{uuid.uuid4().hex[:8]}"
        self.project, self.folder, self.payload = project, folder, payload
        self.cancelled, self.changed = threading.Event(), threading.Condition()
        self.events, self.done = [], False
        self.envelope = {
            "schema_version": "1.0.0", "run_id": self.id, "project_id": project, "model_revision": revision,
            "study_case_id": payload["case"]["id"], "command_id": payload["command"]["id"],
            "input_hash": study_input_hash(payload["network"], payload["case"], payload["command"]),
            "engine": ENGINE, "engine_version": version("qe-power"), "lifecycle": "queued", "convergence": "not_evaluated",
            "limit_assessment": "not_evaluated", "diagnostics": [], "trace_ref": None, "valid_result": False}

    def emit(self, kind, **data):
        with self.changed:
            self.events.append({"type": kind, **data})
            self.changed.notify_all()

    def finish(self):
        self.emit("finished", envelope=self.envelope)
        with self.changed:
            self.done = True
            self.changed.notify_all()

    def stream(self):
        """Every event from the start, then live ones until the run ends."""
        sent = 0
        while True:
            with self.changed:
                self.changed.wait_for(lambda seen=sent: len(self.events) > seen or self.done, timeout=15)
                fresh, ended = self.events[sent:], self.done
            sent += len(fresh)
            yield fresh
            if ended and not fresh:
                return


def _message(text, severity, terminal=None):
    ref = {"element_type": "terminals", "element_id": terminal, "field": "vm_pu"} if terminal else None
    return {"code": "SOLVER_MESSAGE", "severity": severity, "message": text, "element_ref": ref}


def _partial(result):
    """Part of the network has no supply. A contingency study says so in its base case."""
    return result.get("base_case", result)["status"] == "partial"


def _judge(envelope, answer):
    """Envelope states from a worker answer, and the result split from its trace."""
    result, trace = answer["result"], []
    notes = list(answer["diagnostics"])
    good = result["status"] in SOLVED
    if "contingencies" in result:
        texts, worst = result["base_case"]["diagnostics"], None
        exceeded = bool(result["base_case"]["violations"]) or any(r["violations"] or r["unsupplied_terminal_ids"] for r in result["contingencies"])
        unsolved = any(r["evaluation"] == "full_ac" and r["status"] not in SOLVED for r in result["contingencies"])
        judged = "violated" if exceeded or unsolved else \
            "not_evaluated" if any(r["evaluation"] != "full_ac" for r in result["contingencies"]) else "passed"
    elif "study" in result:
        texts, worst = result["messages"], None
        judged = "violated" if result["violations"] else "passed" if result["limits_checked"] else "not_evaluated"
    elif "faults" in result:
        # Fault currents are not compared with any rating yet, so nothing may look approved.
        texts, worst, judged = [], None, "not_evaluated"
    else:
        trace = result.pop("trace")
        texts = result["messages"]
        known = {t["terminal_id"] for t in result["terminals"]}
        worst = next((e.get("worst_node") for e in reversed(trace) if e.get("worst_node")), None) if not good else None
        judged = "not_evaluated" if result["method"] == "dc" else "violated" if result["violations"] else "passed"
        if known and worst not in known:
            worst = None
    notes += [_message(text, "info" if good else "error", worst) for text in texts]
    if not good and not texts:
        notes.append(_message(f"The study ended as {result['status']}", "error", worst))
    envelope.update(lifecycle="completed", convergence="not_converged" if not good else "partial" if _partial(result) else "converged", diagnostics=notes,
                    limit_assessment=judged if good else "not_evaluated", valid_result=good, trace_ref=f"{envelope['run_id']}.trace.json")
    return result, trace


class Jobs:
    def __init__(self, runner):
        self.runner, self.jobs, self.lock = runner, {}, threading.Lock()

    def start(self, job):
        with self.lock:
            if sum(not j.done for j in self.jobs.values()) >= MAX_ACTIVE:
                raise WorkerError("STUDY_BUSY", "Too many runs are waiting; retry later", 429)
            for old in [k for k, j in self.jobs.items() if j.done][:-KEEP_FINISHED]:
                del self.jobs[old]
            self.jobs[job.id] = job
        job.emit("state", state="queued")
        threading.Thread(target=self._run, args=(job,), daemon=True).start()

    def get(self, project, run_id):
        job = self.jobs.get(run_id)
        return job if job and job.project == project else None

    def _run(self, job):
        result, trace = None, []
        envelope = dict(job.envelope)
        try:
            answer = self.runner.run(
                {"study_type": "power.v1", **job.payload}, cancel=job.cancelled, wait=True,
                on_start=lambda: job.emit("state", state="running"), on_progress=lambda row: job.emit("progress", **row))
            if answer.get("error"):
                envelope.update(lifecycle="failed", diagnostics=answer["diagnostics"])
            else:
                result, trace = _judge(envelope, answer)
        except WorkerError as exc:
            state = "cancelled" if exc.code == "STUDY_CANCELLED" else "failed"
            envelope.update(lifecycle=state, diagnostics=[{"code": exc.code, "severity": "warning" if state == "cancelled" else "error",
                                                           "message": exc.message, "element_ref": None}])
        except Exception as exc:  # A run must always reach a terminal state the user can see.
            envelope = dict(job.envelope) | {"lifecycle": "failed", "diagnostics": [
                {"code": "RUN_FAILURE", "severity": "error", "message": f"{type(exc).__name__}: {exc}", "element_ref": None}]}
            result, trace = None, []
        try:
            ResultStore(job.folder).save(envelope, result, trace)
        except (OSError, ValueError) as exc:
            envelope = dict(job.envelope) | {"lifecycle": "failed", "diagnostics": [
                {"code": "RESULT_WRITE", "severity": "error", "message": f"The result could not be stored: {exc}", "element_ref": None}]}
        job.envelope = envelope
        job.finish()

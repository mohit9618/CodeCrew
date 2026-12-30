"use client";

import { useEffect, useState } from "react";

const STEPS = [
  ["cloning", "Clone repository"],
  ["analyzing", "Analyze code"],
  ["intake", "Understand request"],
  ["project_manager", "Write specification"],
  ["architect", "Plan tasks"],
  ["developer", "Write code"],
  ["tester", "Run tests"],
  ["reviewer", "Review"],
  ["human_approval", "Your approval"],
];

async function api(path, body) {
  let response;

  try {
    response = await fetch(`/api${path}`, {
      method: body ? "POST" : "GET",
      headers: body ? { "Content-Type": "application/json" } : undefined,
      body: body ? JSON.stringify(body) : undefined,
      cache: "no-store",
    });
  } catch {
    throw new Error("Cannot reach the web server.");
  }

  const data = await response.json().catch(() => null);

  if (!response.ok || !data) {
    const detail = data?.detail;
    const message = Array.isArray(detail)
      ? detail.map((item) => item.msg).join(", ")
      : detail;
    const error = new Error(
      message || "Cannot reach the backend. Is uvicorn running on port 8000?"
    );
    error.status = response.status;
    throw error;
  }

  return data;
}

function outcome(run) {
  if (run.status === "blocked") return ["bad", "Blocked: " + run.last_error];
  if (run.status === "failed") return ["bad", "Tests still failed after all attempts."];
  if (run.approval_status === "reject") return ["bad", "You rejected these changes."];
  if (run.approval_status === "approve")
    return ["good", "Approved. The changes are in the local workspace folder; download the patch to apply them."];
  if (run.approval_status === "request_changes")
    return ["bad", "The limit on change requests was reached."];
  return ["bad", "The run ended without a result."];
}

function Progress({ run }) {
  const current = run.phase === "awaiting_approval" ? "human_approval" : run.step;
  const index = STEPS.findIndex(([key]) => key === current);

  return (
    <ol className="steps">
      {STEPS.map(([key, label], i) => (
        <li key={key} className={i < index ? "done" : i === index ? "active" : ""}>
          {label}
        </li>
      ))}
    </ol>
  );
}

function Progress({ run }) {
  const current = run.phase === "awaiting_approval" ? "human_approval" : run.step;
  // An approved run has completed every step.
  const index =
    run.phase === "finished" ? STEPS.length : STEPS.findIndex(([key]) => key === current);

  return (
    <ol className="steps">
      {STEPS.map(([key, label], i) => {
        const state = i < index ? "done" : i === index ? "active" : "";

        return (
          <li key={key} className={state} aria-current={state === "active" ? "step" : undefined}>
            <span className="marker" aria-hidden="true">
              {state === "done" ? "\u2713" : ""}
            </span>
            {label}
          </li>
        );
      })}
    </ol>
  );
}


function Diff({ text }) {
  function kind(line) {
    if (line.startsWith("+++") || line.startsWith("---") || line.startsWith("diff ")) return "file";
    if (line.startsWith("@@")) return "hunk";
    if (line.startsWith("+")) return "add";
    if (line.startsWith("-")) return "remove";
    return "";
  }

  return (
    <pre className="diff">
      {text.split("\n").map((line, i) => (
        <span key={i} className={kind(line)}>
          {line || " "}
        </span>
      ))}
    </pre>
  );
}

function Review({ report }) {
  if (!report?.summary) return null;

  return (
    <section className="card">
      <h2>
        Review <span className="badge">{report.overall_status?.replace("_", " ")}</span>
      </h2>
      <p>{report.summary}</p>
      {report.findings?.map((finding, i) => (
        <div className="finding" key={i}>
          <strong>
            {finding.severity}: {finding.file_path}
          </strong>
          <p>{finding.description}</p>
          <p className="muted">{finding.recommendation}</p>
        </div>
      ))}
    </section>
  );
}

export default function Home() {
  const [repoUrl, setRepoUrl] = useState("");
  const [request, setRequest] = useState("");
  const [runId, setRunId] = useState("");
  const [run, setRun] = useState(null);
  const [feedback, setFeedback] = useState("");
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);
  // Changing this restarts the status checks after a decision.
  const [round, setRound] = useState(0);

  // The run ID is kept in the address bar, so a page reload keeps the run.
  useEffect(() => {
    const id = new URLSearchParams(window.location.search).get("run");
    if (id) setRunId(id);
  }, []);

  useEffect(() => {
    if (!runId) return;

    let stopped = false;
    let timer;

    async function check() {
      try {
        const data = await api(`/runs/${encodeURIComponent(runId)}/status`);
        if (stopped) return;
        setRun(data);
        setError("");
        if (data.phase === "running") timer = setTimeout(check, 2000);
      } catch (problem) {
        if (stopped) return;
        setError(problem.message);
        if (problem.status !== 404) timer = setTimeout(check, 5000);
      }
    }

    check();

    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [runId, round]);

  async function start(event) {
    event.preventDefault();
    setSending(true);
    setError("");

    try {
      const data = await api("/runs", { repo_url: repoUrl.trim(), request: request.trim() });
      window.history.replaceState(null, "", `?run=${data.run_id}`);
      setRun(null);
      setRunId(data.run_id);
    } catch (problem) {
      setError(problem.message);
    } finally {
      setSending(false);
    }
  }

  async function decide(decision) {
    if (decision === "request_changes" && !feedback.trim()) {
      setError("Write what should change first.");
      return;
    }

    setSending(true);
    setError("");

    try {
      await api(`/runs/${encodeURIComponent(runId)}/resume`, {
        decision,
        feedback: feedback.trim(),
      });
      setFeedback("");
      setRun({ ...run, phase: "running", step: "human_approval" });
      setRound(round + 1);
    } catch (problem) {
      setError(problem.message);
    } finally {
      setSending(false);
    }
  }

  function reset() {
    window.history.replaceState(null, "", window.location.pathname);
    setRunId("");
    setRun(null);
    setError("");
    setFeedback("");
  }

  function download() {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([run.diff], { type: "text/x-diff" }));
    link.download = "codecrew.patch";
    link.click();
    URL.revokeObjectURL(link.href);
  }

  const changesLeft = run ? run.max_revisions - run.revision_count : 0;

  return (
    <main>
      <header>
        <h1>CodeCrew</h1>
        <p className="muted">A team of AI agents that changes your code and waits for your approval.</p>
      </header>

      {error && <p className="notice bad">{error}</p>}

      {!runId && (
        <form className="card" onSubmit={start}>
          <label>
            GitHub repository URL
            <input
              type="url"
              required
              placeholder="https://github.com/username/repository"
              value={repoUrl}
              onChange={(e) => setRepoUrl(e.target.value)}
            />
          </label>
          <label>
            What should be changed?
            <textarea
              required
              minLength={5}
              maxLength={5000}
              rows={5}
              placeholder="In cart.py, add apply_discount(code) to Cart. Add tests."
              value={request}
              onChange={(e) => setRequest(e.target.value)}
            />
          </label>
          <button disabled={sending}>{sending ? "Starting..." : "Start run"}</button>
        </form>
      )}

      {runId && (
        <p className="runbar">
          <span className="muted">Run {runId}</span>
          <button type="button" className="plain" onClick={reset}>
            New run
          </button>
        </p>
      )}

      {run && (
        <>
                    {(run.phase === "running" ||
            run.phase === "awaiting_approval" ||
            (run.phase === "finished" && run.approval_status === "approve")) && (
            <section className="card">
              <Progress run={run} />
              {run.phase === "running" && (
                <p className="muted">
                  Working{run.attempt > 1 ? ` (attempt ${run.attempt})` : ""}. The free Groq tier
                  has pauses of up to a minute.
                </p>
              )}
            </section>
          )}

          {run.phase === "error" && <p className="notice bad">{run.error}</p>}

          {run.phase === "finished" && (
            <p className={`notice ${outcome(run)[0]}`}>{outcome(run)[1]}</p>
          )}

          {run.diff && (
            <section className="card">
              <h2>
                Changes
                {run.status === "passed" && <span className="badge good">tests passed</span>}
              </h2>
              {run.implementation_summary && <p>{run.implementation_summary}</p>}
              <Diff text={run.diff} />
              <button type="button" className="plain" onClick={download}>
                Download patch
              </button>
            </section>
          )}

          {run.phase !== "running" && <Review report={run.review_report} />}

          {run.phase === "awaiting_approval" && (
            <section className="card">
              <h2>Your decision</h2>
              <label>
                Feedback (needed to request changes)
                <textarea rows={3} value={feedback} onChange={(e) => setFeedback(e.target.value)} />
              </label>
              <div className="actions">
                <button disabled={sending} onClick={() => decide("approve")}>
                  Approve
                </button>
                <button
                  className="secondary"
                  disabled={sending || changesLeft <= 0}
                  onClick={() => decide("request_changes")}
                >
                  Request changes ({Math.max(changesLeft, 0)} left)
                </button>
                <button className="danger" disabled={sending} onClick={() => decide("reject")}>
                  Reject
                </button>
              </div>
            </section>
          )}
        </>
      )}
    </main>
  );
}
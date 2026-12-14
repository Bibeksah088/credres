import React, { useEffect, useState } from "react";

const SCENARIO_PRESETS = [
  {
    label: "S1: Dashboard Bug",
    title: "Collection Dashboard Numbers Mismatch",
    message: "The collection dashboard is showing incorrect numbers.",
  },
  {
    label: "S2: Ambiguous Req",
    title: "AI for Agent Productivity",
    message: "We need AI to improve agent productivity.",
  },
  {
    label: "S3: 7 PM Reclassify",
    title: "Dialer Blocked After 7 PM",
    message: "The system is not allowing agents to call customers after 7 PM. Please fix this.",
  },
  {
    label: "S4: Report Conflict",
    title: "Collection Report Downloads",
    message: "We need an option to download daily collection reports in CSV with masked phone numbers.",
  },
  {
    label: "S5: Failed Auto-Fix",
    title: "WhatsApp Messages Failing",
    message: "Customers are not receiving WhatsApp messages.",
  },
];

export default function App() {
  const [health, setHealth] = useState(null);
  const [users, setUsers] = useState([]);
  const [actorId, setActorId] = useState("USR-OPS");
  const [actorRole, setActorRole] = useState("ops_user");
  const [mainTab, setMainTab] = useState("workspace");
  const [inspectorTab, setInspectorTab] = useState("prd");

  const [conversations, setConversations] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [detail, setDetail] = useState(null);

  const [draftMsg, setDraftMsg] = useState("");
  const [senderMode, setSenderMode] = useState("user");
  const [stakeholderName, setStakeholderName] = useState("Finance Lead");
  const [busy, setBusy] = useState(false);
  const [banner, setBanner] = useState(null);

  const [kbEntries, setKbEntries] = useState([]);
  const [evalRuns, setEvalRuns] = useState([]);
  const [sandboxState, setSandboxState] = useState(null);

  const apiFetch = async (url, opts = {}) => {
    const headers = {
      "Content-Type": "application/json",
      "X-User-Id": actorId,
      "X-User-Role": actorRole,
      ...(opts.headers || {}),
    };
    const res = await fetch(url, { ...opts, headers });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || `HTTP ${res.status}`);
    }
    return data;
  };

  const notify = (text, ok = true) => {
    setBanner({ text, ok });
    setTimeout(() => setBanner(null), 5500);
  };

  const loadBootstrap = async () => {
    const [h, u] = await Promise.all([apiFetch("/api/health"), apiFetch("/api/users")]);
    setHealth(h);
    setUsers(u.users || []);
  };

  const loadConversations = async (pickFirst = false) => {
    const data = await apiFetch("/api/conversations");
    setConversations(data.conversations || []);
    if (pickFirst && data.conversations?.length && !selectedId) {
      setSelectedId(data.conversations[0].id);
    }
  };

  const loadDetail = async (cid) => {
    if (!cid) return;
    const data = await apiFetch(`/api/conversations/${cid}`);
    setDetail(data);
  };

  const loadKb = async () => {
    const data = await apiFetch("/api/kb");
    setKbEntries(data.entries || []);
  };

  const loadEvals = async () => {
    const data = await apiFetch("/api/evals");
    setEvalRuns(data.runs || []);
  };

  const loadSandbox = async () => {
    const dash = await apiFetch("/sandbox/dashboard/summary?date=2026-12-14");
    const rep = await apiFetch("/sandbox/reports/export?date=2026-12-14&fmt=json&mask_pii=true");
    setSandboxState({ dash, rep });
  };

  useEffect(() => {
    loadBootstrap().then(() => loadConversations(true)).catch((e) => notify(e.message, false));
  }, []);

  useEffect(() => {
    if (selectedId) {
      loadDetail(selectedId).catch((e) => notify(e.message, false));
    }
  }, [selectedId]);

  useEffect(() => {
    if (mainTab === "kb") loadKb().catch((e) => notify(e.message, false));
    if (mainTab === "evals") loadEvals().catch((e) => notify(e.message, false));
    if (mainTab === "sandbox") loadSandbox().catch((e) => notify(e.message, false));
  }, [mainTab]);

  const handleRoleChange = (uid) => {
    const found = users.find((u) => u.id === uid);
    if (found) {
      setActorId(found.id);
      setActorRole(found.role);
      notify(`Switched identity to ${found.name} (${found.role})`, true);
    }
  };

  const launchScenario = async (preset) => {
    setBusy(true);
    try {
      const res = await apiFetch("/api/conversations", {
        method: "POST",
        body: JSON.stringify({
          title: preset.title,
          initial_message: preset.message,
        }),
      });
      await loadConversations();
      setSelectedId(res.conversation.id);
      await loadDetail(res.conversation.id);
      notify(`Started '${preset.title}'`, true);
    } catch (e) {
      notify(e.message, false);
    } finally {
      setBusy(false);
    }
  };

  const sendReply = async (e) => {
    e.preventDefault();
    if (!draftMsg.trim()) return;
    setBusy(true);
    try {
      if (!selectedId) {
        const res = await apiFetch("/api/conversations", {
          method: "POST",
          body: JSON.stringify({ initial_message: draftMsg.trim() }),
        });
        setDraftMsg("");
        await loadConversations();
        setSelectedId(res.conversation.id);
        await loadDetail(res.conversation.id);
      } else {
        await apiFetch(`/api/conversations/${selectedId}/messages`, {
          method: "POST",
          body: JSON.stringify({
            content: draftMsg.trim(),
            sender_role: senderMode,
            sender_name: senderMode === "stakeholder" ? stakeholderName : undefined,
          }),
        });
        setDraftMsg("");
        await Promise.all([loadConversations(), loadDetail(selectedId)]);
      }
    } catch (e) {
      notify(e.message, false);
    } finally {
      setBusy(false);
    }
  };

  const reviewPR = async (prId, decision) => {
    try {
      await apiFetch(`/api/prs/${prId}/review`, {
        method: "POST",
        body: JSON.stringify({ decision, comment: `Reviewed via UI by ${actorRole}` }),
      });
      await Promise.all([loadConversations(), loadDetail(selectedId)]);
      notify(`PR ${prId} -> ${decision}`, true);
    } catch (e) {
      notify(e.message, false);
    }
  };

  const approvePRD = async (prdId) => {
    try {
      await apiFetch(`/api/prds/${prdId}/approve`, { method: "POST" });
      await Promise.all([loadConversations(), loadDetail(selectedId)]);
      notify(`PRD ${prdId} approved`, true);
    } catch (e) {
      notify(e.message, false);
    }
  };

  const resolveConflict = async (confId, resolution, note) => {
    try {
      await apiFetch(`/api/conflicts/${confId}/resolve`, {
        method: "POST",
        body: JSON.stringify({ resolution, resolution_note: note }),
      });
      await Promise.all([loadConversations(), loadDetail(selectedId)]);
      notify(`Conflict ${confId} resolved (${resolution})`, true);
    } catch (e) {
      notify(e.message, false);
    }
  };

  const triggerFollowup = async () => {
    try {
      const res = await apiFetch(`/api/followups/scan?conversation_id=${selectedId}`, { method: "POST" });
      await loadDetail(selectedId);
      notify(`Follow-up scan generated ${res.count} action(s)`, true);
    } catch (e) {
      notify(e.message, false);
    }
  };

  const validateIssue = async (simulatedOk) => {
    try {
      const res = await apiFetch(`/api/conversations/${selectedId}/validate`, {
        method: "POST",
        body: JSON.stringify({ simulated_outcome_ok: simulatedOk }),
      });
      await Promise.all([loadConversations(), loadDetail(selectedId)]);
      notify(`Validation result: ${res.status}`, res.validation_passed);
    } catch (e) {
      notify(e.message, false);
    }
  };

  const sendFeedback = async (msgId, rating) => {
    const note =
      rating === "correct"
        ? "Human verified agent decision and rationale as accurate."
        : window.prompt("What should the agent have classified/done instead?", "Should be config_or_ops rather than bug.");
    if (!note) return;
    try {
      const res = await apiFetch("/api/feedback", {
        method: "POST",
        body: JSON.stringify({
          conversation_id: selectedId,
          message_id: msgId,
          rating,
          expected_category: rating === "incorrect" ? "config_or_ops" : undefined,
          correction_note: note,
        }),
      });
      await loadDetail(selectedId);
      notify(res.kb_correction_id ? `Feedback saved to KB (${res.kb_correction_id})` : "Positive feedback recorded", true);
    } catch (e) {
      notify(e.message, false);
    }
  };

  const runEvalsNow = async () => {
    setBusy(true);
    try {
      await apiFetch("/api/evals/run", { method: "POST" });
      await loadEvals();
      notify("Evaluation suite completed!", true);
    } catch (e) {
      notify(e.message, false);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <span className="brand-dot" />
          <span>CredResolve — Autonomous AI Product & Engineering Agent</span>
          {health && <span className="badge">{health.llm_model}</span>}
        </div>
        <div className="nav-tabs">
          <button className={`tab-btn ${mainTab === "workspace" ? "active" : ""}`} onClick={() => setMainTab("workspace")}>
            Workspace
          </button>
          <button className={`tab-btn ${mainTab === "kb" ? "active" : ""}`} onClick={() => setMainTab("kb")}>
            Knowledge Base
          </button>
          <button className={`tab-btn ${mainTab === "evals" ? "active" : ""}`} onClick={() => setMainTab("evals")}>
            AI Evals & Quality
          </button>
          <button className={`tab-btn ${mainTab === "sandbox" ? "active" : ""}`} onClick={() => setMainTab("sandbox")}>
            Sandbox App
          </button>
        </div>
        <div className="role-box">
          <span style={{ color: "var(--muted)", fontSize: 12 }}>RBAC Role:</span>
          <select value={actorId} onChange={(e) => handleRoleChange(e.target.value)}>
            {users.map((u) => (
              <option key={u.id} value={u.id}>
                {u.name} [{u.role}]
              </option>
            ))}
          </select>
        </div>
      </header>

      {banner && (
        <div className={`toast-banner ${banner.ok ? "ok" : ""}`}>
          <span>{banner.text}</span>
          <button className="btn btn-sm btn-secondary" onClick={() => setBanner(null)}>Dismiss</button>
        </div>
      )}

      {mainTab === "workspace" && (
        <div className="workspace-grid">
          {/* Left: Conversation List */}
          <aside className="sidebar">
            <div className="pane-header">
              <span>Issues & Threads ({conversations.length})</span>
              <button className="btn btn-sm" onClick={() => { setSelectedId(null); setDetail(null); }}>+ New</button>
            </div>
            <div className="scroll-area">
              {conversations.map((c) => (
                <div
                  key={c.id}
                  className={`conv-item ${selectedId === c.id ? "active" : ""}`}
                  onClick={() => setSelectedId(c.id)}
                >
                  <div style={{ fontWeight: 600, marginBottom: 4 }}>{c.title}</div>
                  <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                    {c.current_classification && (
                      <span className={`badge badge-${c.current_classification}`}>{c.current_classification}</span>
                    )}
                    <span className="badge">{c.status}</span>
                    {c.open_conflicts > 0 && <span className="badge badge-err">{c.open_conflicts} conflict</span>}
                    {c.pending_prs > 0 && <span className="badge badge-ok">{c.pending_prs} PR</span>}
                  </div>
                </div>
              ))}
            </div>
          </aside>

          {/* Center: Chat & Scenario Launcher */}
          <main className="chat-pane">
            <div className="scenario-bar">
              <span style={{ fontSize: 12, color: "var(--muted)", alignSelf: "center" }}>Mandatory Scenarios:</span>
              {SCENARIO_PRESETS.map((p) => (
                <button key={p.label} className="btn btn-sm btn-secondary" disabled={busy} onClick={() => launchScenario(p)}>
                  {p.label}
                </button>
              ))}
            </div>

            <div className="scroll-area">
              {!detail ? (
                <div className="card">
                  <h3 style={{ marginTop: 0 }}>Describe a Problem or Launch a Scenario</h3>
                  <p style={{ color: "var(--muted)" }}>
                    Enter any natural-language bug report, operational question, or product requirement below — or click one of the 5 Mandatory Scenario buttons above.
                  </p>
                </div>
              ) : (
                detail.messages.map((m) => (
                  <div
                    key={m.id}
                    className={`msg-card ${
                      m.sender_role === "assistant"
                        ? "msg-assistant"
                        : m.sender_role === "stakeholder"
                        ? "msg-stakeholder"
                        : "msg-user"
                    }`}
                  >
                    <div className="msg-meta">
                      <strong>{m.sender_name} ({m.sender_role})</strong>
                      <span>{new Date(m.created_at).toLocaleTimeString()}</span>
                    </div>
                    <div>{m.content}</div>
                    {m.sender_role === "assistant" && (
                      <div style={{ marginTop: 8, display: "flex", gap: 6 }}>
                        <button className="btn btn-sm btn-secondary" onClick={() => sendFeedback(m.id, "correct")}>
                          Helpful / Accurate
                        </button>
                        <button className="btn btn-sm btn-secondary" onClick={() => sendFeedback(m.id, "incorrect")}>
                          Flag Incorrect (Teach KB)
                        </button>
                      </div>
                    )}
                  </div>
                ))
              )}
            </div>

            <form className="composer" onSubmit={sendReply}>
              {selectedId && (
                <div className="composer-row">
                  <span style={{ fontSize: 12, color: "var(--muted)" }}>Post as:</span>
                  <select value={senderMode} onChange={(e) => setSenderMode(e.target.value)}>
                    <option value="user">Requester (User)</option>
                    <option value="stakeholder">Conflicting Stakeholder (Scenario 4)</option>
                  </select>
                  {senderMode === "stakeholder" && (
                    <input
                      value={stakeholderName}
                      onChange={(e) => setStakeholderName(e.target.value)}
                      placeholder="Stakeholder title"
                      style={{ flex: 1 }}
                    />
                  )}
                </div>
              )}
              <div className="composer-row">
                <input
                  value={draftMsg}
                  onChange={(e) => setDraftMsg(e.target.value)}
                  placeholder={selectedId ? "Reply with clarifications or stakeholder input..." : "Describe a new bug or product requirement..."}
                  style={{ flex: 1 }}
                />
                <button className="btn" type="submit" disabled={busy}>
                  {busy ? "Working..." : "Send"}
                </button>
              </div>
            </form>
          </main>

          {/* Right: Structured Inspector */}
          <section className="inspector-pane">
            <div className="pane-header" style={{ gap: 4, flexWrap: "wrap" }}>
              {[
                ["prd", "PRD & Conflicts"],
                ["prs", "PRs & Diffs"],
                ["tickets", "Tickets & Follow-ups"],
                ["traces", "Traces & Cost"],
                ["audit", "Audit"],
              ].map(([k, label]) => (
                <button
                  key={k}
                  className={`tab-btn ${inspectorTab === k ? "active" : ""}`}
                  style={{ padding: "4px 8px", fontSize: 12 }}
                  onClick={() => setInspectorTab(k)}
                >
                  {label}
                </button>
              ))}
            </div>

            <div className="scroll-area">
              {!detail ? (
                <p style={{ color: "var(--muted)" }}>Select or create a conversation to inspect artifacts.</p>
              ) : (
                <>
                  {inspectorTab === "prd" && (
                    <>
                      <h4>Conflicts ({detail.conflicts.length})</h4>
                      {detail.conflicts.map((cf) => (
                        <div key={cf.id} className="card" style={{ borderColor: cf.status === "open" ? "var(--danger)" : "var(--success)" }}>
                          <div style={{ display: "flex", justifyContent: "space-between" }}>
                            <strong>{cf.id} ({cf.field_name})</strong>
                            <span className={`badge ${cf.status === "open" ? "badge-err" : "badge-ok"}`}>{cf.status}</span>
                          </div>
                          <p style={{ fontSize: 12 }}><strong>Existing ({cf.existing_source}):</strong> {cf.existing_decision}</p>
                          <p style={{ fontSize: 12 }}><strong>Incoming ({cf.conflicting_source}):</strong> {cf.conflicting_requirement}</p>
                          {cf.status === "open" && (
                            <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                              <button className="btn btn-sm btn-secondary" onClick={() => resolveConflict(cf.id, "keep_existing", "Retain masked PII default per SEC-PII-001")}>
                                Keep Existing
                              </button>
                              <button className="btn btn-sm btn-warn" onClick={() => resolveConflict(cf.id, "compromise", "RBAC-gated unmasked export for Finance only; masked default for Ops")}>
                                Compromise (RBAC Gate)
                              </button>
                            </div>
                          )}
                        </div>
                      ))}

                      <h4>Product Requirement Documents ({detail.prds.length})</h4>
                      {detail.prds.map((p) => (
                        <div key={p.id} className="card">
                          <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 6 }}>
                            <strong>{p.id} (v{p.version})</strong>
                            <span className="badge">{p.status}</span>
                          </div>
                          <div style={{ fontWeight: 600, marginBottom: 6 }}>{p.title}</div>
                          <div style={{ fontSize: 12, color: "var(--muted)" }}>
                            <p><strong>Problem:</strong> {p.content.problem_statement}</p>
                            <p><strong>Affected Users:</strong> {p.content.affected_users}</p>
                            <p><strong>Metrics:</strong> {(p.content.success_metrics || []).join("; ")}</p>
                            <p><strong>Agreed Decisions:</strong> {(p.content.agreed_decisions || []).map((d) => `${d.field_name}: ${d.decision}`).join(" | ")}</p>
                          </div>
                          {p.status !== "approved" && (
                            <button className="btn btn-sm btn-success" onClick={() => approvePRD(p.id)}>
                              Approve PRD (PM/Admin)
                            </button>
                          )}
                        </div>
                      ))}
                    </>
                  )}

                  {inspectorTab === "prs" && (
                    <>
                      <h4>Autonomous Pull Requests ({detail.pull_requests.length})</h4>
                      {detail.pull_requests.map((pr) => (
                        <div key={pr.id} className="card">
                          <div style={{ display: "flex", justifyContent: "space-between" }}>
                            <strong>{pr.id}</strong>
                            <span className={`badge ${pr.tests_passed ? "badge-ok" : "badge-err"}`}>{pr.status}</span>
                          </div>
                          <p style={{ fontWeight: 600, margin: "6px 0" }}>{pr.title}</p>
                          <p style={{ fontSize: 12, color: "var(--muted)" }}>Branch: <code>{pr.branch_name}</code></p>
                          <p style={{ fontSize: 12 }}><strong>Root Cause:</strong> {pr.root_cause}</p>
                          <pre className="diff">{pr.diff_text}</pre>
                          <pre className="diff">{pr.test_output}</pre>
                          {pr.status === "pending_review" && (
                            <div style={{ display: "flex", gap: 6 }}>
                              <button className="btn btn-sm btn-success" onClick={() => reviewPR(pr.id, "approve_merge")}>
                                Approve & Merge (Engineer)
                              </button>
                              <button className="btn btn-sm btn-danger" onClick={() => reviewPR(pr.id, "reject")}>
                                Reject
                              </button>
                            </div>
                          )}
                        </div>
                      ))}
                    </>
                  )}

                  {inspectorTab === "tickets" && (
                    <>
                      <div style={{ display: "flex", gap: 6, marginBottom: 10, flexWrap: "wrap" }}>
                        <button className="btn btn-sm btn-secondary" onClick={triggerFollowup}>Scan & Nudge Follow-ups</button>
                        <button className="btn btn-sm btn-success" onClick={() => validateIssue(true)}>Validate Fixed (Close)</button>
                        <button className="btn btn-sm btn-danger" onClick={() => validateIssue(false)}>Simulate Regression (Reopen)</button>
                      </div>
                      {detail.tickets.map((t) => (
                        <div key={t.id} className="card">
                          <div style={{ display: "flex", justifyContent: "space-between" }}>
                            <strong>{t.id}</strong>
                            <span className="badge">{t.status}</span>
                          </div>
                          <div style={{ fontWeight: 600, marginTop: 4 }}>{t.title}</div>
                          <p style={{ fontSize: 12, whiteSpace: "pre-wrap", color: "var(--muted)" }}>{t.description}</p>
                          <p style={{ fontSize: 12 }}>Assignee: <code>{t.assignee_role}</code></p>
                        </div>
                      ))}
                    </>
                  )}

                  {inspectorTab === "traces" && (
                    <>
                      <div className="card">
                        <strong>Telemetry:</strong> {detail.telemetry.total_latency_ms} ms | ${detail.telemetry.total_cost_usd}
                      </div>
                      <h4>Classification History</h4>
                      {detail.classifications.map((cl) => (
                        <div key={cl.id} className="card">
                          <div>
                            <span className={`badge badge-${cl.category}`}>{cl.category}</span>{" "}
                            {cl.is_reclassification ? <span className="badge badge-warn">Reclassified from {cl.previous_category}</span> : null}
                          </div>
                          <p style={{ fontSize: 12, marginBottom: 0 }}>{cl.rationale}</p>
                        </div>
                      ))}
                      <h4>Agent Execution Traces ({detail.traces.length})</h4>
                      {detail.traces.map((tr) => (
                        <div key={tr.id} className="card" style={{ padding: 8 }}>
                          <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12 }}>
                            <strong>#{tr.step_number} {tr.event_type}</strong>
                            <span style={{ color: "var(--muted)" }}>{tr.latency_ms} ms</span>
                          </div>
                          <pre className="diff" style={{ marginTop: 4, marginBottom: 0 }}>{tr.detail_json}</pre>
                        </div>
                      ))}
                    </>
                  )}

                  {inspectorTab === "audit" && (
                    <>
                      <h4>Immutable Audit Logs ({detail.audit_logs.length})</h4>
                      {detail.audit_logs.map((a) => (
                        <div key={a.id} className="card" style={{ padding: 8 }}>
                          <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12 }}>
                            <strong>{a.action}</strong>
                            <span className={`badge ${a.status === "denied" ? "badge-err" : "badge-ok"}`}>{a.status}</span>
                          </div>
                          <div style={{ fontSize: 11, color: "var(--muted)" }}>
                            Actor: {a.actor_id} ({a.actor_role}) | Resource: {a.resource_type} {a.resource_id || ""}
                          </div>
                        </div>
                      ))}
                    </>
                  )}
                </>
              )}
            </div>
          </section>
        </div>
      )}

      {mainTab === "kb" && (
        <div className="scroll-area" style={{ padding: 20 }}>
          <h2>Organisational Knowledge Base & Continuous Learning</h2>
          {kbEntries.map((k) => (
            <div key={k.id} className="card">
              <div style={{ display: "flex", justifyContent: "space-between" }}>
                <strong>{k.id}: {k.title}</strong>
                <div>
                  <span className="badge">{k.kind}</span>{" "}
                  <span className={`badge ${k.is_active ? "badge-ok" : "badge-err"}`}>
                    {k.is_active ? "Active" : `Superseded by ${k.superseded_by}`}
                  </span>
                </div>
              </div>
              <p style={{ marginBottom: 4 }}>{k.content}</p>
              <div style={{ fontSize: 12, color: "var(--muted)" }}>Source: {k.source}</div>
            </div>
          ))}
        </div>
      )}

      {mainTab === "evals" && (
        <div className="scroll-area" style={{ padding: 20 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 14 }}>
            <h2 style={{ margin: 0 }}>AI Evaluation & Quality Measurement</h2>
            <button className="btn" disabled={busy} onClick={runEvalsNow}>
              {busy ? "Running Suite..." : "Run Evaluation Suite (Admin)"}
            </button>
          </div>
          {evalRuns.length === 0 ? (
            <div className="card">No evaluation runs recorded in DB yet. Click "Run Evaluation Suite (Admin)" (switch role to Admin first) to execute live!</div>
          ) : (
            evalRuns.map((run) => (
              <div key={run.id} className="card">
                <h3>{run.run_id} — {run.passed_cases}/{run.total_cases} Passed</h3>
                <div className="metrics-grid">
                  {Object.entries(run.metrics).map(([k, v]) => (
                    <div key={k} className="metric-box">
                      <div style={{ fontSize: 12, color: "var(--muted)" }}>{k}</div>
                      <div className="metric-val">{String(v)}</div>
                    </div>
                  ))}
                </div>
                {run.results.map((r) => (
                  <div key={r.id} className="card">
                    <div style={{ display: "flex", justifyContent: "space-between" }}>
                      <strong>{r.id}: {r.name}</strong>
                      <span className={`badge ${r.passed ? "badge-ok" : "badge-err"}`}>{r.passed ? "PASS" : "FAIL"}</span>
                    </div>
                    <div style={{ fontSize: 12, color: "var(--muted)" }}>
                      Category: {r.actual_category} | Status: {r.actual_status} | Latency: {r.latency_ms} ms
                    </div>
                  </div>
                ))}
              </div>
            ))
          )}
        </div>
      )}

      {mainTab === "sandbox" && (
        <div className="scroll-area" style={{ padding: 20 }}>
          <h2>Sandbox Collections & Dialer Microservice</h2>
          {sandboxState && (
            <div className="metrics-grid">
              <div className="metric-box">
                <div style={{ fontSize: 12, color: "var(--muted)" }}>Live Buggy Dashboard Total (2026-12-14)</div>
                <div className="metric-val">₹{sandboxState.dash.total_collected.toLocaleString()}</div>
                <div style={{ fontSize: 12, color: "var(--warn)" }}>Count: {sandboxState.dash.payment_count} rows (includes REVERSED/FAILED/test!)</div>
              </div>
              <div className="metric-box">
                <div style={{ fontSize: 12, color: "var(--muted)" }}>Report Export Rows (Masked PII)</div>
                <div className="metric-val">{sandboxState.rep.row_count}</div>
                <div style={{ fontSize: 12, color: "var(--muted)" }}>mask_pii={String(sandboxState.rep.mask_pii)}</div>
              </div>
            </div>
          )}
          <pre className="diff">{JSON.stringify(sandboxState, null, 2)}</pre>
        </div>
      )}
    </div>
  );
}

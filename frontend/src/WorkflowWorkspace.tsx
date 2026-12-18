import { useEffect, useRef, useState } from 'react';
import { api, choice, id, list, object, parseApproval, parsePlan, parseWorkflow, projectPath, text, type Approval, type Plan, type Workflow } from './workflowApi';
import { alreadyDisplayed, subscribeSession, type Activity } from './sessionEvents';
import { Badge, Button, Feedback, Panel } from './ui';

export function WorkflowWorkspace({ project, analysis }: { project: string; analysis: string }) {
  const [sessions, setSessions] = useState<{ id: string; title: string }[]>([]), [selected, select] = useState('');
  const [offset, setOffset] = useState(0), [version, refresh] = useState(0), [error, setError] = useState(''), [loading, setLoading] = useState(true), [busy, setBusy] = useState(false);
  const lock = useRef(false), lifetime = useRef(new AbortController());
  const base = `${projectPath(project)}/sessions`;
  useEffect(() => { const controller = new AbortController(); lifetime.current = controller; return () => controller.abort(); }, []);
  useEffect(() => {
    const controller = new AbortController(); setLoading(true); setError('');
    api(`${base}?offset=${offset}&limit=20`, controller.signal).then(value => {
      const rows = list(value, value => { const row = object(value); if (id(row.project_id) !== project) throw new Error(); return { id: id(row.id), title: text(row.title, 200) }; });
      if (!controller.signal.aborted) setSessions(rows);
    }).catch(() => { if (!controller.signal.aborted) setError('Sessions could not be loaded. Reload before creating another session.'); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [base, project, offset, version]);
  async function create() {
    if (lock.current) return; lock.current = true; setBusy(true); setError('');
    try {
      const row = object(await api(base, lifetime.current.signal, { title: 'Migration review', analysis_id: analysis }));
      if (id(row.project_id) !== project) throw new Error();
      if (!lifetime.current.signal.aborted) { select(id(row.id)); setOffset(0); refresh(v => v + 1); }
    } catch { if (!lifetime.current.signal.aborted) setError('Session creation could not be confirmed. Reload the list before retrying.'); }
    finally { lock.current = false; if (!lifetime.current.signal.aborted) setBusy(false); }
  }
  return <section className="workflow-workspace" aria-label="Migration workflow">
    <Panel><h2>Migration workflow</h2><p>Review a plan, save conversation notes, and explicitly approve an internal migration task.</p>
      <Button onClick={create} disabled={busy || loading || Boolean(error)}>Start review session</Button>{' '}
      <Button variant="secondary" disabled={busy} onClick={() => refresh(v => v + 1)}>Reload sessions</Button>
      {loading && <Feedback>Loading sessions…</Feedback>}{error && <Feedback tone="error">{error}</Feedback>}
      <label htmlFor="review-session">Recent project sessions</label><select id="review-session" value={selected} disabled={busy} onChange={e => select(e.target.value)}><option value="">Choose a session</option>{sessions.map(s => <option key={s.id} value={s.id}>{s.title} · {s.id.slice(0, 8)}</option>)}{selected && !sessions.some(s => s.id === selected) && <option value={selected}>Selected session · {selected.slice(0, 8)}</option>}</select>
      <div className="pagination"><Button variant="quiet" disabled={loading || offset === 0} onClick={() => setOffset(v => v - 20)}>Previous sessions</Button><Button variant="quiet" disabled={loading || sessions.length < 20 || offset >= 100000} onClick={() => setOffset(v => v + 20)}>Next sessions</Button></div>
      {!loading && !sessions.length && <p>No sessions on this page.</p>}
    </Panel>
    {selected && <SessionWorkspace key={`${project}-${analysis}-${selected}`} project={project} analysis={analysis} session={selected} />}
  </section>;
}

type Snapshot = { workflow: Workflow; messages: { id: string; role: string; content: string }[]; tools: { id: string; operation: string; status: string }[]; approval: Approval | null; plan: Plan | null; taskId: string | null };
function SessionWorkspace({ project, analysis, session }: { project: string; analysis: string; session: string }) {
  const base = `${projectPath(project)}/sessions/${encodeURIComponent(session)}`;
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null), [revision, refresh] = useState(0), [loading, setLoading] = useState(true), [busy, setBusy] = useState(false), [blocked, setBlocked] = useState(false), [error, setError] = useState('');
  const [message, setMessage] = useState(''), [messageOffset, setMessageOffset] = useState(0), [activity, setActivity] = useState<Activity[]>([]), [connection, setConnection] = useState('Connecting');
  const [streamVersion, restartStream] = useState(0);
  const latest = useRef<Snapshot | null>(null);
  const lock = useRef(false), lifetime = useRef(new AbortController()), receipts = useRef(new Map<string, string>());
  useEffect(() => { const controller = new AbortController(); lifetime.current = controller; return () => controller.abort(); }, []);
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    const pending: Activity[] = [];
    const unsubscribe = subscribeSession(project, session, event => {
      setActivity(rows => [...rows, event].slice(-50));
      if (timer) clearTimeout(timer);
      // A save already reloads the snapshot. A full batch forces a refresh.
      if (pending.length < 50) pending.push(event);
      timer = setTimeout(() => {
        const saved = latest.current;
        if (!saved || pending.length === 50 || !pending.every(item => alreadyDisplayed(item, session, saved))) {
          refresh(v => v + 1);
        }
        pending.length = 0;
      }, 150);
    }, setConnection);
    return () => { unsubscribe(); if (timer) clearTimeout(timer); };
  }, [project, session, streamVersion]);
  useEffect(() => {
    const controller = new AbortController(); setLoading(true);
    async function load() {
      const [w, m, t, a, plans, savedTask] = await Promise.all([
        api(`${base}/workflow`, controller.signal), api(`${base}/messages?offset=${messageOffset}&limit=100`, controller.signal), api(`${base}/tool-runs?limit=100`, controller.signal), api(`${base}/approval`, controller.signal, undefined, true), api(`${projectPath(project)}/migration-plans?limit=100`, controller.signal), api(`${base}/migration-task`, controller.signal, undefined, true),
      ]);
      const workflow = parseWorkflow(w, project, session);
      if (workflow.analysis_id !== analysis) throw new Error('Open the report belonging to this session, or start a new review session.');
      const approval = a === null ? null : parseApproval(a, project, session);
      const matching = list(plans, value => { const row = object(value); if (id(row.project_id) !== project) throw new Error(); return { id: id(row.id), analysis: id(row.analysis_id) }; }).find(p => p.analysis === analysis);
      const planId = approval?.plan_id ?? matching?.id;
      const plan = planId ? parsePlan(await api(`${projectPath(project)}/migration-plans/${planId}`, controller.signal), project, analysis) : null;
      let taskId = null;
      if (savedTask !== null) { const task = object(object(savedTask).task); if (id(task.project_id) !== project || id(task.session_id) !== session) throw new Error(); taskId = id(task.id); }
      const result: Snapshot = { workflow, approval, plan, taskId, messages: list(m, value => { const row = object(value); return { id: id(row.id), role: choice(row.role, ['user', 'assistant', 'system']), content: text(row.content, 4000) }; }), tools: list(t, value => { const row = object(value); return { id: id(row.id), operation: choice(row.operation, ['search_code', 'search_knowledge', 'gather_demo_evidence']), status: choice(row.status, ['ok', 'rejected', 'unavailable']) }; }) };
      if (!controller.signal.aborted) {
        latest.current = result;
        setSnapshot(result);
      }
    }
    load().catch(cause => { if (!controller.signal.aborted) { setError(cause instanceof Error ? cause.message : 'Could not load workflow.'); setBlocked(true); } }).finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [project, analysis, session, base, revision, messageOffset]);
  async function perform(path: string, body: Record<string, unknown>, receipt = false): Promise<boolean> {
    if (lock.current) return false;
    lock.current = true; setBusy(true); setError('');
    const key = JSON.stringify([path, body]);
    if (receipt) { if (!receipts.current.has(key)) receipts.current.set(key, crypto.randomUUID()); body = { ...body, request_id: receipts.current.get(key) }; }
    try {
      await api(path, lifetime.current.signal, body);
      if (receipt) receipts.current.delete(key);
      if (!lifetime.current.signal.aborted) { setLoading(true); refresh(v => v + 1); }
      return !lifetime.current.signal.aborted;
    } catch (cause) { if (!lifetime.current.signal.aborted) { setError(cause instanceof Error ? cause.message : 'Request could not be confirmed. Reload before retrying.'); setBlocked(true); } return false; }
    finally { lock.current = false; if (!lifetime.current.signal.aborted) setBusy(false); }
  }
  const disabled = busy || loading || blocked;
  return <div className="stack">
    <Panel><div className="panel-heading"><h3>Review session</h3><Badge>{snapshot?.workflow.status.replaceAll('_', ' ') ?? 'Loading'}</Badge><Button variant="secondary" disabled={busy} onClick={() => { setLoading(true); setBlocked(false); setError(''); setActivity([]); restartStream(v => v + 1); refresh(v => v + 1); }}>Reload workflow</Button></div><p role="status">Live updates: {connection}</p>{loading && <Feedback>Refreshing saved workflow…</Feedback>}{error && <Feedback tone="error">{error}</Feedback>}</Panel>
    {snapshot && <>
      <Panel aria-label="Conversation"><h3>Conversation</h3>{snapshot.messages.length ? <ol className="conversation">{snapshot.messages.map(m => <li key={m.id}><strong>{m.role}</strong><p>{m.content}</p></li>)}</ol> : <p>No messages on this page.</p>}
        <div className="pagination"><Button variant="quiet" disabled={disabled || messageOffset === 0} onClick={() => setMessageOffset(v => v - 100)}>Earlier messages</Button><Button variant="quiet" disabled={disabled || snapshot.messages.length < 100} onClick={() => setMessageOffset(v => v + 100)}>Later messages</Button></div>
        <form onSubmit={async event => { event.preventDefault(); if (disabled || !message.trim()) return; if (await perform(`${base}/messages`, { content: message.trim() }, true)) setMessage(''); }}><label htmlFor="session-message">Message</label><textarea id="session-message" value={message} maxLength={4000} onChange={e => setMessage(e.target.value)} /><Button type="submit" disabled={disabled || !message.trim()}>Save message</Button></form><p className="field-hint">Messages are saved notes. They do not approve actions or generate automatic assistant replies.</p>
      </Panel>
      <Panel aria-label="Migration plan"><h3>Migration plan</h3>{snapshot.plan ? <PlanCard plan={snapshot.plan} /> : <p>No plan found in the 100 most recent project plans.</p>}
        {!snapshot.approval && snapshot.workflow.status === 'running' && <><Button disabled={disabled} onClick={() => perform(`${projectPath(project)}/migration-plans`, { analysis_id: analysis })}>{snapshot.plan ? 'Generate another plan' : 'Generate migration plan'}</Button>{' '}{snapshot.plan && <Button disabled={disabled} onClick={() => perform(`${base}/approval`, { plan_id: snapshot.plan!.id, expected_revision: snapshot.workflow.revision })}>Prepare task proposal</Button>}</>}
      </Panel>
      {snapshot.approval && <ApprovalCard key={`${snapshot.approval.digest}-${snapshot.approval.status}-${snapshot.approval.workflow.revision}`} approval={snapshot.approval} disabled={disabled} taskId={snapshot.taskId} onDecision={decision => perform(`${base}/approval/decision`, { decision, digest: snapshot.approval!.digest, expected_revision: snapshot.approval!.workflow.revision }, true)} onExecute={() => perform(`${base}/migration-task`, { digest: snapshot.approval!.digest, expected_revision: snapshot.approval!.workflow.revision })} />}
      <Panel aria-label="Tool activity"><h3>Tool activity</h3>{snapshot.tools.length ? <ul>{snapshot.tools.map(t => <li key={t.id}>{t.operation} · {t.status}</li>)}</ul> : <p>No saved tool attempts.</p>}</Panel>
    </>}
    <Panel aria-label="Live activity"><h3>Live activity</h3>
      <p className="field-hint">Latest 50 validated notifications. Saved cards show current state.</p>
      {activity.length ? <ol>{activity.map(e => <li key={e.sequence}>
        {e.label}
        {e.traceId && <details>
          <summary>Trace ID for event {e.sequence}</summary>
          <code dir="ltr" style={{ overflowWrap: 'anywhere' }}>{e.traceId}</code>
        </details>}
      </li>)}</ol> : <p>No new events.</p>}
    </Panel>
  </div>;
}

export function PlanCard({ plan }: { plan: Plan }) {
  return <><Badge tone="warning">Offline plan · Needs review</Badge><ol>{plan.steps.map((step, i) => <li key={i}><p>{step.instruction}</p><small>Sources: {step.source_ids.join(', ')}</small></li>)}</ol><h4>Test checklist</h4><ul>{plan.tests.map((step, i) => <li key={i}>{step.instruction}</li>)}</ul><h4>Open questions</h4><ul>{plan.questions.map((q, i) => <li key={i}>{q}</li>)}</ul><h4>Evidence gaps</h4><ul>{plan.gaps.map((gap, i) => <li key={i}>{gap.replaceAll('_', ' ')}</li>)}</ul></>;
}

export function ApprovalCard({ approval, disabled, taskId, onDecision, onExecute }: { approval: Approval; disabled: boolean; taskId: string | null; onDecision: (decision: 'approve' | 'reject') => Promise<unknown>; onExecute: () => Promise<unknown> }) {
  const [reviewed, setReviewed] = useState(false), [acting, setActing] = useState(false), [now, setNow] = useState(Date.now());
  const lock = useRef(false);
  useEffect(() => setReviewed(false), [approval.digest, approval.workflow.revision]);
  useEffect(() => { const timer = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(timer); }, []);
  async function act(action: () => Promise<unknown>) { if (lock.current) return; lock.current = true; setActing(true); try { await action(); } finally { lock.current = false; setActing(false); } }
  const expired = now >= approval.expires;
  const unavailable = disabled || acting || expired || approval.workflow.status !== 'waiting_for_approval';
  return <Panel aria-label="Task approval"><div className="panel-heading"><h3>Task approval</h3><Badge tone={approval.status === 'approved' ? 'success' : approval.status === 'rejected' ? 'danger' : 'warning'}>{approval.status}</Badge></div>
    <h4>{approval.task.title}</h4><p className="proposal-text">{approval.task.description}</p><p>Sources: {approval.task.source_ids.join(', ')}</p><p>Approving principal: {approval.principal}</p><p>Expires: {new Date(approval.expires).toLocaleString()}</p><details><summary>Exact proposal identity</summary><p>Plan: <code>{approval.plan_id}</code></p><p>Digest: <code>{approval.digest}</code></p><p>Revision: {approval.workflow.revision}</p><p>Action: create internal migration task</p></details>
    {expired && !approval.consumed && <Feedback>This proposal has expired. Start a new session for a new proposal.</Feedback>}
    {approval.status === 'pending' && <><label><input type="checkbox" checked={reviewed} disabled={unavailable} onChange={e => setReviewed(e.target.checked)} /> I reviewed this exact task proposal.</label><Button disabled={unavailable || !reviewed} onClick={() => act(() => onDecision('approve'))}>Approve proposal</Button>{' '}<Button variant="secondary" disabled={unavailable} onClick={() => act(() => onDecision('reject'))}>Reject proposal</Button></>}
    {approval.status === 'approved' && !approval.consumed && <><p>Approved. No task has been created yet.</p><Button disabled={unavailable} onClick={() => act(onExecute)}>Create approved internal task</Button></>}
    {approval.status === 'rejected' && <p>Rejected. No task will be created from this proposal.</p>}
    {approval.consumed && <Feedback tone="success">Internal task saved{taskId ? `: ${taskId}` : '.'}</Feedback>}
  </Panel>;
}

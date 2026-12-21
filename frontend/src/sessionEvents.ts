import { choice, id, integer, list, object, states, text } from './workflowApi';

export const kinds = ['message', 'plan', 'source', 'tool', 'report', 'approval', 'workflow', 'task', 'error'] as const;
export type Activity = {
  kind: typeof kinds[number]; sequence: number; label: string; resourceId: string;
  status?: string; revision?: number; consumed?: boolean; traceId?: string;
};
export function alreadyDisplayed(event: Activity, session: string, saved: {
  messages: { id: string }[];
  workflow: { status: string; revision: number };
  approval: { status: string; consumed: boolean } | null;
}) {
  if (event.kind === 'message') return saved.messages.some(row => row.id === event.resourceId);
  if (event.resourceId !== session) return false;
  if (event.kind === 'workflow') {
    return event.revision === saved.workflow.revision && event.status === saved.workflow.status;
  }
  return event.kind === 'approval' && saved.approval !== null &&
    saved.approval.status === event.status && saved.approval.consumed === event.consumed;
}
export function parseEvent(raw: string, kind: string, cursor: string, project: string, session: string): Activity {
  if (raw.length > 16384) throw new Error('Event too large');
  const row = object(JSON.parse(raw)), data = object(row.data);
  if (id(row.project_id) !== project || id(row.session_id) !== session) throw new Error('Wrong event scope');
  if (row.analysis_id !== null) id(row.analysis_id);
  if (!Number.isFinite(Date.parse(text(row.created_at)))) throw new Error('Invalid event time');
  const sequence = integer(row.sequence);
  if (sequence === 0 || cursor !== `${project}:session.${session}:${sequence}`) throw new Error('Invalid cursor');
  const type = choice(data.kind, kinds), resourceId = id(data.resource_id);
  if (type !== kind) throw new Error('Mismatched event type');
  let label: string = type;
  const keys: Record<typeof type, string[]> = { message: ['sequence'], plan: ['category'], source: ['source_ids'], tool: ['operation', 'status'], report: [], approval: ['status', 'consumed'], workflow: ['status', 'revision'], task: [], error: ['code'] };
  if (Object.keys(data).some(key => !['kind', 'resource_id', ...keys[type]].includes(key))) throw new Error('Unexpected event field');
  switch (type) {
    case 'message': integer(data.sequence); label = 'Message saved'; break;
    case 'plan': label = `${choice(data.category, ['migration', 'clarification'])} plan updated`; break;
    case 'source': list(data.source_ids, v => text(v, 128), 20); label = 'Source references saved'; break;
    case 'tool': label = `${choice(data.operation, ['search_code', 'search_knowledge', 'gather_demo_evidence'])}: ${choice(data.status, ['ok', 'rejected', 'unavailable'])}`; break;
    case 'approval': if (typeof data.consumed !== 'boolean') throw new Error('Invalid approval event'); label = `Approval ${choice(data.status, ['pending', 'approved', 'rejected', 'expired'])}`; break;
    case 'workflow': integer(data.revision); label = `Workflow ${choice(data.status, states).replaceAll('_', ' ')}`; break;
    case 'error': choice(data.code, ['workflow_failed']); label = 'Workflow ended with a failure or cancellation'; break;
    case 'report': label = 'Impact report saved'; break;
    case 'task': label = 'Internal migration task saved'; break;
  }
  const event: Activity = { kind: type, sequence, label, resourceId };
  if (typeof row.trace_id === 'string' && /^(?!0{32}$)[0-9a-f]{32}$/.test(row.trace_id)) {
    event.traceId = row.trace_id;
  }
  if (type === 'workflow') return { ...event, status: text(data.status), revision: integer(data.revision) };
  if (type === 'approval') return { ...event, status: text(data.status), consumed: data.consumed === true };
  return event;
}

export function subscribeSession(project: string, session: string, onEvent: (event: Activity) => void, onStatus: (status: string) => void) {
  let source: EventSource | undefined, timer: ReturnType<typeof setTimeout> | undefined, closed = false, cursor = '', last = 0;
  const stopSource = () => source?.close();
  const reconnect = () => { if (closed) return; stopSource(); if (timer) clearTimeout(timer); onStatus('Reconnecting'); timer = setTimeout(connect, 1000); };
  const invalid = () => { closed = true; stopSource(); if (timer) clearTimeout(timer); onStatus('Invalid event received. Reload to reconnect.'); };
  function connect() {
    if (closed) return;
    onStatus('Connecting');
    source = new EventSource(`/api/projects/${encodeURIComponent(project)}/sessions/${encodeURIComponent(session)}/events${cursor ? `?after=${encodeURIComponent(cursor)}` : ''}`);
    const current = source;
    source.onopen = () => { if (!closed && source === current) onStatus('Live'); };
    for (const kind of kinds) source.addEventListener(kind, event => {
      if (closed || source !== current) return;
      if (!(event instanceof MessageEvent)) { if (kind === 'error') reconnect(); return; }
      try {
        const parsed = parseEvent(event.data, kind, event.lastEventId, project, session);
        if (parsed.sequence <= last) return;
        last = parsed.sequence; cursor = event.lastEventId; onEvent(parsed);
      } catch { invalid(); }
    });
    source.addEventListener('stream_end', event => {
      if (closed || source !== current) return;
      try {
        const reason = choice(object(JSON.parse((event as MessageEvent).data)).reason, ['terminal', 'reconnect']);
        if (reason === 'terminal') { closed = true; stopSource(); onStatus('Finished'); } else reconnect();
      } catch { invalid(); }
    });
    source.addEventListener('transport_error', event => {
      if (closed || source !== current) return;
      try { choice(object(JSON.parse((event as MessageEvent).data)).code, ['stream_unavailable']); reconnect(); } catch { invalid(); }
    });
  }
  if (typeof EventSource === 'undefined') { onStatus('Live updates unavailable. Use Reload workflow.'); } else connect();
  return () => { closed = true; stopSource(); if (timer) clearTimeout(timer); };
}

export function object(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('Invalid response');
  return value as Record<string, unknown>;
}
export function text(value: unknown, max = 16000): string {
  if (typeof value !== 'string' || value.length > max) throw new Error('Invalid text');
  return value;
}
export function id(value: unknown): string {
  const result = text(value, 36);
  if (!/^[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(result)) throw new Error('Invalid ID');
  return result;
}
export function integer(value: unknown): number {
  if (!Number.isSafeInteger(value) || (value as number) < 0) throw new Error('Invalid integer');
  return value as number;
}
export function choice<const T extends readonly string[]>(value: unknown, values: T): T[number] {
  if (typeof value !== 'string' || !values.includes(value)) throw new Error('Unknown value');
  return value as T[number];
}
export function list<T>(value: unknown, parse: (item: unknown) => T, max = 100): T[] {
  if (!Array.isArray(value) || value.length > max) throw new Error('Invalid list');
  return value.map(parse);
}
export const states = ['running', 'waiting_for_user', 'waiting_for_approval', 'completed', 'failed'] as const;
export function parseWorkflow(value: unknown, project: string, session: string) {
  const row = object(value);
  if (id(row.project_id) !== project || id(row.session_id) !== session) throw new Error('Wrong workflow');
  return { status: choice(row.status, states), revision: integer(row.revision), analysis_id: row.analysis_id === null ? null : id(row.analysis_id), reason: text(row.reason) };
}
export type Workflow = ReturnType<typeof parseWorkflow>;
export function parseTask(value: unknown) {
  const row = object(value);
  if (Object.keys(row).some(key => !['title', 'description', 'source_ids'].includes(key))) throw new Error('Unknown task field');
  return { title: text(row.title, 200), description: text(row.description, 2000), source_ids: list(row.source_ids, v => text(v, 128), 20) };
}
export function parsePlan(value: unknown, project: string, analysis: string) {
  const row = object(value), plan = object(row.plan);
  if (id(row.project_id) !== project || id(row.analysis_id) !== analysis || plan.schema_version !== 1 || plan.status !== 'needs_review' || plan.provider !== 'offline') throw new Error('Wrong plan');
  const step = (value: unknown) => { const s = object(value); return { order: integer(s.order), instruction: text(s.instruction), source_ids: list(s.source_ids, v => text(v, 128), 20) }; };
  return { id: id(row.id), steps: list(plan.steps, step, 20), tests: list(plan.test_checklist, step, 20), questions: list(plan.open_questions, v => text(v)), gaps: list(plan.evidence_gaps, v => text(v)), task: parseTask(plan.proposed_task) };
}
export type Plan = ReturnType<typeof parsePlan>;
export function parseApproval(value: unknown, project: string, session: string) {
  const envelope = object(value), row = object(envelope.approval), payload = object(row.payload);
  if (Object.keys(payload).some(key => !['version', 'operation', 'project_id', 'session_id', 'plan_id', 'principal', 'task'].includes(key))) throw new Error('Unknown proposal field');
  if (id(row.project_id) !== project || id(row.session_id) !== session || id(payload.project_id) !== project || id(payload.session_id) !== session || payload.operation !== 'create_migration_task' || payload.version !== 1 || id(payload.plan_id) !== id(row.plan_id) || text(payload.principal) !== text(row.principal)) throw new Error('Wrong proposal');
  const digest = text(row.digest, 64);
  if (!/^[a-f0-9]{64}$/.test(digest)) throw new Error('Invalid digest');
  const expires = Date.parse(text(row.expires_at));
  if (!Number.isFinite(expires)) throw new Error('Invalid expiry');
  if (row.consumed_at !== null && !Number.isFinite(Date.parse(text(row.consumed_at)))) throw new Error('Invalid consumption');
  return { digest, plan_id: id(row.plan_id), principal: text(row.principal), status: choice(row.status, ['pending', 'approved', 'rejected', 'expired'] as const), expires, consumed: row.consumed_at !== null, task: parseTask(payload.task), workflow: parseWorkflow(envelope.workflow, project, session) };
}
export type Approval = ReturnType<typeof parseApproval>;
export class WorkflowError extends Error {
  constructor(readonly status: number) { super(status === 409 ? 'The workflow changed or the proposal expired. Reload and review it before deciding again.' : 'The request could not be confirmed. Reload saved state before retrying.'); }
}
export async function api(path: string, signal: AbortSignal, body?: unknown, optional = false): Promise<unknown> {
  const response = await fetch(path, { signal: AbortSignal.any([signal, AbortSignal.timeout(15000)]), ...(body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }) });
  if (optional && response.status === 404) return null;
  if (!response.ok) throw new WorkflowError(response.status);
  return response.json();
}
export const projectPath = (project: string) => `/api/projects/${encodeURIComponent(project)}`;

// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import { act, cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ApprovalCard, PlanCard, WorkflowWorkspace } from './WorkflowWorkspace';
import { parseApproval, type Approval, type Plan } from './workflowApi';

const p = '11111111-1111-4111-8111-111111111111', s = '22222222-2222-4222-8222-222222222222', a = '33333333-3333-4333-8333-333333333333', planId = '44444444-4444-4444-8444-444444444444';
const markup = '<img src=x onerror=alert(1)>';
const task = { title: 'Review migration', description: markup, source_ids: ['change-1'] };
const approval: Approval = { digest: 'a'.repeat(64), plan_id: planId, principal: 'local-operator', status: 'pending', expires: Date.now() + 3600000, consumed: false, task, workflow: { revision: 1, status: 'waiting_for_approval', analysis_id: a, reason: 'Review' } };
const plan: Plan = { id: planId, steps: [{ order: 1, instruction: markup, source_ids: ['change-1'] }], tests: [{ order: 1, instruction: 'Test candidate', source_ids: ['change-1'] }], questions: ['What is in scope?'], gaps: ['missing_evidence'], task };
const rawPlan = { id: planId, project_id: p, analysis_id: a, plan: { schema_version: 1, status: 'needs_review', provider: 'offline', steps: plan.steps, test_checklist: plan.tests, open_questions: plan.questions, evidence_gaps: plan.gaps, proposed_task: task } };
function rawApproval(status = 'pending', revision = 1) { return { approval: { session_id: s, project_id: p, plan_id: planId, principal: 'local-operator', payload: { version: 1, operation: 'create_migration_task', project_id: p, session_id: s, plan_id: planId, principal: 'local-operator', task }, digest: approval.digest, status, expires_at: new Date(approval.expires).toISOString(), consumed_at: null }, workflow: { ...approval.workflow, project_id: p, session_id: s, revision } }; }
const json = (value: unknown, status = 200) => new Response(JSON.stringify(value), { status });
afterEach(() => { cleanup(); vi.useRealTimers(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });
it('keeps plan generation available for an already loaded message but refreshes unseen messages', async () => {
  const user = userEvent.setup();
  const stream = new EventTarget();
  vi.stubGlobal('EventSource', class {
    addEventListener = stream.addEventListener.bind(stream);
    close() {}
  });
  let reads = 0;
  vi.stubGlobal('fetch', async (url: string) => {
    if (url.endsWith('/workflow')) {
      reads++;
      return json({ ...rawApproval().workflow, status: 'running' });
    }
    if (url.endsWith('/approval') || url.endsWith('/migration-task')) return json({}, 404);
    if (url.includes('/messages?')) return json([{ id: a, role: 'user', content: 'saved' }]);
    if (url.includes('/tool-runs?') || url.includes('/migration-plans?')) return json([]);
    return json([{ id: s, project_id: p, title: 'Review session' }]);
  });
  render(<WorkflowWorkspace project={p} analysis={a} />);
  await screen.findByRole('option', { name: /Review session/ });
  await user.selectOptions(screen.getByLabelText('Recent project sessions'), s);
  const generate = await screen.findByRole('button', { name: 'Generate migration plan' }) as HTMLButtonElement;
  const before = reads;
  vi.useFakeTimers();
  async function notify(sequence: number, resource: string) {
    await act(async () => {
      stream.dispatchEvent(new MessageEvent('message', {
          data: JSON.stringify({ project_id: p, session_id: s, analysis_id: a, sequence, trace_id: 'b'.repeat(32),
          created_at: new Date().toISOString(), data: { kind: 'message', resource_id: resource, sequence } }),
        lastEventId: `${p}:session.${s}:${sequence}`,
      }));
      await vi.advanceTimersByTimeAsync(151);
    });
  }
  await notify(1, a);
  expect(screen.getByText('Trace ID for event 1')).toBeTruthy();
  expect(screen.getByText('b'.repeat(32)).closest('details')?.open).toBe(false);
  expect(reads).toBe(before);
  expect(generate.disabled).toBe(false);
  await notify(2, planId);
  expect(reads).toBe(before + 1);
});
it('escapes plan/proposal markup and requires explicit review before approval', async () => {
  const user = userEvent.setup(), decide = vi.fn(async () => {});
  render(<><PlanCard plan={plan} /><ApprovalCard approval={approval} disabled={false} taskId={null} onDecision={decide} onExecute={vi.fn()} /></>);
  expect(document.querySelector('img')).toBeNull(); expect(screen.getAllByText(markup)).toHaveLength(2);
  expect((screen.getByRole('button', { name: 'Approve proposal' }) as HTMLButtonElement).disabled).toBe(true);
  await user.click(screen.getByRole('checkbox')); await user.click(screen.getByRole('button', { name: 'Approve proposal' }));
  expect(decide).toHaveBeenCalledExactlyOnceWith('approve');
});
it('blocks double clicks and shows approved, rejected and consumed states', async () => {
  const user = userEvent.setup(); let finish!: () => void;
  const decide = vi.fn(() => new Promise<void>(resolve => { finish = resolve; }));
  const view = render(<ApprovalCard approval={approval} disabled={false} taskId={null} onDecision={decide} onExecute={vi.fn()} />);
  await user.click(screen.getByRole('checkbox')); await user.dblClick(screen.getByRole('button', { name: 'Approve proposal' }));
  expect(decide).toHaveBeenCalledTimes(1); await act(async () => finish());
  view.rerender(<ApprovalCard approval={{ ...approval, status: 'approved' }} disabled={false} taskId={null} onDecision={decide} onExecute={vi.fn()} />);
  expect(screen.getByRole('button', { name: 'Create approved internal task' })).toBeTruthy();
  view.rerender(<ApprovalCard approval={{ ...approval, status: 'rejected' }} disabled={false} taskId={null} onDecision={decide} onExecute={vi.fn()} />);
  expect(screen.queryByRole('button', { name: 'Approve proposal' })).toBeNull(); expect(screen.getByText(/No task will be created/)).toBeTruthy();
  view.rerender(<ApprovalCard approval={{ ...approval, status: 'approved', consumed: true }} disabled={false} taskId={s} onDecision={decide} onExecute={vi.fn()} />);
  expect(screen.getByText(`Internal task saved: ${s}`)).toBeTruthy();
});
it('disables expired proposals and rejects unexpected proposal actions or fields', () => {
  render(<ApprovalCard approval={{ ...approval, expires: 0 }} disabled={false} taskId={null} onDecision={vi.fn()} onExecute={vi.fn()} />);
  expect((screen.getByRole('button', { name: 'Reject proposal' }) as HTMLButtonElement).disabled).toBe(true);
  const raw = rawApproval(); raw.approval.payload.operation = 'execute_command';
  expect(() => parseApproval(raw, p, s)).toThrow();
  expect(() => parseApproval({ ...rawApproval(), approval: { ...rawApproval().approval, payload: { ...rawApproval().approval.payload, command: 'x' } } }, p, s)).toThrow();
});
it('posts the displayed digest/revision and blocks stale approval until explicit reload', async () => {
  const user = userEvent.setup(); let status = 'pending', revision = 1;
  const fetch = vi.fn(async (url: unknown, init?: RequestInit) => {
    const path = String(url);
    if (init?.method === 'POST') return json({}, 409);
    if (path.includes('/migration-task')) return json({}, 404);
    if (path.endsWith('/approval')) return json(rawApproval(status, revision));
    if (path.endsWith('/workflow')) return json(rawApproval(status, revision).workflow);
    if (path.includes('/messages?')) return json([{ id: a, role: 'user', content: markup }]);
    if (path.includes('/tool-runs?')) return json([{ id: a, operation: 'search_code', status: 'ok' }]);
    if (path.includes('/migration-plans?')) return json([rawPlan]);
    if (path.endsWith(`/migration-plans/${planId}`)) return json(rawPlan);
    return json([{ id: s, project_id: p, title: 'Review session' }]);
  }); vi.stubGlobal('fetch', fetch); vi.stubGlobal('EventSource', undefined);
  render(<WorkflowWorkspace project={p} analysis={a} />);
  await screen.findByRole('option', { name: /Review session/ }); await user.selectOptions(screen.getByLabelText('Recent project sessions'), s);
  await screen.findByRole('heading', { name: 'Task approval' });
  expect(document.querySelector('img')).toBeNull();
  await user.click(screen.getByRole('checkbox')); await user.click(screen.getByRole('button', { name: 'Approve proposal' }));
  await screen.findByRole('alert');
  const posted = fetch.mock.calls.find(([, init]) => init?.method === 'POST')!;
  expect(JSON.parse(String(posted[1]?.body))).toMatchObject({ digest: approval.digest, expected_revision: 1, decision: 'approve' });
  expect((screen.getByRole('button', { name: 'Approve proposal' }) as HTMLButtonElement).disabled).toBe(true);
  status = 'approved'; revision = 2;
  await user.click(screen.getByRole('button', { name: 'Reload workflow' }));
  await waitFor(() => expect(screen.getByRole('button', { name: 'Create approved internal task' })).toBeTruthy());
  expect(fetch.mock.calls.filter(([, init]) => init?.method === 'POST')).toHaveLength(1);
});

it('rejects by keyboard only after the workflow refresh finishes', async () => {
  const user = userEvent.setup();
  const decide = vi.fn(async () => {});
  const execute = vi.fn();
  const card = (disabled: boolean) => (
    <ApprovalCard approval={approval} disabled={disabled} taskId={null} onDecision={decide} onExecute={execute} />
  );
  const view = render(card(true));
  const reject = screen.getByRole('button', { name: 'Reject proposal' });
  reject.focus();
  await user.keyboard('{Enter}');
  expect(decide).not.toHaveBeenCalled();
  view.rerender(card(false));
  reject.focus();
  expect(document.activeElement).toBe(reject);
  await user.keyboard('{Enter}');
  expect(decide).toHaveBeenCalledTimes(1);
  expect(decide).toHaveBeenCalledWith('reject');
  expect(execute).not.toHaveBeenCalled();
});

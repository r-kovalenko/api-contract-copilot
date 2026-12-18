// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import { alreadyDisplayed, parseEvent, subscribeSession } from './sessionEvents';

const project = '11111111-1111-4111-8111-111111111111', session = '22222222-2222-4222-8222-222222222222';
const cursor = (n: number) => `${project}:session.${session}:${n}`;
it('skips matching approval and workflow updates but refreshes changes and unrelated resources', () => {
  const saved = { messages: [], approval: { status: 'approved', consumed: false },
    workflow: { status: 'waiting_for_approval', revision: 3 } };
  const parse = (kind: string, fields: object) => parseEvent(JSON.stringify({
    ...JSON.parse(payload()), data: { kind, resource_id: session, ...fields },
  }), kind, cursor(1), project, session);
  const approval = parse('approval', saved.approval);
  const workflow = parse('workflow', saved.workflow);
  expect(alreadyDisplayed(approval, session, saved)).toBe(true);
  expect(alreadyDisplayed(workflow, session, saved)).toBe(true);
  expect(alreadyDisplayed({ ...approval, consumed: true }, session, saved)).toBe(false);
  expect(alreadyDisplayed({ ...approval, status: 'pending' }, session, saved)).toBe(false);
  expect(alreadyDisplayed({ ...workflow, revision: 4 }, session, saved)).toBe(false);
  expect(alreadyDisplayed(workflow, project, saved)).toBe(false);
  expect(alreadyDisplayed(parse('task', {}), session, saved)).toBe(false);
});
const payload = (sequence = 1) => JSON.stringify({ project_id: project, session_id: session, analysis_id: null, sequence, created_at: '2026-01-01T00:00:00Z', data: { kind: 'message', resource_id: session, sequence } });
it.each([null, 12, '0'.repeat(32), 'private', '<img src=x>'])('ignores malformed trace metadata (%s)', trace_id => {
  const raw = JSON.stringify({ ...JSON.parse(payload()), trace_id });
  const event = parseEvent(raw, 'message', cursor(1), project, session);
  expect(event.traceId).toBeUndefined();
  expect(event.label).toBe('Message saved');
});
class Source extends EventTarget {
  static instances: Source[] = [];
  onopen: (() => void) | null = null;
  close = vi.fn();
  constructor(readonly url: string) { super(); Source.instances.push(this); }
  emit(type: string, data: string, lastEventId = '') { this.dispatchEvent(new MessageEvent(type, { data, lastEventId })); }
}
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); Source.instances = []; });
it('deduplicates replay, reconnects with the latest cursor and closes terminal streams', () => {
  vi.useFakeTimers(); vi.stubGlobal('EventSource', Source);
  const receive = vi.fn(), status = vi.fn();
  const stop = subscribeSession(project, session, receive, status);
  const first = Source.instances[0]; first.onopen?.();
  first.emit('message', payload(), cursor(1)); first.emit('message', payload(), cursor(1));
  expect(receive).toHaveBeenCalledTimes(1);
  first.emit('stream_end', JSON.stringify({ reason: 'reconnect' }));
  expect(first.close).toHaveBeenCalled();
  vi.advanceTimersByTime(1000);
  const second = Source.instances[1];
  expect(second.url).toContain(`after=${encodeURIComponent(cursor(1))}`);
  first.emit('message', payload(9), cursor(9));
  second.emit('message', payload(), cursor(1)); second.emit('message', payload(2), cursor(2));
  expect(receive).toHaveBeenCalledTimes(2);
  second.emit('stream_end', JSON.stringify({ reason: 'terminal' }));
  expect(status).toHaveBeenLastCalledWith('Finished');
  vi.advanceTimersByTime(5000); expect(Source.instances).toHaveLength(2); stop();
});
it('rejects malformed, mismatched and unknown event data without executing markup', () => {
  const unknown = JSON.parse(payload()); unknown.data.kind = '<script>alert(1)</script>';
  expect(() => parseEvent(JSON.stringify(unknown), 'message', cursor(1), project, session)).toThrow();
  expect(() => parseEvent(payload(), 'tool', cursor(1), project, session)).toThrow();
  expect(() => parseEvent(payload(), 'message', cursor(2), project, session)).toThrow();
  expect(() => parseEvent('{', 'message', cursor(1), project, session)).toThrow();
  vi.stubGlobal('EventSource', Source); const receive = vi.fn(), status = vi.fn();
  const stop = subscribeSession(project, session, receive, status);
  Source.instances[0].emit('message', '{', cursor(1));
  expect(receive).not.toHaveBeenCalled(); expect(status).toHaveBeenLastCalledWith('Invalid event received. Reload to reconnect.');
  expect(Source.instances[0].close).toHaveBeenCalled(); stop();
});
it('reconnects after network failure and cancels scheduled work on unmount', () => {
  vi.useFakeTimers(); vi.stubGlobal('EventSource', Source);
  const stop = subscribeSession(project, session, vi.fn(), vi.fn());
  Source.instances[0].dispatchEvent(new Event('error'));
  vi.advanceTimersByTime(1000); expect(Source.instances).toHaveLength(2);
  Source.instances[1].emit('transport_error', '{"code":"stream_unavailable"}');
  stop(); vi.advanceTimersByTime(1000); expect(Source.instances).toHaveLength(2);
});

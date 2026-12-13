import { randomUUID } from 'node:crypto';
import {
  CancelTaskRequest,
  GetTaskRequest,
  Part,
  Role,
  SendMessageConfiguration,
  SendMessageRequest,
  TaskState,
  type StreamResponse,
} from '@a2a-js/sdk';
import { ClientFactory, JsonRpcTransportFactory, RestTransportFactory } from '@a2a-js/sdk/client';
import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest';
import {
  Agent,
  Artifact,
  DataPart,
  FilePart,
  InMemoryTaskStore,
  callRemoteSkill,
  streamRemoteSkill,
  textPart,
  type AgentRuntime,
} from '../src/index.js';

function request(skill: string, params: Record<string, unknown> = {}, extra: unknown[] = [], taskId?: string) {
  return SendMessageRequest.fromJSON({
    message: {
      messageId: randomUUID(),
      role: 'ROLE_USER',
      parts: [{ text: JSON.stringify({ skill, params }) }, ...extra],
      taskId,
    },
  });
}

const file = new FilePart({ name: 'hi.txt', data: 'hi', mimeType: 'text/plain' });
const data = new DataPart({ count: 2 });
const report = new Artifact({ name: 'report', description: 'Analysis', metadata: { version: 2 } })
  .addText('hello')
  .addData(data.data)
  .addFile(file);
const options = () => ({ signal: AbortSignal.timeout(4000) });
const completed = vi.fn();
const inspected = vi.fn();
const mirror = new InMemoryTaskStore();
let runtime: AgentRuntime;

beforeAll(async () => {
  const agent = new Agent({
    name: 'Protocol',
    description: 'Task and part interoperability',
    limits: { maxOutputBytes: 512 },
    taskStore: mirror,
  });
  agent.onComplete(completed);
  agent.skill('missing', async () => null);
  agent.skill('nothing', async () => undefined);
  agent.skill('namedContext', { taskContext: 'job' }, async ({ job }) => job.taskId);
  agent.skill('stream', { taskContext: true, streaming: true }, async function* ({ task, action }) {
    const context = task;
    yield 'step';
    if (action === 'implicit') return;
    if (action === 'wait') {
      await new Promise<void>((resolve) => context.signal.addEventListener('abort', () => resolve(), { once: true }));
    }
    if (action === 'throw') throw new Error('stream error');
    if (action === 'fail') await context.fail('failed');
    if (action === 'pause') await context.update('input-required', 'continue?');
    if (action === 'cancel') await context.update('canceled', 'stopped');
    if (action === 'complete') await context.complete('finished');
    yield 'late';
  });
  agent.skill('ask', { taskContext: true }, async ({ task, answer }) => {
    if (answer === 'yes') return 'done';
    await task.update('input-required', 'continue?');
  });
  agent.skill('once', { task: true }, async () => 'done');
  agent.skill('text', async () => textPart('typed text'));
  agent.skill('file', async () => file);
  agent.skill('data', async () => data);
  agent.skill('echoData', { parts: { data: 'payload' } }, async ({ payload }) => payload);
  agent.skill('message', async () => report);
  agent.skill('task', { task: true }, async () => report);
  agent.skill('chunks', { streaming: true }, async function* () {
    yield file;
    yield data;
  });
  agent.skill('inspect', { parts: { file: 'doc', data: 'meta' } }, async ({ doc, meta }) => {
    inspected();
    return { uri: doc.uri, content: doc.isBytes ? await doc.readText() : undefined, count: meta.data.count };
  });
  agent.skill('ordinary', async ({ doc }) => doc);
  agent.skill('large', { task: true }, async () => new FilePart({ name: 'big', data: 'x'.repeat(1024) }));
  runtime = await agent.start({ host: '127.0.0.1', port: 0 });
});

afterAll(async () => runtime?.stop());

describe.each([
  ['JSON-RPC', JsonRpcTransportFactory],
  ['HTTP+JSON', RestTransportFactory],
] as const)('official client via %s', (_name, Factory) => {
  let client: Awaited<ReturnType<ClientFactory['createFromUrl']>>;

  beforeAll(async () => {
    client = await new ClientFactory({ transports: [new Factory()] }).createFromUrl(runtime.url);
  });

  async function stream(skill: string, params: Record<string, unknown> = {}) {
    const events: NonNullable<StreamResponse['payload']>[] = [];
    for await (const { payload } of client.sendMessageStream(request(skill, params), options())) {
      if (payload) events.push(payload);
    }
    return events;
  }

  it.each([
    ['fail', TaskState.TASK_STATE_FAILED, 'failed', 'failed'],
    ['throw', TaskState.TASK_STATE_FAILED, 'failed', 'stream error'],
    ['pause', TaskState.TASK_STATE_INPUT_REQUIRED, 'input-required', 'continue?'],
    ['cancel', TaskState.TASK_STATE_CANCELED, 'canceled', 'stopped'],
    ['complete', TaskState.TASK_STATE_COMPLETED, 'completed', 'finished'],
    ['implicit', TaskState.TASK_STATE_COMPLETED, 'completed', undefined],
  ] as const)(
    'stores and publishes the same final generator state for %s',
    async (action, expected, localState, reason) => {
      completed.mockClear();
      const events = await stream('stream', { action });
      const initial = events[0];
      if (initial.$case !== 'task') throw new Error('Missing initial task');
      const statuses = events.flatMap((event) => (event.$case === 'statusUpdate' ? [event.value.status] : []));
      expect(statuses.map((status) => status?.state)).toEqual([
        TaskState.TASK_STATE_WORKING,
        TaskState.TASK_STATE_WORKING,
        expected,
      ]);
      const stored = await client.getTask(GetTaskRequest.fromJSON({ id: initial.value.id }), options());
      expect(stored.status).toEqual(statuses.at(-1));
      expect(mirror.get(initial.value.id)?.status.state).toBe(localState);
      if (reason) expect(stored.status?.message?.parts[0].content?.value).toContain(reason);
      else expect(stored.status?.message).toBeUndefined();
      expect(completed).toHaveBeenCalledTimes(localState === 'completed' ? 1 : 0);
    },
  );

  it('cancels a blocked generator through the client and suppresses late results', async () => {
    completed.mockClear();
    const pending = request('stream', { action: 'wait' });
    pending.configuration = SendMessageConfiguration.fromJSON({ returnImmediately: true });
    const first = await client.sendMessage(pending, options());
    if (!('id' in first)) throw new Error('Missing running task');
    const canceled = await client.cancelTask(CancelTaskRequest.fromJSON({ id: first.id }), options());
    expect(canceled.status?.state).toBe(TaskState.TASK_STATE_CANCELED);
    expect(mirror.get(first.id)?.status.state).toBe('canceled');
    expect(completed).not.toHaveBeenCalled();
  });

  it('keeps the question and all turns when resuming an input-required task twice', async () => {
    const first = await client.sendMessage(request('ask'), options());
    if (!('id' in first)) throw new Error('Missing paused task');
    expect(first.status?.state).toBe(TaskState.TASK_STATE_INPUT_REQUIRED);
    expect(first.status?.message?.parts[0].content?.value).toBe('continue?');
    await client.sendMessage(request('ask', { answer: 'maybe' }, [], first.id), options());
    await client.sendMessage(request('ask', { answer: 'yes' }, [], first.id), options());
    const stored = await client.getTask(GetTaskRequest.fromJSON({ id: first.id, historyLength: 20 }), options());
    expect(stored.history.map((m) => m.role)).toEqual([
      Role.ROLE_USER,
      Role.ROLE_AGENT,
      Role.ROLE_USER,
      Role.ROLE_AGENT,
      Role.ROLE_USER,
    ]);
    expect(stored.status?.state).toBe(TaskState.TASK_STATE_COMPLETED);
    expect(stored.status?.message).toBeUndefined();
    expect(stored.artifacts[0].parts[0].content?.value).toBe('done');
  });

  it('emits native file, data and mixed message parts in order', async () => {
    for (const [skill, expected] of [
      ['text', [{ text: 'typed text' }]],
      ['file', [file.toA2A()]],
      ['data', [data.toA2A()]],
      ['message', report.toA2A().parts],
    ] as const) {
      const result = await client.sendMessage(request(skill), options());
      if (!('parts' in result)) throw new Error('Missing message');
      expect(result.parts.map((part) => Part.toJSON(part))).toEqual(expected);
    }
  });

  it('returns a JSON null Message for a missing ordinary result', async () => {
    for (const skill of ['missing', 'nothing']) {
      const reply = await client.sendMessage(request(skill), options());
      if (!('parts' in reply)) throw new Error('Missing message');
      expect(reply.parts.map((value) => Part.toJSON(value))).toEqual([{ text: 'null' }]);
    }
  });

  it('binds a named task context without a type assertion', async () => {
    const reply = await client.sendMessage(request('namedContext'), options());
    if (!('id' in reply)) throw new Error('Missing task');
    expect(reply.artifacts[0].parts[0].content?.value).toBe(reply.id);
  });

  it('preserves the media type of a native data part across a skill call', async () => {
    const part = { data: { count: 8 }, mediaType: 'application/vnd.example+json' };
    const reply = await client.sendMessage(request('echoData', {}, [part]), options());
    if (!('parts' in reply)) throw new Error('Missing message');
    expect(reply.parts.map((value) => Part.toJSON(value))).toEqual([part]);
  });

  it('delivers a complete named artifact once and preserves its metadata', async () => {
    const events = await stream('task');
    expect(events.map((event) => event.$case)).toEqual(['task', 'artifactUpdate', 'statusUpdate']);
    const update = events[1];
    if (update.$case !== 'artifactUpdate') throw new Error('Missing artifact');
    expect(update.value).toMatchObject({
      lastChunk: true,
      append: false,
      artifact: { name: report.name, description: report.description, metadata: report.metadata },
    });
    expect(update.value.artifact?.parts.map((part) => Part.toJSON(part))).toEqual(report.toA2A().parts);
    expect(events.at(-1)).toMatchObject({
      value: { status: { state: TaskState.TASK_STATE_COMPLETED, message: undefined } },
    });
  });

  it('keeps rich generator chunks as ordered, complete artifacts', async () => {
    const events = await stream('chunks');
    const updates = events.flatMap((event) => (event.$case === 'artifactUpdate' ? [event.value] : []));
    expect(updates.map((update) => update.lastChunk)).toEqual([true, true]);
    expect(updates.map((update) => update.artifact?.parts[0].content?.$case)).toEqual(['raw', 'data']);
  });

  it('binds SDK file and data parts independently of order, without fetching URLs', async () => {
    for (const [part, expected] of [
      [file.toA2A(), { content: 'hi', count: 2 }],
      [{ raw: '' }, { content: '', count: 2 }],
      [{ url: 'https://example.org/file' }, { uri: 'https://example.org/file', count: 2 }],
    ] as const) {
      const result = await client.sendMessage(request('inspect', {}, [data.toA2A(), part]), options());
      if (!('parts' in result)) throw new Error('Missing message');
      expect(JSON.parse(String(result.parts[0].content?.value))).toEqual(expected);
    }
  });

  it('rejects ambiguous, malformed or missing part bindings before calling user code', async () => {
    inspected.mockClear();
    for (const [params, parts] of [
      [{}, [file.toA2A(), file.toA2A(), data.toA2A()]],
      [{ doc: file.toA2A() }, [file.toA2A(), data.toA2A()]],
      [{ doc: { raw: '', url: 'https://example.org' } }, [data.toA2A()]],
      [{ doc: { raw: 'invalid!' } }, [data.toA2A()]],
      [{}, [file.toA2A(), { data: 123 }]],
      [{}, []],
    ] as const) {
      const result = await client.sendMessage(request('inspect', params, [...parts]), options());
      if (!('parts' in result)) throw new Error('Missing error message');
      expect(JSON.parse(String(result.parts[0].content?.value))).toMatchObject({ type: 'ParamValidationError' });
    }
    expect(inspected).not.toHaveBeenCalled();
  });
});

it('streams a returned task result exactly once', async () => {
  const values = [];
  for await (const chunk of streamRemoteSkill(runtime.url, 'once', {})) values.push(chunk);
  expect(values).toEqual(['done']);
});

it('handles named Lite parts and leaves unbound JSON objects unchanged', async () => {
  expect(await callRemoteSkill(runtime.url, 'inspect', { doc: file, meta: data })).toEqual({ content: 'hi', count: 2 });
  expect(await callRemoteSkill(runtime.url, 'ordinary', { doc: file.toA2A() })).toEqual(file.toA2A());
  const ordinary = { type: 'text', text: 'plain' };
  expect(await callRemoteSkill(runtime.url, 'ordinary', { doc: ordinary })).toEqual(ordinary);
});

it('applies the output byte limit to native parts', async () => {
  expect(await callRemoteSkill(runtime.url, 'large', {})).toMatchObject({ error: 'Task output limit exceeded' });
});

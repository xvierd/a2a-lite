// Exercise the public JavaScript ClientFactory on one advertised binding.
import assert from 'node:assert/strict';
import { randomUUID } from 'node:crypto';
import { createRequire } from 'node:module';
import { dirname, resolve } from 'node:path';
import { parseArgs } from 'node:util';

const require = createRequire(new URL('../../packages/typescript/package.json', import.meta.url));
const { ClientFactory, JsonRpcTransportFactory, RestTransportFactory } = require('@a2a-js/sdk/client');
const { TaskNotFoundError } = require('@a2a-js/sdk/errors');
const { Part, Role, SendMessageRequest, TaskState } = require('@a2a-js/sdk');
const { version } = require(resolve(dirname(require.resolve('@a2a-js/sdk')), '../package.json'));
const {
  values: { url, binding },
} = parseArgs({
  options: { url: { type: 'string' }, binding: { type: 'string' } },
});
assert.ok(url, 'Expected --url URL');
assert.ok(['JSONRPC', 'HTTP+JSON'].includes(binding), 'Expected --binding JSONRPC or HTTP+JSON');

const transport = binding === 'JSONRPC' ? new JsonRpcTransportFactory() : new RestTransportFactory();
const client = await new ClientFactory({ transports: [transport] }).createFromUrl(url);
const options = { serviceParameters: { 'X-API-Key': 'interop-secret' }, signal: AbortSignal.timeout(20000) };

function message(skill, params = {}) {
  return SendMessageRequest.fromJSON({
    message: { messageId: randomUUID(), role: 'ROLE_USER', parts: [{ text: JSON.stringify({ skill, params }) }] },
  });
}

function texts(parts = []) {
  return parts.filter((part) => part.content?.$case === 'text').map((part) => part.content.value);
}

const greeting = await client.sendMessage(message('greet', { text: 'hello' }), options);
assert.ok(greeting.messageId, 'greet did not return a Message');
assert.equal(greeting.role, Role.ROLE_AGENT);
assert.deepEqual(texts(greeting.parts), ['hello']);

const task = await client.sendMessage(message('taskProbe'), options);
assert.ok(task.id, 'taskProbe did not return a Task');
assert.equal(task.status?.state, TaskState.TASK_STATE_COMPLETED);
const result = [...texts(task.status.message?.parts), ...task.artifacts.flatMap((artifact) => texts(artifact.parts))];
assert.deepEqual(result, [task.id], 'taskProbe must return its Task ID exactly once');
const read = await client.getTask({ id: task.id }, options);
assert.equal(read.id, task.id);
assert.equal(read.status?.state, TaskState.TASK_STATE_COMPLETED);

await assert.rejects(client.getTask({ id: randomUUID() }, options), TaskNotFoundError);

const file = Part.fromJSON({ raw: 'AP9B', filename: 'proof.bin', mediaType: 'application/octet-stream' });
const fileRequest = message('fileProbe');
fileRequest.message.parts.push(file);
const fileReply = await client.sendMessage(fileRequest, options);
assert.deepEqual(fileReply.parts, [file]);

const data = Part.fromJSON({ data: { count: 3 }, mediaType: 'application/json' });
const partsRequest = message('partsProbe');
partsRequest.message.parts.push(file, data);
const proof = await client.sendMessage(partsRequest, options);
assert.equal(proof.status?.state, TaskState.TASK_STATE_COMPLETED);
assert.equal(proof.artifacts.length, 1);
assert.equal(proof.artifacts[0].name, 'proof');
assert.deepEqual(proof.artifacts[0].parts, [Part.fromJSON({ text: 'received' }), data, file]);
assert.deepEqual((await client.getTask({ id: proof.id }, options)).artifacts, proof.artifacts);

async function checkStream(skill, terminal, expected) {
  let taskId;
  let ended = false;
  const chunks = [];
  for await (const { payload } of client.sendMessageStream(message(skill), options)) {
    assert.ok(!ended, `${skill}: event after terminal status`);
    if (!taskId) {
      assert.equal(payload?.$case, 'task', `${skill}: missing initial Task`);
      taskId = payload.value.id;
      assert.ok(taskId);
      continue;
    }
    assert.equal(payload.value.taskId, taskId, `${skill}: event for another Task`);
    if (payload.$case === 'artifactUpdate') {
      chunks.push(...texts(payload.value.artifact.parts));
      continue;
    }
    assert.equal(payload.$case, 'statusUpdate');
    const { state, message } = payload.value.status;
    ended = state === terminal;
    assert.ok(
      ended || state === TaskState.TASK_STATE_SUBMITTED || state === TaskState.TASK_STATE_WORKING,
      `${skill}: unexpected state ${state}`,
    );
    chunks.push(...texts(message?.parts));
  }
  assert.ok(ended, `${skill}: stream closed before the expected terminal status`);
  if (expected) assert.deepEqual(chunks, expected);
  assert.equal((await client.getTask({ id: taskId }, options)).status?.state, terminal);
}

await checkStream('stream', TaskState.TASK_STATE_COMPLETED, ['one', 'two', 'three']);
await checkStream('fail', TaskState.TASK_STATE_FAILED);
await checkStream('streamPause', TaskState.TASK_STATE_INPUT_REQUIRED, ['step', 'continue?']);
await checkStream('streamFail', TaskState.TASK_STATE_FAILED, ['step', 'stream error']);
console.log(
  'A2A_LITE_OFFICIAL ' +
    JSON.stringify({
      sdk: '@a2a-js/sdk',
      sdkVersion: version,
      binding,
      message: true,
      task: true,
      taskRead: true,
      taskNotFound: true,
      stream: true,
      failure: true,
      parts: true,
      streamPause: true,
      streamFailure: true,
    }),
);

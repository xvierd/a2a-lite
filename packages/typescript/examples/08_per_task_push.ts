/**
 * Per-task push notifications.
 *
 * Run: npx tsx examples/08_per_task_push.ts
 *
 * Set A2A_WEBHOOK_URL to your public HTTPS receiver to subscribe.
 * Without it the demo only runs the task on the loopback interface.
 */
import { randomUUID } from 'node:crypto';
import { z } from 'zod';
import { Agent, APIKeyAuth } from '../src/index.js';

// Task push configuration requires an authenticated owner.
const apiKey = randomUUID();
const worker = new Agent({
  name: 'WorkerAgent',
  description: 'Processes data and fires per-task push notifications',
  auth: new APIKeyAuth({ keys: [apiKey] }),
});

worker.skill('process', { taskContext: true }, async ({ data, task }) => {
  // Pause so the caller can subscribe before the task completes.
  if (data === undefined) {
    await task.update('input-required', 'Send the data to process.');
    return;
  }
  return { processed: z.string().parse(data).toUpperCase(), timestamp: Date.now() };
});

const runtime = await worker.start({ host: '127.0.0.1', port: 0 });
try {
  const client = new Agent({ name: 'Client', description: 'Client agent' });
  const headers = { 'X-API-Key': apiKey };
  const handle = await client.delegate(runtime.url, 'process', {}, { headers, returnHandle: true });
  console.log('Task created:', handle.taskId);

  const webhookUrl = process.env.A2A_WEBHOOK_URL;
  if (webhookUrl) {
    await handle.subscribe(webhookUrl);
    await handle.getPushConfig();
    console.log('Subscribed to push notifications for task', handle.taskId);
  } else {
    console.log('Set A2A_WEBHOOK_URL to subscribe to this task.');
  }

  const result = await client.delegate(
    runtime.url,
    'process',
    { data: 'hello world' },
    { headers, taskId: handle.taskId },
  );
  console.log('Result:', result);
} finally {
  await runtime.stop();
}

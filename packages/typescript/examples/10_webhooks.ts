/**
 * Webhooks and push notifications.
 *
 * Run: npx tsx examples/10_webhooks.ts
 */
import { z } from 'zod';
import { Agent } from '../src/index.js';

const agent = new Agent({ name: 'WebhookDemo', description: 'Shows webhooks' });

agent.onComplete((skill, result) => {
  console.log('✅ Skill "' + skill + '" completed: ' + JSON.stringify(result));
});

// Use a trusted receiver for this local demo. Avoid following redirects.
const callbackUrl = z.url({ protocol: /^https?$/ }).optional();

async function postWebhook(url: string, payload: object) {
  try {
    const response = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      redirect: 'error',
    });
    if (!response.ok) console.warn('Webhook returned HTTP', response.status);
  } catch {
    console.warn('Webhook delivery failed');
  }
}

agent.skill('long_task', { description: 'Task that takes time' }, async (params) => {
  const duration = z.number().nonnegative().default(2).parse(params.duration);
  const callback_url = callbackUrl.parse(params.callback_url);
  console.log('Starting task (' + duration + 's)...');
  await new Promise((resolve) => setTimeout(resolve, duration * 1000));
  const result = { status: 'completed', duration };
  if (callback_url) await postWebhook(callback_url, result);
  return result;
});

agent.skill('process_with_progress', { description: 'Task with progress' }, async (params) => {
  const items = z.int().nonnegative().default(10).parse(params.items);
  const callback_url = callbackUrl.parse(params.callback_url);
  for (let i = 0; i < items; i++) {
    await new Promise((resolve) => setTimeout(resolve, 500));
    if (callback_url) await postWebhook(callback_url, { progress: (i + 1) / items });
  }
  return { processed: items, status: 'done' };
});

await agent.run({ host: '127.0.0.1' });

/**
 * Agent demonstrating async operations.
 *
 * Run with: npx tsx examples/03_async_agent.ts
 */
import { z } from 'zod';
import { Agent } from '../src/index.js';

const agent = new Agent({
  name: 'AsyncDemo',
  description: 'Demonstrates async operations',
});

agent.skill('delay', { description: 'Wait for specified seconds' }, async (params) => {
  const seconds = z.number().nonnegative().default(1).parse(params.seconds);
  await new Promise((resolve) => setTimeout(resolve, seconds * 1000));
  return { waited: seconds, message: `Waited for ${seconds} seconds` };
});

agent.skill('fetch_data', { description: 'Fetch data from a URL' }, async (params) => {
  // Use a trusted JSON endpoint when running this local demo.
  const url = z.url({ protocol: /^https?$/ }).parse(params.url);
  const response = await fetch(url, { redirect: 'error' });
  const data: unknown = await response.json();
  return { status: response.status, data };
});

agent.onStartup(() => console.log('Agent starting...'));
agent.onShutdown(() => console.log('Agent stopping...'));

const runtime = await agent.run({ host: '127.0.0.1' });
// Stop the server cleanly on Ctrl+C so the shutdown hook runs.
process.once('SIGINT', () => runtime.stop());
process.once('SIGTERM', () => runtime.stop());

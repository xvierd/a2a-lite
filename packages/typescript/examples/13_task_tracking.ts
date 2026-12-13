/**
 * Task lifecycle and progress tracking.
 *
 * Run: npx tsx examples/13_task_tracking.ts
 *
 * Call long_process with { steps: 3 } through SendStreamingMessage.
 * Each status update contains a message and metadata.progress.
 * The returned object becomes the final result artifact.
 */
import { z } from 'zod';
import { Agent } from '../src/index.js';

const agent = new Agent({ name: 'TaskTracker', description: 'Shows task progress' });

agent.skill('long_process', { taskContext: true }, async ({ task, ...params }) => {
  const steps = z.int().positive().max(60).parse(params.steps);
  await task.update('working', 'Starting...', 0);
  for (let i = 1; i <= steps; i++) {
    await new Promise((resolve) => setTimeout(resolve, 500));
    await task.update('working', `Step ${i}/${steps}`, i / steps);
  }
  return { steps_completed: steps };
});

agent.skill('batch_import', { taskContext: true }, async ({ task, ...params }) => {
  const items = z.array(z.string()).max(200).parse(params.items);
  const total = items.length;
  let successful = 0;
  await task.update('working', `Importing ${total} items...`, 0);
  for (const [i, item] of items.entries()) {
    // Simulate an import that skips blank rows.
    await new Promise((resolve) => setTimeout(resolve, 100));
    if (item.trim()) successful++;
    await task.update('working', `Processed ${i + 1}/${total}`, (i + 1) / total);
  }
  return { total, successful, failed: total - successful };
});

await agent.run({ host: '127.0.0.1' });

/**
 * Calculator agent with multiple skills.
 *
 * Run with: npx tsx examples/02_calculator.ts
 */
import { z } from 'zod';
import { Agent } from '../src/index.js';

const agent = new Agent({
  name: 'Calculator',
  description: 'Performs mathematical operations',
  version: '1.0.0',
});

// Skills receive untrusted JSON. Validate both operands before doing arithmetic.
const operands = z.object({ a: z.number(), b: z.number() });

agent.skill('add', { description: 'Add two numbers' }, async (params) => {
  const { a, b } = operands.parse(params);
  return a + b;
});

agent.skill('subtract', { description: 'Subtract b from a' }, async (params) => {
  const { a, b } = operands.parse(params);
  return a - b;
});

agent.skill('multiply', { description: 'Multiply two numbers' }, async (params) => {
  const { a, b } = operands.parse(params);
  return a * b;
});

agent.skill('divide', { description: 'Divide a by b' }, async (params) => {
  const { a, b } = operands.parse(params);
  if (b === 0) return { error: 'Cannot divide by zero' };
  return { result: a / b };
});

agent.onError(async (error) => ({
  error: error.message,
  type: error.name,
  hint: 'Check your input parameters',
}));

await agent.run({ host: '127.0.0.1' });

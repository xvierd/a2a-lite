/**
 * Testing your agents.
 *
 * Run: npx tsx examples/09_testing.ts
 */
import assert from 'node:assert/strict';
import { z } from 'zod';
import { Agent, AgentTestClient } from '../src/index.js';

const agent = new Agent({ name: 'Calculator', description: 'Math operations' });
const operands = z.object({ a: z.number(), b: z.number() });

agent.skill('add', async (params) => {
  const { a, b } = operands.parse(params);
  return a + b;
});
agent.skill('multiply', async (params) => {
  const { a, b } = operands.parse(params);
  return a * b;
});
agent.skill('divide', async (params) => {
  const { a, b } = operands.parse(params);
  if (b === 0) return { error: 'Cannot divide by zero' };
  return { result: a / b };
});

const client = new AgentTestClient(agent);

const sum = await client.call('add', { a: 2, b: 3 });
assert.equal(sum.data, 5);

const product = await client.call('multiply', { a: 4, b: 5 });
assert.equal(product.data, 20);

const quotient = await client.call('divide', { a: 10, b: 2 });
assert.deepEqual(quotient.data, { result: 5 });

const error = await client.call('divide', { a: 10, b: 0 });
assert.deepEqual(error.data, { error: 'Cannot divide by zero' });

// Check the public response when a caller sends a string or omits an operand.
for (const params of [{ a: '2', b: 3 }, { a: 2 }]) {
  const invalid = await client.call('add', params);
  assert.ok(z.object({ error: z.string() }).safeParse(invalid.data).success);
}

assert.deepEqual(client.listSkills().sort(), ['add', 'divide', 'multiply']);
const card = client.getAgentCard();
assert.equal(card.name, 'Calculator');
assert.equal(card.skills.length, 3);

console.log('All tests passed!');

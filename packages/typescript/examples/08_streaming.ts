/**
 * Streaming responses (like ChatGPT).
 *
 * Run: npx tsx examples/08_streaming.ts
 */
import { z } from 'zod';
import { Agent } from '../src/index.js';

const agent = new Agent({ name: 'StreamingDemo', description: 'Shows streaming' });

const delaySeconds = z.number().nonnegative();

agent.skill('count', { description: 'Count from 1 to n', streaming: true }, async function* (params) {
  const n = z.int().nonnegative().default(5).parse(params.n);
  const delay = delaySeconds.default(0.5).parse(params.delay);
  for (let i = 1; i <= n; i++) {
    yield 'Count: ' + i + '\n';
    await new Promise((resolve) => setTimeout(resolve, delay * 1000));
  }
  yield 'Done!';
});

agent.skill('typewriter', { description: 'Type message slowly', streaming: true }, async function* (params) {
  const message = z.string().parse(params.message);
  const delay = delaySeconds.default(0.05).parse(params.delay);
  for (const char of message) {
    yield char;
    await new Promise((resolve) => setTimeout(resolve, delay * 1000));
  }
});

agent.skill('fake_llm', { description: 'Simulate LLM streaming', streaming: true }, async function* (params) {
  const prompt = z.string().parse(params.prompt);
  const words = ('You asked: ' + prompt + '. Here is my response.').split(' ');
  for (const word of words) {
    yield word + ' ';
    await new Promise((resolve) => setTimeout(resolve, 100));
  }
});

await agent.run({ host: '127.0.0.1' });

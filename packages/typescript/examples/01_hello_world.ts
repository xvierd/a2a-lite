/**
 * Simplest possible A2A Lite agent.
 *
 * Run with: npx tsx examples/01_hello_world.ts
 */
import { Agent } from '../src/index.js';

const agent = new Agent({ name: 'HelloWorld', description: 'A simple greeting agent' });

agent.skill('greet', async ({ name = 'World' }) => `Hello, ${name}!`);

await agent.run({ host: '127.0.0.1' });

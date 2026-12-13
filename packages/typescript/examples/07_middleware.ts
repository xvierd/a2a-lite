/**
 * Using middleware for logging, timing, auth, etc.
 *
 * Run: npx tsx examples/07_middleware.ts
 */
import { z } from 'zod';
import { Agent } from '../src/index.js';

const agent = new Agent({ name: 'MiddlewareDemo', description: 'Shows middleware' });

agent.use(async (ctx, next) => {
  console.log('Request: skill=' + ctx.skill + ', params=' + JSON.stringify(ctx.params));
  const start = Date.now();
  const result = await next();
  console.log('Response: ' + (Date.now() - start) + 'ms');
  return result;
});

agent.use(async (ctx, next) => {
  ctx.metadata['request_id'] = 'req-' + Date.now();
  return next();
});

agent.skill('slow_operation', { description: 'Slow operation' }, async (params) => {
  const seconds = z.number().nonnegative().default(1).parse(params.seconds);
  await new Promise((resolve) => setTimeout(resolve, seconds * 1000));
  return { waited: seconds, message: 'Done!' };
});

agent.skill('fast_operation', { description: 'Quick calculation' }, async (params) => {
  const x = z.number().parse(params.x);
  return { result: x * 2 };
});

await agent.run({ host: '127.0.0.1' });

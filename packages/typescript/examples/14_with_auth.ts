/**
 * Authentication (optional).
 *
 * Run: npx tsx examples/14_with_auth.ts
 * Test: curl -H "X-API-Key: secret-key" -H "A2A-Version: 1.0" \
 *   -H "Content-Type: application/json" http://127.0.0.1:8787/ \
 *   -d '{"jsonrpc":"2.0","method":"SendMessage","id":"1","params":{"message":{"role":"ROLE_USER","messageId":"m1","parts":[{"text":"{\"skill\":\"public_info\"}"}]}}}'
 */
import { Agent, APIKeyAuth } from '../src/index.js';

const agent = new Agent({
  name: 'SecureBot',
  description: 'Bot with authentication',
  auth: new APIKeyAuth({ keys: ['secret-key', 'another-key'], header: 'X-API-Key' }),
});

agent.skill('public_info', { description: 'Available to authenticated users' }, async () => ({
  message: "You're authenticated!",
}));

agent.skill('get_secrets', { description: 'Get secret data' }, async () => ({
  secrets: ['secret1', 'secret2'],
  message: 'Authenticated only',
}));

console.log('All skills require a valid X-API-Key header.');
await agent.run({ host: '127.0.0.1' });

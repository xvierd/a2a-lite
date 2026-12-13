/**
 * Derive a TypeScript model from the schema that validates incoming JSON.
 *
 * Run: npx tsx examples/06_typed_models.ts
 */
import { z } from 'zod';
import { Agent } from '../src/index.js';

const userSchema = z.object({ name: z.string(), email: z.string(), age: z.number() });
type User = z.infer<typeof userSchema>;
const usersDb: User[] = [];

const agent = new Agent({ name: 'UserService', description: 'Manages users' });

agent.skill('create_user', { description: 'Create a new user' }, async (params) => {
  const user = userSchema.parse(params.user);
  usersDb.push(user);
  return { id: usersDb.length, user, message: `Created ${user.name}` };
});

agent.skill('list_users', { description: 'List all users' }, async () => usersDb);

agent.skill('find_user', { description: 'Find user by name' }, async (params) => {
  const name = z.string().parse(params.name);
  return usersDb.find((u) => u.name.toLowerCase() === name.toLowerCase()) ?? null;
});

await agent.run({ host: '127.0.0.1' });

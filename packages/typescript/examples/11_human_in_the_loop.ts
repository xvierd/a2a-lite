/**
 * Human-in-the-loop (agent asks user questions).
 *
 * Run: npx tsx examples/11_human_in_the_loop.ts
 *
 * Start setup_wizard with empty params. Each question pauses the task.
 * For the next call, set message.taskId to the returned task.id and send
 * all answers collected so far, e.g. { name: "Sam", role: "Designer" }.
 */
import { z } from 'zod';
import { Agent } from '../src/index.js';

const agent = new Agent({ name: 'Wizard', description: 'Interactive wizard' });

const profile = z.object({
  name: z.string().optional(),
  role: z.string().optional(),
  confirmed: z.boolean().optional(),
});

agent.skill('setup_wizard', { taskContext: true }, async ({ task, ...params }) => {
  const { name, role, confirmed } = profile.parse(params);
  if (!name) return task.update('input-required', "What's your name?");
  if (!role) return task.update('input-required', "What's your role?");
  if (confirmed === undefined) return task.update('input-required', `Create profile for ${name} (${role})?`);
  if (!confirmed) return task.update('canceled', 'Profile creation canceled.');
  return { status: 'created', name, role };
});

const flight = z.object({
  destination: z.string(),
  date: z.string().optional(),
  travel_class: z.string().optional(),
  confirmed: z.boolean().optional(),
});

// This skill simulates a booking and never contacts an airline.
agent.skill('book_flight', { taskContext: true }, async ({ task, ...params }) => {
  const { destination, date, travel_class, confirmed } = flight.parse(params);
  if (!date) return task.update('input-required', 'Travel date? (YYYY-MM-DD)');
  if (!travel_class) return task.update('input-required', 'Which class? Economy, Business or First?');
  if (confirmed === undefined)
    return task.update('input-required', `Book ${travel_class} to ${destination} on ${date}?`);
  if (!confirmed) return task.update('canceled', 'Booking canceled.');
  return { status: 'booked', destination, date, class: travel_class, confirmation: 'ABC123' };
});

await agent.run({ host: '127.0.0.1' });

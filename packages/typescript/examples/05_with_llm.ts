/**
 * Agent that uses an LLM for intelligent responses.
 *
 * Install the optional openai package and set OPENAI_API_KEY before calling a skill.
 * Run: npx tsx examples/05_with_llm.ts
 */
import { z } from 'zod';
import { Agent, openaiSkill } from '../src/index.js';

const complete = openaiSkill({
  model: process.env.OPENAI_MODEL || 'gpt-4o-mini',
  maxTokens: 500,
});

async function chat(message: string) {
  if (!process.env.OPENAI_API_KEY) return { error: 'Set OPENAI_API_KEY' };
  try {
    const response = await complete({ message });
    return { response: z.string().parse(response) };
  } catch (error) {
    return { error: error instanceof Error ? error.message : 'Chat completion failed' };
  }
}

const agent = new Agent({ name: 'SmartAssistant', description: 'AI-powered assistant' });

agent.skill('chat', { description: 'Chat with AI' }, async (params) => chat(z.string().parse(params.message)));
agent.skill('summarize', { description: 'Summarize text' }, async (params) => {
  const text = z.string().parse(params.text);
  return chat(`Summarize in 100 words: ${text}`);
});

if (!process.env.OPENAI_API_KEY) console.log('WARNING: Set OPENAI_API_KEY for LLM features');
await agent.run({ host: '127.0.0.1' });

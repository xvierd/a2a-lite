import { spawn } from 'node:child_process';
import { createHmac } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { Agent, APIKeyAuth, type TaskContext } from '../../../packages/typescript/src/index.js';

const directory = process.argv[3] ?? fileURLToPath(new URL('./build/state', import.meta.url));
const key = await readFile(join(directory, 'reviewer.key'));
const token = createHmac('sha256', key).update('a2a-lite-release-reviewer').digest('hex');
const python = fileURLToPath(new URL('./.venv/bin/python', import.meta.url));
const policy = fileURLToPath(new URL('./policy.py', import.meta.url));

type Review = {
  evidence: unknown;
  report: { decision: string };
  detail: string | null;
};

function checkEvidence(evidence: unknown, saved: unknown): Promise<Review> {
  return new Promise((resolve, reject) => {
    const process = spawn(python, [policy], { stdio: ['pipe', 'pipe', 'ignore'], timeout: 10_000 });
    let output = '';
    process.stdout.setEncoding('utf8').on('data', (chunk) => {
      output += chunk;
    });
    process.stdin.on('error', reject);
    process.once('error', reject);
    process.once('close', (code) => {
      if (code !== 0) {
        reject(new Error('The release policy rejected the evidence.'));
        return;
      }
      try {
        resolve(JSON.parse(output));
      } catch (error) {
        reject(error);
      }
    });
    process.stdin.end(JSON.stringify({ evidence, saved }));
  });
}

const agent = new Agent({
  name: 'Release Reviewer',
  description: 'Checks CI, interoperability and packaging evidence for a release tag and commit.',
  profile: 'authenticated',
  auth: new APIKeyAuth({ identities: { [token]: 'local-reviewer' } }),
});

const paused = new Map<string, unknown>();
agent.skill('review_release', { task: true, taskContext: true }, async ({ evidence, task }) => {
  const context = task as TaskContext;
  const review = await checkEvidence(evidence, paused.get(context.taskId));
  if (review.report.decision === 'needs_evidence') {
    paused.set(context.taskId, review.evidence);
    await context.update('input-required');
    return { report: review.report, detail: review.detail };
  }
  paused.delete(context.taskId);
  return review.report;
});

const runtime = await agent.start({ host: '127.0.0.1', port: Number(process.argv[2] ?? 8797) });
console.log(`TypeScript A2A verifier listening at ${runtime.url}`);
for (const signal of ['SIGINT', 'SIGTERM'] as const) {
  process.once(signal, () => {
    void runtime.stop();
  });
}

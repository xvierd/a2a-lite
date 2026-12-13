/**
 * Native file and data parts.
 *
 * Run: npx tsx examples/12_file_handling.ts
 *
 * Select the skill in a text part, then supply one part per declared binding.
 * Example SendMessage message.parts for summarize_doc:
 *   [{"text":"{\"skill\":\"summarize_doc\"}"},{"raw":"SGVsbG8=","filename":"hello.txt","mediaType":"text/plain"}]
 * For process_data:
 *   [{"text":"{\"skill\":\"process_data\"}"},{"data":{"items":[{"value":3},{"value":5}]}}]
 */
import { z } from 'zod';
import { Agent, Artifact } from '../src/index.js';

const agent = new Agent({ name: 'FileProcessor', description: 'Processes files' });

// The binding gives document the FilePart type. This demo only reads inline bytes.
agent.skill(
  'summarize_doc',
  { description: 'Summarize a document', parts: { file: 'document' } },
  async ({ document }) => {
    if (!document.isBytes) return { error: 'Upload the document as raw bytes' };
    const content = await document.readText();
    const words = content.trim().split(/\s+/);
    const summary = words.slice(0, 50).join(' ') + (words.length > 50 ? '...' : '');
    return 'Summary of ' + document.name + ': ' + summary;
  },
);

const dataset = z.object({
  items: z.array(z.object({ value: z.number().default(0) })).default([]),
});

// The binding supplies a DataPart. Validate its application-specific fields.
agent.skill('process_data', { description: 'Process JSON data', parts: { data: 'data' } }, async ({ data }) => {
  const { items } = dataset.parse(data.data);
  return { processed: items.length, total: items.reduce((sum, item) => sum + item.value, 0) };
});

agent.skill('generate_report', { description: 'Generate a report' }, async (params) => {
  const title = z.string().parse(params.title);
  const artifact = new Artifact({ name: 'report.json', description: 'Report: ' + title });
  artifact.addText('# Report: ' + title + '\n\nThis is the summary...');
  artifact.addData({
    title,
    generated: new Date().toISOString().split('T')[0],
    metrics: { users: 100, revenue: 5000 },
  });
  return artifact;
});

agent.skill('analyze_image', { description: 'Analyze an image', parts: { file: 'image' } }, async ({ image }) => {
  if (!image.mimeType.startsWith('image/')) return { error: 'Expected image, got ' + image.mimeType };
  if (!image.isBytes) return { error: 'Upload the image as raw bytes' };
  const bytes = await image.readBytes();
  return { filename: image.name, mime_type: image.mimeType, size_bytes: bytes.length };
});

await agent.run({ host: '127.0.0.1' });

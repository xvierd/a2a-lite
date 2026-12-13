/**
 * Reporter Agent - Part of multi-agent example.
 *
 * Run: npx tsx examples/04_multi_agent/reporter_agent.ts
 */
import { z } from 'zod';
import { Agent } from '../../src/index.js';

const agent = new Agent({ name: 'ReporterAgent', description: 'Generates reports' });

agent.skill('generate_summary', { description: 'Generate summary report', tags: ['reporting'] }, async (params) => {
  const data = z.record(z.string(), z.unknown()).parse(params.data);
  const format = z.enum(['text', 'markdown']).default('text').parse(params.format);
  const lines: string[] = [];
  if (format === 'markdown') {
    lines.push('# Summary Report\n');
    for (const [key, value] of Object.entries(data)) {
      lines.push('- **' + key + '**: ' + JSON.stringify(value));
    }
  } else {
    lines.push('Summary Report');
    lines.push('='.repeat(40));
    for (const [key, value] of Object.entries(data)) {
      lines.push(key + ': ' + JSON.stringify(value));
    }
  }
  return { report: lines.join('\n'), format };
});

agent.skill('format_table', { description: 'Format as table', tags: ['reporting'] }, async (params) => {
  const headers = z.array(z.string()).parse(params.headers);
  const rows = z.array(z.array(z.unknown())).parse(params.rows);
  const widths = headers.map((h, i) => Math.max(h.length, ...rows.map((r) => String(r[i] ?? '').length)));
  const sep = '+' + widths.map((w) => '-'.repeat(w + 2)).join('+') + '+';
  const headerRow = '| ' + headers.map((h, i) => h.padEnd(widths[i])).join(' | ') + ' |';
  const dataRows = rows.map(
    (row) => '| ' + row.map((cell, i) => String(cell ?? '').padEnd(widths[i])).join(' | ') + ' |',
  );
  return { table: [sep, headerRow, sep, ...dataRows, sep].join('\n') };
});

await agent.run({ host: '127.0.0.1', port: 8789 });

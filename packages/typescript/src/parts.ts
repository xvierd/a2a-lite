/**
 * Multi-modal parts support (Text, File, Data).
 *
 * Optional - only import if you need files or structured data.
 *
 * Example (simple - no parts needed):
 *   agent.skill("greet", async ({ name }) => `Hello, ${name}!`);
 *
 * Example (with files):
 *   import { FilePart } from 'a2a-lite';
 *
 *   agent.skill("summarize", { parts: { file: "doc" } }, async ({ doc }) => {
 *     const content = await doc.readText();
 *     return `Summary: ${content.slice(0, 100)}...`;
 *   });
 */

import { readFileSync } from 'fs';
import { basename } from 'path';
import { Part } from '@a2a-js/sdk';
import { ParamValidationError } from './errors.js';
import type {
  LiteTextPart,
  LiteFilePart,
  LiteDataPart,
  LitePart,
  Artifact as IArtifact,
  SkillDefinition,
} from './types.js';

/** Distinguish explicit text parts from ordinary JSON objects with a text field. */
export class TextPart implements LiteTextPart {
  readonly type = 'text' as const;
  constructor(public text: string) {}
}

export function textPart(text: string): LiteTextPart {
  return new TextPart(text);
}

/**
 * File part with helper methods.
 */
export class FilePart implements LiteFilePart {
  readonly type = 'file' as const;
  readonly name: string;
  readonly mimeType: string;
  readonly data?: Buffer;
  readonly uri?: string;

  constructor(options: { name: string; mimeType?: string; data?: Buffer | string; uri?: string }) {
    this.name = options.name;
    this.mimeType = options.mimeType ?? 'application/octet-stream';
    this.uri = options.uri;

    if (options.data !== undefined) {
      this.data = typeof options.data === 'string' ? Buffer.from(options.data) : options.data;
    }
  }

  /**
   * Create from a local file path.
   */
  static fromPath(path: string, mimeType?: string): FilePart {
    const data = readFileSync(path);
    const name = basename(path);
    const guessedMime = mimeType ?? guessMimeType(name);
    return new FilePart({ name, mimeType: guessedMime, data });
  }

  /**
   * Create from A2A v1.0 wire format.
   * File parts arrive as `{ raw: base64, filename, mediaType }` or `{ url, filename, mediaType }`.
   */
  static fromA2A(data: Record<string, unknown>): FilePart {
    return new FilePart({
      name: (data.filename as string) ?? 'unknown',
      mimeType: (data.mediaType as string) ?? 'application/octet-stream',
      data: typeof data.raw === 'string' ? Buffer.from(data.raw, 'base64') : undefined,
      uri: data.url as string | undefined,
    });
  }

  get isUri(): boolean {
    return this.uri !== undefined;
  }

  get isBytes(): boolean {
    return this.data !== undefined;
  }

  /**
   * Read file content as string.
   */
  async readText(encoding: BufferEncoding = 'utf-8'): Promise<string> {
    const bytes = await this.readBytes();
    return bytes.toString(encoding);
  }

  /**
   * Read file content as bytes.
   */
  async readBytes(): Promise<Buffer> {
    if (this.data) {
      return this.data;
    }

    if (this.uri) {
      const response = await fetch(this.uri);
      const arrayBuffer = await response.arrayBuffer();
      return Buffer.from(arrayBuffer);
    }

    throw new Error('FilePart has no data or URI');
  }

  /**
   * Convert to A2A v1.0 wire format.
   */
  toA2A(): Record<string, unknown> {
    if (this.uri) {
      return {
        url: this.uri,
        filename: this.name,
        mediaType: this.mimeType,
      };
    }

    return {
      raw: this.data?.toString('base64') ?? '',
      filename: this.name,
      mediaType: this.mimeType,
    };
  }

  /** Preserve the A2A shape when passed as a named parameter in a Lite skill call. */
  toJSON(): Record<string, unknown> {
    return this.toA2A();
  }
}

/**
 * Structured data part.
 */
export class DataPart implements LiteDataPart {
  readonly type = 'data' as const;
  readonly data: Record<string, unknown>;
  readonly mimeType: string;

  constructor(data: Record<string, unknown>, mimeType = 'application/json') {
    this.data = data;
    this.mimeType = mimeType;
  }

  static fromA2A(raw: Record<string, unknown>): DataPart {
    return new DataPart(
      (raw.data as Record<string, unknown>) ?? {},
      typeof raw.mediaType === 'string' ? raw.mediaType : undefined,
    );
  }

  toA2A(): Record<string, unknown> {
    return {
      data: this.data,
      mediaType: this.mimeType,
    };
  }

  toJSON(): Record<string, unknown> {
    return this.toA2A();
  }
}

/**
 * Rich output artifact.
 *
 * Example:
 *   const artifact = new Artifact({ name: "report" })
 *     .addText("Summary here")
 *     .addData({ count: 42 })
 *     .addFile(FilePart.fromPath("data.csv"));
 */
export class Artifact implements IArtifact {
  name?: string;
  description?: string;
  parts: LitePart[] = [];
  metadata?: Record<string, unknown>;

  constructor(options?: { name?: string; description?: string; metadata?: Record<string, unknown> }) {
    this.name = options?.name;
    this.description = options?.description;
    this.metadata = options?.metadata;
  }

  addText(text: string): this {
    this.parts.push(textPart(text));
    return this;
  }

  addFile(file: FilePart): this {
    this.parts.push(file);
    return this;
  }

  addData(data: Record<string, unknown>): this {
    this.parts.push(new DataPart(data));
    return this;
  }

  toA2A() {
    return {
      name: this.name,
      description: this.description,
      parts: this.parts.map((part) => {
        if (part.type === 'text') return { text: part.text };
        if (part instanceof FilePart || part instanceof DataPart) return part.toA2A();
        return part.type === 'file' ? new FilePart(part).toA2A() : new DataPart(part.data, part.mimeType).toA2A();
      }),
      metadata: this.metadata,
    };
  }
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function isBase64(value: unknown): value is string {
  if (typeof value !== 'string' || !/^[A-Za-z0-9+/_-]*={0,2}$/.test(value)) return false;
  return value.endsWith('=') ? value.length % 4 === 0 : value.length % 4 !== 1;
}

/**
 * Only configured parameters are converted. A native part and a named wire
 * value are alternative sources, so neither silently overrides the other.
 */
export function bindSkillParts(skill: SkillDefinition, params: Record<string, unknown>, parts: Part[]): void {
  if (!skill.parts) return;
  const reserved = new Set(['__proto__', 'constructor', 'prototype']);
  if (skill.needsTaskContext) reserved.add(skill.taskContextParam ?? 'task');
  if (skill.needsMcp) reserved.add(skill.mcpParam ?? 'mcp');

  for (const kind of ['file', 'data'] as const) {
    const field = skill.parts[kind];
    if (field === undefined) continue;
    const invalid = (message: string) => new ParamValidationError(skill.name, [{ field, message }]);
    if (typeof field !== 'string' || !field.trim() || reserved.has(field)) {
      throw invalid('Part binding requires a unique, non-reserved parameter name.');
    }
    reserved.add(field);
    if (!isObject(params)) throw invalid('Expected a skill parameter object.');
    const matched = parts.filter(({ content }) =>
      kind === 'file' ? content?.$case === 'raw' || content?.$case === 'url' : content?.$case === 'data',
    );
    const named = Object.hasOwn(params, field);
    if (matched.length + Number(named) !== 1) throw invalid(`Expected exactly one ${kind} part.`);
    const value = named ? params[field] : Part.toJSON(matched[0]);
    if (!isObject(value) || ['text', 'data', 'raw', 'url'].filter((key) => Object.hasOwn(value, key)).length !== 1) {
      throw invalid(`Expected an A2A ${kind} part with one content field.`);
    }
    if (value.mediaType !== undefined && typeof value.mediaType !== 'string') {
      throw invalid('Expected mediaType to be a string.');
    }
    if (kind === 'data') {
      if (!isObject(value.data)) throw invalid('Expected a JSON object in data.');
      params[field] = DataPart.fromA2A(value);
    } else {
      if (!(typeof value.url === 'string' && value.url.trim()) && !isBase64(value.raw)) {
        throw invalid('Expected base64 raw bytes or a file URL.');
      }
      if (value.filename !== undefined && typeof value.filename !== 'string')
        throw invalid('Expected filename to be a string.');
      params[field] = FilePart.fromA2A(value);
    }
  }
}

/**
 * Parse an A2A v1.0 wire part.
 *
 * Part content is detected by presence of the content key:
 * `text` / `data` / `raw` or `url` (file parts).
 */
export function parsePart(data: Record<string, unknown>): LitePart {
  if ('text' in data) {
    return textPart((data.text as string) ?? '');
  }
  if ('data' in data) {
    return DataPart.fromA2A(data);
  }
  if ('raw' in data || 'url' in data) {
    return FilePart.fromA2A(data);
  }
  return textPart(String(data));
}

/**
 * Guess mime type from filename.
 */
function guessMimeType(filename: string): string {
  const ext = filename.split('.').pop()?.toLowerCase();

  const mimeTypes: Record<string, string> = {
    txt: 'text/plain',
    html: 'text/html',
    css: 'text/css',
    js: 'application/javascript',
    ts: 'application/typescript',
    json: 'application/json',
    xml: 'application/xml',
    pdf: 'application/pdf',
    png: 'image/png',
    jpg: 'image/jpeg',
    jpeg: 'image/jpeg',
    gif: 'image/gif',
    svg: 'image/svg+xml',
    csv: 'text/csv',
    md: 'text/markdown',
  };

  return mimeTypes[ext ?? ''] ?? 'application/octet-stream';
}

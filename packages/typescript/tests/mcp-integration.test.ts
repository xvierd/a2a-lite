import { randomUUID } from 'node:crypto';
import { once } from 'node:events';
import express, { type Express } from 'express';
import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js';
import { SSEServerTransport } from '@modelcontextprotocol/sdk/server/sse.js';
import { StreamableHTTPServerTransport } from '@modelcontextprotocol/sdk/server/streamableHttp.js';
import { z } from 'zod';
import { describe, expect, expectTypeOf, it, onTestFinished, vi } from 'vitest';
import {
  Agent,
  AgentTestClient,
  callRemoteSkill,
  DataPart,
  FilePart,
  MCPClient,
  MCPError,
  ToolNotFoundError,
} from '../src/index.js';

async function listen(app: Express) {
  const listener = app.listen(0, '127.0.0.1');
  await once(listener, 'listening');
  onTestFinished(async () => {
    const closed = new Promise<void>((resolve) => listener.close(() => resolve()));
    listener.closeAllConnections();
    await closed;
  });
  const address = listener.address();
  if (!address || typeof address === 'string') throw new Error('Missing loopback address');
  return `http://127.0.0.1:${address.port}`;
}

async function serveMcp(legacy = false) {
  const app = express();
  app.use(express.json());
  const stats = { initialized: 0, deleted: 0, disconnected: 0 };
  const server = new McpServer({ name: 'fixture', version: '1.0.0' });
  server.registerTool(
    'echo',
    {
      description: 'Echo a message',
      inputSchema: { message: z.string() },
    },
    async ({ message }) => ({ content: [{ type: 'text', text: message }] }),
  );
  server.registerResource('greeting', 'docs://greeting', {}, async (uri) => ({
    contents: [{ uri: uri.href, text: 'hello' }],
  }));
  onTestFinished(() => server.close());

  if (legacy) {
    let sse: SSEServerTransport;
    app.get('/sse', async (_req, res) => {
      sse = new SSEServerTransport('/messages', res);
      res.on('close', () => stats.disconnected++);
      await server.connect(sse);
    });
    app.post('/messages', (req, res) => sse.handlePostMessage(req, res, req.body));
  } else {
    const http = new StreamableHTTPServerTransport({ sessionIdGenerator: randomUUID, enableJsonResponse: true });
    await server.connect(http);
    app.all('/mcp', (req, res) => {
      if (req.body?.method === 'initialize') stats.initialized++;
      if (req.method === 'DELETE') stats.deleted++;
      return http.handleRequest(req, res, req.body);
    });
  }

  return { url: (await listen(app)) + (legacy ? '/sse' : '/mcp'), stats };
}

describe('MCP with the official SDK over loopback', () => {
  it('shares one Streamable HTTP handshake, reads resources and terminates the remote session', async () => {
    const { url, stats } = await serveMcp();
    const client = new MCPClient([url]);
    try {
      const [tools, result, resource] = await Promise.all([
        client.listTools(),
        client.callTool('echo', { message: 'hello' }),
        client.readResource('docs://greeting'),
      ]);
      expect(stats.initialized).toBe(1);
      expect(client.sessions.size).toBe(1);
      expect(tools).toMatchObject([
        { name: 'echo', description: 'Echo a message', inputSchema: { type: 'object' }, serverUrl: url },
      ]);
      expect(result).toBe('hello');
      expect(resource).toEqual({ contents: [{ uri: 'docs://greeting', text: 'hello' }] });
      await expect(client.callTool('unknown_tool')).rejects.toThrow(ToolNotFoundError);
      await expect(client.callTool('echo', { message: 42 })).rejects.toThrow(MCPError);
    } finally {
      await client.close();
    }
    expect(stats.deleted).toBe(1);
    expect(client.sessions.size).toBe(0);
  });

  it('falls back to legacy SSE on a rejected initialization POST and disconnects', async () => {
    const { url, stats } = await serveMcp(true);
    const client = new MCPClient([url]);
    try {
      await expect(client.callTool('echo', { message: 'legacy' })).resolves.toBe('legacy');
    } finally {
      await client.close();
    }
    await vi.waitFor(() => expect(stats.disconnected).toBe(1));
  });

  it('injects a server registered through addMcpServer and closes it on runtime shutdown', async () => {
    const { url, stats } = await serveMcp();
    const agent = new Agent({ name: 'Relay', description: 'MCP relay' });
    agent.addMcpServer(url).addMcpServer(url);
    agent.skill('relay', { mcp: true }, async ({ mcp, message }) => {
      expectTypeOf(mcp).toEqualTypeOf<MCPClient>();
      expectTypeOf(message).toBeUnknown();
      return mcp.callTool('echo', { message });
    });
    const runtime = await agent.start({ host: '127.0.0.1', port: 0 });
    try {
      await expect(callRemoteSkill(runtime.url, 'relay', { message: 'via agent', mcp: 'spoof' })).resolves.toBe(
        'via agent',
      );
      await expect(callRemoteSkill(runtime.url, 'relay', { message: 'again' })).resolves.toBe('again');
      expect(stats.initialized).toBe(1);
      expect(stats.deleted).toBe(0);
    } finally {
      await runtime.stop();
    }
    expect(stats.deleted).toBe(1);
  });

  it('infers a custom client alongside both native part types and releases the test app session', async () => {
    const { url, stats } = await serveMcp();
    const agent = new Agent({ name: 'Relay', description: 'MCP relay', mcpServers: [url] });
    agent.skill('relay', { mcp: 'tools', parts: { file: 'doc', data: 'meta' } }, async ({ tools, doc, meta }) => {
      expectTypeOf(tools).toEqualTypeOf<MCPClient>();
      expectTypeOf(doc).toEqualTypeOf<FilePart>();
      expectTypeOf(meta).toEqualTypeOf<DataPart>();
      return tools.callTool('echo', { message: `${await doc.readText()} ${meta.data.suffix}` });
    });
    const result = await new AgentTestClient(agent).call('relay', {
      doc: new FilePart({ name: 'greeting.txt', data: 'via test' }),
      meta: new DataPart({ suffix: 'client' }),
    });
    expect(result.text).toBe('via test client');
    expect(stats.deleted).toBe(1);
  });

  it('auto-detects mcpClient and closes the session after a streaming handler fails', async () => {
    const { url, stats } = await serveMcp();
    const agent = new Agent({ name: 'Relay', description: 'MCP relay', mcpServers: [url] });
    agent.skill('relay', { streaming: true }, async function* ({ mcpClient }) {
      yield await (mcpClient as MCPClient).callTool('echo', { message: 'stream' });
      throw new Error('stream failed');
    });
    await expect(new AgentTestClient(agent).stream('relay')).rejects.toThrow('stream failed');
    expect(stats.deleted).toBe(1);
  });

  it('does not retry authorization errors and can cancel a subsequent pending handshake', async () => {
    const app = express();
    const methods: string[] = [];
    app.all('/mcp', (req, res) => {
      methods.push(req.method);
      if (methods.length === 1) res.sendStatus(403);
    });
    const client = new MCPClient([(await listen(app)) + '/mcp']);
    await expect(client.callTool('echo')).rejects.toMatchObject({ code: 403 });
    expect(methods).toEqual(['POST']);
    const pending = expect(client.callTool('echo')).rejects.toThrow('MCP client closed');
    await vi.waitFor(() => expect(methods).toEqual(['POST', 'POST']));
    await client.close();
    await pending;
    expect(client.sessions.size).toBe(0);
  });
});

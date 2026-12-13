import { afterEach, describe, expect, it, vi } from 'vitest';
import { MCPClient, MCPError, ToolNotFoundError } from '../src/index.js';
import { MCPClient as LegacyClient } from '../src/mcp.js';

const first = 'https://first.invalid/mcp';
const second = 'https://second.invalid/mcp';
const image = { type: 'image', data: 'aGVsbG8=', mimeType: 'image/png' };
const text = { type: 'text', text: 'hello' };

describe('MCPClient', () => {
  let client = new MCPClient();
  afterEach(async () => {
    await client.close();
    client = new MCPClient();
  });

  it('keeps a single implementation and deduplicates configured URLs without leaking the array', () => {
    expect(LegacyClient).toBe(MCPClient);
    client = new LegacyClient({ serverUrls: [first, first] });
    client.addServer(second);
    client.addServer(first);
    client.serverUrls.pop();
    expect(client.serverUrls).toEqual([first, second]);
    expect(client.toString()).toBe(`MCPClient(servers=${JSON.stringify([first, second])})`);
  });

  it('requires a configured or explicit server to make requests', async () => {
    expect(client.serverUrls).toEqual([]);
    await expect(client.listTools()).resolves.toEqual([]);
    await expect(client.callTool('echo')).rejects.toThrow('No MCP server URLs configured');
    await expect(client.readResource('file:///test.txt')).rejects.toThrow('No MCP server URLs configured');
  });

  it('forwards arguments and unpacks text, binary, mixed and structured tool responses', async () => {
    const callTool = vi
      .fn()
      .mockResolvedValueOnce({ content: [text] })
      .mockResolvedValueOnce({ content: [image] })
      .mockResolvedValueOnce({ content: [text, image] })
      .mockResolvedValueOnce({ content: [], structuredContent: { total: 2 } })
      .mockResolvedValueOnce({ content: [] });
    client.sessions.set(first, { callTool });
    await expect(client.callTool('echo', { value: 'hello' }, first)).resolves.toBe('hello');
    expect(callTool).toHaveBeenCalledWith({ name: 'echo', arguments: { value: 'hello' } });
    client.addServer(first);
    await expect(client.callTool('image')).resolves.toEqual(image);
    await expect(client.callTool('mixed')).resolves.toEqual(['hello', image]);
    await expect(client.callTool('structured')).resolves.toEqual({ total: 2 });
    await expect(client.callTool('empty')).resolves.toEqual({ content: [] });
  });

  it.each([
    new Error('Tool not found'),
    new Error('Unknown tool: echo'),
    new Error("tool 'echo' does not exist"),
    new Error('tool "echo" not found'),
    new Error('no tool named echo'),
    Object.assign(new Error('Not found'), { code: 'TOOL_NOT_FOUND' }),
    Object.assign(new Error('Method not found'), { code: -32601 }),
  ])('tries the next server when the requested tool is absent (%s)', async (error) => {
    client = new MCPClient([first, second, second]);
    const callTool = vi.fn().mockRejectedValue(error);
    client.sessions.set(first, { callTool });
    client.sessions.set(second, { callTool: vi.fn().mockResolvedValue({ content: [text] }) });
    await expect(client.callTool('echo')).resolves.toBe('hello');
    expect(callTool).toHaveBeenCalledWith({ name: 'echo', arguments: {} });
    await expect(client.callTool('echo', {}, first)).rejects.toThrow(ToolNotFoundError);
  });

  it('never repeats a call on another server after execution or transport errors', async () => {
    client = new MCPClient([first, second]);
    const callTool = vi
      .fn()
      .mockRejectedValueOnce(new Error('Connection timeout'))
      .mockRejectedValueOnce(new Error("tool 'echo' failed: item not found"))
      .mockResolvedValueOnce({ isError: true, content: [{ type: 'text', text: 'Tool downstream not found' }] });
    const other = vi.fn();
    client.sessions.set(first, { callTool });
    client.sessions.set(second, { callTool: other });
    await expect(client.callTool('echo')).rejects.toThrow('Connection timeout');
    await expect(client.callTool('echo')).rejects.toThrow('item not found');
    await expect(client.callTool('echo')).rejects.toThrow(MCPError);
    expect(other).not.toHaveBeenCalled();
  });

  it('reads resources from the first or explicitly requested server', async () => {
    client = new MCPClient([first]);
    const readResource = vi.fn().mockResolvedValue({ contents: ['first'] });
    client.sessions.set(first, { readResource });
    client.sessions.set(second, { readResource: vi.fn().mockResolvedValue({ contents: ['second'] }) });
    await expect(client.readResource('file:///test.txt')).resolves.toEqual({ contents: ['first'] });
    expect(readResource).toHaveBeenCalledWith({ uri: 'file:///test.txt' });
    await expect(client.readResource('file:///test.txt', second)).resolves.toEqual({ contents: ['second'] });
  });

  it('paginates the catalog, stops on a repeated cursor and skips unavailable servers', async () => {
    client = new MCPClient([first, second]);
    const listTools = vi
      .fn()
      .mockResolvedValueOnce({ tools: [{ name: 'a', inputSchema: {} }], nextCursor: 'next' })
      .mockResolvedValueOnce({ tools: [{ name: 'b', inputSchema: {}, description: 'Second' }], nextCursor: 'next' });
    client.sessions.set(first, { listTools });
    client.sessions.set(second, { listTools: vi.fn().mockRejectedValue(new Error('Unavailable')) });
    await expect(client.listTools()).resolves.toEqual([
      { name: 'a', inputSchema: {}, serverUrl: first },
      { name: 'b', inputSchema: {}, description: 'Second', serverUrl: first },
    ]);
    expect(listTools).toHaveBeenCalledTimes(2);
    expect(listTools).toHaveBeenLastCalledWith({ cursor: 'next' });
    await expect(client.listTools(second)).resolves.toEqual([]);
  });

  it('closes every session exactly once despite termination and disconnect failures', async () => {
    client = new MCPClient([first, second]);
    const close = vi.fn().mockRejectedValueOnce(new Error('Disconnect failed')).mockResolvedValue(undefined);
    const terminateSession = vi.fn().mockRejectedValue(new Error('Server already closed'));
    client.sessions.set(first, { close, transport: { sessionId: 'id', terminateSession } });
    client.sessions.set(second, { close });
    await Promise.all([client.close(), client.close()]);
    expect(close).toHaveBeenCalledTimes(2);
    expect(terminateSession).toHaveBeenCalledOnce();
    expect(client.sessions.size).toBe(0);
    await expect(client.callTool('echo')).rejects.toThrow('MCP client closed');
    await expect(client.listTools()).rejects.toThrow('MCP client closed');
  });
});

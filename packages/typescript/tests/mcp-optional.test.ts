import { expect, it, vi } from 'vitest';
import { Agent, AgentTestClient, MCPClient, MCPError } from '../src/index.js';

vi.mock('@modelcontextprotocol/sdk/client/index.js', () => {
  throw new Error('Optional SDK not installed');
});

it('loads the package without the optional MCP SDK and reports how to install it on demand', async () => {
  const agent = new Agent({ name: 'Test', description: 'Local skill', mcpServers: ['https://unused.invalid'] });
  agent.skill('hello', async () => 'hello');
  expect((await new AgentTestClient(agent).call('hello')).text).toBe('hello');

  const mcp = new MCPClient(['https://unused.invalid']);
  await expect(mcp.callTool('echo')).rejects.toThrow(MCPError);
  await expect(mcp.readResource('test://hello')).rejects.toThrow('npm install @modelcontextprotocol/sdk');
  await expect(mcp.listTools()).rejects.toThrow('npm install @modelcontextprotocol/sdk');
  expect(mcp.sessions.size).toBe(0);
  await mcp.close();
});

it('overrides caller-supplied client parameters only for skills that request injection', async () => {
  const agent = new Agent({ name: 'Test', description: 'No configured servers' });
  agent.skill('configured', { mcp: true }, async ({ mcp: mcpClient }) => mcpClient.serverUrls);
  agent.skill('ordinary', { mcp: false }, async ({ mcp }) => mcp);
  const client = new AgentTestClient(agent);
  expect((await client.call('configured', { mcp: 'spoof' })).data).toEqual([]);
  expect((await client.call('ordinary', { mcp: 'input' })).text).toBe('input');
});

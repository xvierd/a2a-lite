/**
 * MCP tool integration for A2A Lite. The optional SDK is loaded on first use.
 */
import type { Client } from '@modelcontextprotocol/sdk/client/index.js';
import type { Transport } from '@modelcontextprotocol/sdk/shared/transport.js';

export class MCPError extends Error {
  constructor(message: string, options?: ErrorOptions) {
    super(message, options);
    this.name = 'MCPError';
  }
}

class MCPDependencyError extends MCPError {}

/** Raised when a tool is not found on any MCP server. */
export class ToolNotFoundError extends MCPError {
  constructor(toolName: string) {
    super(`Tool '${toolName}' not found on any MCP server`);
    this.name = 'ToolNotFoundError';
  }
}

export interface MCPToolResult {
  content: Array<
    | { type: 'text'; text: string }
    | { type: 'image'; data: string; mimeType: string }
    | { type: 'resource'; resource: unknown }
  >;
  isError?: boolean;
  structuredContent?: Record<string, unknown>;
}

export interface MCPToolDescriptor {
  name: string;
  description?: string;
  inputSchema: Record<string, unknown>;
  serverUrl?: string;
}

async function loadSdk() {
  try {
    const [{ Client }, { StreamableHTTPClientTransport, StreamableHTTPError }, { SSEClientTransport }] =
      await Promise.all([
        import('@modelcontextprotocol/sdk/client/index.js'),
        import('@modelcontextprotocol/sdk/client/streamableHttp.js'),
        import('@modelcontextprotocol/sdk/client/sse.js'),
      ]);
    return { Client, StreamableHTTPClientTransport, StreamableHTTPError, SSEClientTransport };
  } catch (cause) {
    throw new MCPDependencyError(
      'MCP requires the optional @modelcontextprotocol/sdk package. Install it with npm install @modelcontextprotocol/sdk@^1.24.0',
      { cause },
    );
  }
}

// The SDK request timeout starts after the SSE transport has opened. Bound
// transport startup and session termination too, including during shutdown.
async function withDeadline<T>(operation: Promise<T>, timeoutMs: number, signal?: AbortSignal): Promise<T> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  let cancel: (() => void) | undefined;
  const deadline = new Promise<never>((_, reject) => {
    timer = setTimeout(() => reject(new MCPError('MCP transport timed out')), timeoutMs);
    cancel = () => reject(signal?.reason);
    signal?.addEventListener('abort', cancel, { once: true });
  });
  try {
    return await Promise.race([operation, deadline]);
  } finally {
    clearTimeout(timer);
    if (cancel) signal?.removeEventListener('abort', cancel);
  }
}

async function closeSession(client: Client): Promise<void> {
  const transport = client.transport;
  try {
    // Streamable HTTP sessions require an explicit DELETE before disconnecting.
    if (transport?.sessionId && 'terminateSession' in transport && typeof transport.terminateSession === 'function') {
      await withDeadline(transport.terminateSession(), 3000);
    }
  } finally {
    await client.close();
  }
}

/**
 * Lazily share one MCP session per URL across concurrent skill calls.
 * Streamable HTTP is preferred, with legacy HTTP+SSE compatibility.
 */
export class MCPClient {
  private readonly _serverUrls: string[];
  private readonly _sessions = new Map<string, Client>();
  private readonly connecting = new Map<string, Promise<Client>>();
  private readonly shutdown = new AbortController();
  private closing?: Promise<void>;

  constructor(serverUrls: string[] | { serverUrls?: string[] } = []) {
    this._serverUrls = [...new Set(Array.isArray(serverUrls) ? serverUrls : serverUrls.serverUrls)];
  }

  get serverUrls(): string[] {
    return [...this._serverUrls];
  }

  /** @internal Exposed for tests. */
  get sessions(): Map<string, unknown> {
    return this._sessions;
  }

  addServer(url: string): void {
    if (!this._serverUrls.includes(url)) this._serverUrls.push(url);
  }

  private async getSession(url: string): Promise<Client> {
    this.shutdown.signal.throwIfAborted();
    const existing = this._sessions.get(url) ?? this.connecting.get(url);
    if (existing) return existing;

    const pending = this.connect(url).finally(() => this.connecting.delete(url));
    this.connecting.set(url, pending);
    return pending;
  }

  private async connect(url: string): Promise<Client> {
    const endpoint = new URL(url);
    const { Client, StreamableHTTPClientTransport, StreamableHTTPError, SSEClientTransport } = await loadSdk();
    const { signal } = this.shutdown;
    const open = async (transport: Transport) => {
      signal.throwIfAborted();
      const client = new Client({ name: 'a2a-lite-mcp-client', version: '1.0.0' });
      client.onclose = () => {
        if (this._sessions.get(url) === client) this._sessions.delete(url);
      };
      try {
        await withDeadline(client.connect(transport), 15000, signal);
        signal.throwIfAborted();
        this._sessions.set(url, client);
        return client;
      } catch (error) {
        await closeSession(client).catch(() => {});
        throw error;
      }
    };

    try {
      return await open(new StreamableHTTPClientTransport(endpoint));
    } catch (error) {
      // Only switch transports during a rejected initialization.
      if (!(error instanceof StreamableHTTPError) || (error.code !== 404 && error.code !== 405)) throw error;
      return open(new SSEClientTransport(endpoint));
    }
  }

  /** Search servers in registration order, or call only the specified server. */
  async callTool(toolName: string, args: Record<string, unknown> = {}, serverUrl?: string): Promise<unknown> {
    const urls = serverUrl ? [serverUrl] : this._serverUrls;
    if (urls.length === 0) throw new MCPError('No MCP server URLs configured');

    for (const url of urls) {
      const session = await this.getSession(url);
      try {
        const result = await session.callTool({ name: toolName, arguments: args });
        const content = Array.isArray(result.content) ? result.content : [];
        if (result.isError) {
          const message = content.find((item) => item.type === 'text')?.text;
          throw new MCPError(message ?? `MCP tool '${toolName}' failed`);
        }
        if (!content.length) return result.structuredContent ?? result.toolResult ?? result;
        const values = content.map((item) => (item.type === 'text' ? item.text : item));
        return values.length === 1 ? values[0] : values;
      } catch (error) {
        if (!(error instanceof Error) || !this._isToolNotFoundError(error, toolName)) throw error;
      }
    }
    throw new ToolNotFoundError(toolName);
  }

  private _isToolNotFoundError(error: Error, toolName?: string): boolean {
    if (
      'code' in error &&
      (error.code === 'TOOL_NOT_FOUND' || error.code === 'METHOD_NOT_FOUND' || error.code === -32601)
    ) {
      return true;
    }
    // The SDK can also encode "Tool <name> not found" in an isError result.
    // Match the whole message so unrelated execution failures are never retried.
    const message = error.message.replace(/^(?:MCP error -?\d+:\s*)+/i, '');
    const match =
      message.match(/^(?:unknown tool|tool not found|no tool named)(?:[:\s]+['"]?([^'"\s]+)['"]?)?$/i) ??
      message.match(/^tool(?: ['"]?([^'"\s]+)['"]?)? (?:not found|does not exist)$/i);
    return !!match && (!toolName || !match[1] || match[1] === toolName);
  }

  /** Discover every page of tools, skipping unavailable servers. */
  async listTools(serverUrl?: string): Promise<MCPToolDescriptor[]> {
    const allTools: MCPToolDescriptor[] = [];
    for (const url of serverUrl ? [serverUrl] : this._serverUrls) {
      try {
        const session = await this.getSession(url);
        const seen = new Set<string>();
        let cursor: string | undefined;
        do {
          const page = await session.listTools(cursor ? { cursor } : undefined);
          for (const { name, description, inputSchema } of page.tools) {
            allTools.push({ name, description, inputSchema, serverUrl: url });
          }
          cursor = page.nextCursor;
          if (!cursor || seen.has(cursor)) break;
          seen.add(cursor);
        } while (cursor);
      } catch (error) {
        this.shutdown.signal.throwIfAborted();
        if (error instanceof MCPDependencyError) throw error;
      }
    }
    return allTools;
  }

  /** Read from the first configured server unless a specific server is supplied. */
  async readResource(uri: string, serverUrl?: string): Promise<unknown> {
    const url = serverUrl ?? this._serverUrls[0];
    if (!url) throw new MCPError('No MCP server URLs configured');
    const session = await this.getSession(url);
    return session.readResource({ uri });
  }

  /** Cancel pending connections and close all sessions, even if one fails. */
  close(): Promise<void> {
    if (!this.closing) {
      this.shutdown.abort(new MCPError('MCP client closed'));
      this.closing = Promise.allSettled([
        ...this.connecting.values(),
        ...Array.from(this._sessions.values(), closeSession),
      ]).then(() => this._sessions.clear());
    }
    return this.closing;
  }

  toString(): string {
    return `MCPClient(servers=${JSON.stringify(this._serverUrls)})`;
  }
}

/**
 * Serve several agents on one Express server.
 *
 *   const router = new Router().mount('/weather', weather).mount('/hotels', hotels);
 *   const runtime = await router.run({ port: 8787 });
 *   // await runtime.stop() when the host shuts down.
 *
 * GET /.well-known/agent-card.json advertises qualified skill IDs such as
 * weather/forecast. Send one text part containing
 * {"skill":"weather/forecast","params":{"city":"Oslo"}} to the root JSON-RPC
 * interface (SendMessage or SendStreamingMessage) or append /message:send or
 * /message:stream to the HTTP+JSON interface. Attachments can accompany that
 * part. With one mount, its local skill IDs also work at the root.
 *
 * GET /weather/.well-known/agent-card.json advertises the full child interface
 * at /weather, with local IDs such as forecast. Use that interface for free
 * text and task operations, including tasks returned by root sends. The router
 * never searches other agents for a task. The router host and port determine
 * all advertised URLs, independent of an agent's standalone URL.
 */

import { SecurityScheme, type AgentCard } from '@a2a-js/sdk';
import express, { type ErrorRequestHandler, type Express, type RequestHandler } from 'express';
import type { IncomingMessage } from 'node:http';
import type { Agent } from './agent.js';
import { RuntimeControl, startRuntime, type AgentRuntime } from './runtime.js';

function baseUrl(host: string, port: number): string {
  if (host === '0.0.0.0' || host === '::' || host === '[::]') host = 'localhost';
  else if (host.includes(':') && !host.startsWith('[')) host = `[${host}]`;
  return `http://${host}:${port}`;
}

type Target = { app: Express; name: string; limit: number };

/** Report the individual controls' activity without imposing a second quota. */
class RouterControl extends RuntimeControl {
  constructor(private readonly controls: RuntimeControl[]) {
    super({ shutdownGraceMs: controls.length ? Math.max(...controls.map((c) => c.limits.shutdownGraceMs)) : 5000 });
  }

  override get stats() {
    const stats = super.stats;
    for (const control of this.controls) {
      const child = control.stats;
      stats.activeRequests += child.activeRequests;
      stats.activeStreams += child.activeStreams;
      stats.rejectedRequests += child.rejectedRequests;
    }
    return stats;
  }
}

function rootHandlers(targets: Map<string, Target>): RequestHandler[] {
  // Parsing here consumes the stream before the agent's express.json runs.
  // Enforce both a global bound and the selected child's original byte limit.
  const sizes = new WeakMap<IncomingMessage, number>();
  const parse = express.json({
    type: ['application/json', 'application/a2a+json'],
    limit: Math.max(0, ...Array.from(targets.values(), (target) => target.limit)),
    verify(req, _res, buf) {
      sizes.set(req, buf.length);
    },
  });
  const dispatch: RequestHandler = (req, res, next) => {
    const rpc = req.path === '/';
    const id = ['string', 'number'].includes(typeof req.body?.id) ? req.body.id : null;
    if (rpc && !['SendMessage', 'SendStreamingMessage'].includes(req.body?.method)) {
      res.json({
        jsonrpc: '2.0',
        id,
        error: { code: -32601, message: 'Use the mounted agent URL for task operations' },
      });
      return;
    }

    const params = rpc ? req.body.params : req.body;
    const parts = params?.message?.parts;
    const texts = Array.isArray(parts) ? parts.filter((part) => part?.text !== undefined) : [];
    let call;
    try {
      if (texts.length === 1 && typeof texts[0].text === 'string') call = JSON.parse(texts[0].text);
    } catch {
      // An unaddressed message cannot select an agent.
    }
    const target = targets.get(call?.skill);
    if (!target) {
      const message = 'Expected one text part with a skill ID from the merged card';
      if (rpc) res.json({ jsonrpc: '2.0', id, error: { code: -32602, message } });
      else
        res
          .status(400)
          .type('application/a2a+json')
          .json({ error: { code: 400, message, status: 'INVALID_ARGUMENT' } });
      return;
    }
    if ((sizes.get(req) ?? Buffer.byteLength(JSON.stringify(req.body))) > target.limit) {
      res.status(413).json({ error: 'Request body too large' });
      return;
    }

    // Only the skill selector changes. The child authenticates this request
    // and writes its own protocol response, including live SSE events.
    texts[0].text = JSON.stringify({ ...call, skill: target.name });
    target.app(req, res, next);
  };
  return [parse, dispatch];
}

export class Router {
  private mounts: Array<[string, Agent]> = [];
  private active = false;

  /** Register a distinct agent under a literal, non-overlapping URL path. */
  mount(prefix: string, agent: Agent): this {
    if (!prefix.startsWith('/')) prefix = '/' + prefix;
    prefix = prefix.replace(/\/+$/, '');
    const segments = prefix.slice(1).split('/');
    if (segments[0] === '.well-known' || segments.some((s) => s === '.' || s === '..' || !/^[\w.~-]+$/.test(s)))
      throw new Error(`Invalid agent prefix: ${prefix}`);
    for (const [path, other] of this.mounts) {
      if (other === agent || (path + '/').startsWith(prefix + '/') || (prefix + '/').startsWith(path + '/'))
        throw new Error(`Agent or prefix already mounted: ${prefix}`);
    }
    this.mounts.push([prefix, agent]);
    return this;
  }

  /** Describe the send endpoints, with per-skill security from each child. */
  buildMergedCard(host = 'localhost', port = 8787): Record<string, unknown> {
    const skills: Array<Record<string, unknown>> = [];
    const securitySchemes: Record<string, unknown> = {};
    let streaming = false;

    for (const [prefix, agent] of this.mounts) {
      const namespace = prefix.slice(1) + '/';
      const card = agent.buildAgentCard(host, port);
      streaming ||= !!card.capabilities?.streaming;
      for (const [key, scheme] of Object.entries(card.securitySchemes))
        securitySchemes[namespace + key] = SecurityScheme.toJSON(scheme);
      for (const skill of card.skills) {
        const requirements = skill.securityRequirements.length ? skill.securityRequirements : card.securityRequirements;
        skills.push({
          ...skill,
          id: namespace + skill.id,
          description: `[${agent.name}] ${skill.description}`,
          inputModes: ['application/json'],
          securityRequirements: requirements.map(({ schemes }) => ({
            schemes: Object.fromEntries(Object.entries(schemes).map(([key, value]) => [namespace + key, value])),
          })),
        });
      }
    }

    const url = baseUrl(host, port);
    return {
      name: this.mounts.map(([, agent]) => agent.name).join(' + ') || 'Router',
      description: this.mounts.map(([, agent]) => agent.description).join('; ') || 'Multi-agent router',
      version: '1.0.0',
      supportedInterfaces: skills.length
        ? [
            { url, protocolBinding: 'JSONRPC', protocolVersion: '1.0', tenant: '' },
            { url, protocolBinding: 'HTTP+JSON', protocolVersion: '1.0', tenant: '' },
          ]
        : [],
      capabilities: { streaming, pushNotifications: false, extensions: [] },
      securitySchemes,
      securityRequirements: [],
      defaultInputModes: ['application/json'],
      defaultOutputModes: ['application/json'],
      skills,
      signatures: [],
    };
  }

  /**
   * Build one app per agent. Embedded hosts can await app.locals.a2aStart()
   * before listening and app.locals.a2aClose() on shutdown. run() owns both.
   * Use port=0 to advertise the HTTP listener's port.
   */
  buildApp(host = 'localhost', port = 8787): Express {
    const app = express();
    app.enable('case sensitive routing');
    const mergedCard = this.buildMergedCard(host, port);
    app.get('/.well-known/agent-card.json', (req, res) => {
      if (port === 0 && req.socket.localPort) {
        for (const endpoint of mergedCard.supportedInterfaces as Array<{ url: string }>)
          endpoint.url = baseUrl(host, req.socket.localPort);
      }
      res.json(mergedCard);
    });

    const targets = new Map<string, Target>();
    const children = this.mounts.map(([prefix, agent]) => {
      const child = agent.buildApp(host, port);
      const card = child.locals.a2aCard as AgentCard;
      const control = child.locals.a2aControl as RuntimeControl;
      for (const endpoint of card.supportedInterfaces) endpoint.url = baseUrl(host, port) + prefix;
      for (const { id } of card.skills) {
        const target = { app: child, name: id, limit: control.limits.bodyLimitBytes };
        targets.set(`${prefix.slice(1)}/${id}`, target);
        if (this.mounts.length === 1 && !targets.has(id)) targets.set(id, target);
      }
      if (port === 0) {
        app.get(prefix + '/.well-known/agent-card.json', (req, _res, next) => {
          if (req.socket.localPort) {
            const url = baseUrl(host, req.socket.localPort) + prefix;
            for (const endpoint of card.supportedInterfaces) endpoint.url = url;
          }
          next();
        });
      }
      app.use(prefix, child);
      return { agent, child, control };
    });

    if (targets.size) app.post(/^\/(?:message:(?:send|stream))?$/, ...rootHandlers(targets));
    app.use(((error, _req, res, _next) => {
      const status = error.type === 'entity.too.large' ? 413 : 400;
      res.status(status).json({ error: status === 413 ? 'Request body too large' : 'Invalid request body' });
    }) as ErrorRequestHandler);

    // Agent.start() owns a separate listener. Run its hooks around the same
    // embedded apps that serve both the qualified and unqualified requests.
    app.locals.a2aControl = new RouterControl(children.map(({ control }) => control));
    let started: Promise<void> | undefined;
    let closed: Promise<void> | undefined;
    const entered = new Set<Agent>();
    const close = async () => {
      const results = await Promise.allSettled(
        children.flatMap(({ agent, child, control }) => {
          control.stop();
          const hooks = entered.has(agent) ? agent['onShutdownHooks'] : [];
          return [child.locals.a2aClose(), ...hooks.map(async (hook) => hook())];
        }),
      );
      const failure = results.find((result) => result.status === 'rejected');
      if (failure) throw failure.reason;
    };
    app.locals.a2aClose = () => (closed ??= close());
    const start = async () => {
      try {
        for (const { agent } of children) {
          entered.add(agent);
          const persistence = agent['config'].persistence;
          if (persistence && !(await persistence.ready())) throw new Error('Protocol storage is not ready');
          for (const hook of agent['onStartupHooks']) await hook();
          persistence?.start?.();
        }
      } catch (error) {
        await app.locals.a2aClose();
        throw error;
      }
    };
    app.locals.a2aStart = async () => {
      if (closed) throw new Error('Router is closed');
      await (started ??= start());
    };
    return app;
  }

  /** Start one managed listener. The host owns process signals and calls runtime.stop(). */
  async run(options: { host?: string; port?: number; logLevel?: string } = {}): Promise<AgentRuntime> {
    const { host = '0.0.0.0', port = 8787 } = options;
    if (this.active) throw new Error('Router already started');
    this.active = true;
    try {
      const app = this.buildApp(host, port);
      await app.locals.a2aStart();
      const runtime = await startRuntime(app, host, port, app.locals.a2aControl, app.locals.a2aClose);
      runtime.closed.then(() => {
        this.active = false;
      });
      const url = baseUrl(host, port || Number(new URL(runtime.url).port));
      console.log(`A2A Lite Router → ${url}`);
      return {
        url,
        closed: runtime.closed,
        stop: () => runtime.stop(),
        get stats() {
          return runtime.stats;
        },
      };
    } catch (error) {
      this.active = false;
      throw error;
    }
  }
}

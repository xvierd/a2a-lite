import { AgentCard } from '@a2a-js/sdk';
import request from 'supertest';
import { describe, expect, it, vi } from 'vitest';
import { Agent, APIKeyAuth, Router, discoverAgent } from '../src/index.js';

const local = { host: '127.0.0.1', port: 0 };
const version = { 'A2A-Version': '1.0' };
const message = (skill: string, params = {}) => ({
  message: { messageId: crypto.randomUUID(), role: 'ROLE_USER', parts: [{ text: JSON.stringify({ skill, params }) }] },
});
const rpc = (params: unknown, method = 'SendMessage') => ({ jsonrpc: '2.0', id: 'request', method, params });

describe('Router discovery and SDK transports', () => {
  it('discovers and invokes every advertised interface with the selected agent’s credentials and middleware', async () => {
    const seen: string[] = [];
    const agent = (name: string, key: string) =>
      new Agent({
        name,
        description: name,
        auth: new APIKeyAuth({ keys: [key] }),
        url: 'https://standalone.example',
      })
        .use(async (ctx, next) => {
          seen.push(`${name}/${ctx.skill}`);
          return next();
        })
        .skill('find', async ({ city }) => `${name} in ${city}`);
    const weather = agent('Weather', 'secret');
    const router = new Router().mount('weather/', weather).mount('/travel/hotels', agent('Hotels', 'other'));
    const runtime = await router.run(local);
    try {
      for (const prefix of ['', '/weather', '/travel/hotels']) {
        const info = await discoverAgent(runtime.url + prefix);
        const card = AgentCard.fromJSON(info.raw);
        expect(info.url).toBe(runtime.url + prefix);
        expect(card.supportedInterfaces.map((i) => i.protocolBinding)).toEqual(['JSONRPC', 'HTTP+JSON']);
        expect(card.skills.map((s) => s.id)).toEqual(prefix ? ['find'] : ['weather/find', 'travel/hotels/find']);
        const scheme = prefix ? 'apiKey' : 'weather/apiKey';
        expect(card.securitySchemes[scheme].scheme?.$case).toBe('apiKeySecurityScheme');
        const requirements = prefix ? card.securityRequirements : card.skills[0].securityRequirements;
        expect(Object.keys(requirements[0].schemes)).toEqual([scheme]);

        for (const { id } of card.skills) {
          const hotels = (prefix || id).includes('hotels');
          const expected = hotels ? 'Hotels in Malmö' : 'Weather in Malmö';
          for (const { protocolBinding, url } of card.supportedInterfaces) {
            expect(url).toBe(info.url);
            const jsonrpc = protocolBinding === 'JSONRPC';
            const endpoint = jsonrpc ? url : url + '/message:send';
            const media = jsonrpc ? 'application/json' : 'application/a2a+json';
            const params = message(id, { city: 'Malmö' });
            const send = (key: string) =>
              fetch(endpoint, {
                method: 'POST',
                redirect: 'error',
                headers: { ...version, 'Content-Type': media, 'X-API-Key': key },
                body: JSON.stringify(jsonrpc ? rpc(params) : params),
              });
            expect((await send(hotels ? 'secret' : 'other')).status).toBe(401);
            const response = await send(hotels ? 'other' : 'secret');
            expect(response.status).toBe(200);
            expect(response.headers.get('content-type')).toContain(media);
            const body = await response.json();
            expect((jsonrpc ? body.result : body).message.parts).toEqual([{ text: expected }]);
          }
        }
      }
    } finally {
      await runtime.stop();
    }
    expect(seen.filter((s) => s === 'Weather/find')).toHaveLength(4);
    expect(seen.filter((s) => s === 'Hotels/find')).toHaveLength(4);
    expect(weather.buildAgentCard().supportedInterfaces[0].url).toBe('https://standalone.example');
  });

  it.each([
    ['', 'JSONRPC'],
    ['', 'HTTP+JSON'],
    ['/weather', 'JSONRPC'],
    ['/weather', 'HTTP+JSON'],
  ])('streams at "%s" over %s and isolates task reads by agent and owner', async (prefix, binding) => {
    const weather = new Agent({
      name: 'Weather',
      description: 'Forecast',
      auth: new APIKeyAuth({ keys: ['alice', 'bob'] }),
    });
    const hotels = new Agent({ name: 'Hotels', description: 'Hotels', auth: new APIKeyAuth({ keys: ['alice'] }) });
    let release!: () => void;
    const firstReceived = new Promise<void>((resolve) => {
      release = resolve;
    });
    weather.skill('forecast', { streaming: true }, async function* () {
      yield 'sunny';
      await firstReceived;
      yield 'cloudy';
    });
    const runtime = await new Router().mount('/weather', weather).mount('/hotels', hotels).run(local);
    try {
      const card = await discoverAgent(runtime.url + prefix);
      expect(card.supportsStreaming).toBe(true);
      const url = card.raw.supportedInterfaces.find((entry) => entry.protocolBinding === binding)!.url;
      const params = message(card.skills[0].id);
      const data = binding === 'JSONRPC' ? rpc(params, 'SendStreamingMessage') : params;
      const endpoint = binding === 'JSONRPC' ? url : url + '/message:stream';
      const send = (headers: Record<string, string>) =>
        fetch(endpoint, {
          method: 'POST',
          redirect: 'error',
          signal: AbortSignal.timeout(3000),
          headers: { ...headers, 'Content-Type': 'application/json' },
          body: JSON.stringify(data),
        });
      const alice = { ...version, 'X-API-Key': 'alice' };
      expect((await send(version)).status).toBe(401);
      const response = await send(alice);
      expect(response.status).toBe(200);
      expect(response.headers.get('content-type')).toContain('text/event-stream');
      const reader = response.body!.getReader();
      const decoder = new TextDecoder();
      let text = '';
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        const before = text;
        text += decoder.decode(value, { stream: true });
        if (!before.includes('sunny') && text.includes('sunny')) {
          expect(runtime.stats.activeStreams).toBe(1);
          release();
        }
      }
      const events = text
        .split('\n')
        .filter((line) => line.startsWith('data:'))
        .map((line) => {
          const body = JSON.parse(line.slice(5));
          return binding === 'JSONRPC' ? body.result : body;
        });
      expect(events.at(-1).statusUpdate.status.state).toBe('TASK_STATE_COMPLETED');
      expect(text).toContain('sunny');
      expect(text).toContain('cloudy');
      const id = events[0].task.id;
      const read = (path: string) => request(runtime.url).post(path).set(alice).send(rpc({ id }, 'GetTask'));
      expect((await read('/weather')).body.result.id).toBe(id);
      await request(runtime.url).get(`/weather/tasks/${id}`).set(alice).expect(200);
      await request(runtime.url)
        .get(`/weather/tasks/${id}`)
        .set({ ...version, 'X-API-Key': 'bob' })
        .expect(404);
      expect((await read('/hotels')).body.error.code).toBe(-32001);
      expect((await read('/')).body.error.code).toBe(-32601);
    } finally {
      release();
      await runtime.stop();
    }
  });

  it('owns one lifecycle per agent and accepts both slash forms without redirects', async () => {
    const start = vi.fn();
    const stop = vi.fn();
    const agent = new Agent({ name: 'Agent', description: 'Lifecycle' })
      .onStartup(start)
      .onShutdown(stop)
      .skill('check', async () => 'ready');
    const router = new Router().mount('agent', agent);
    const runtime = await router.run(local);
    try {
      await expect(router.run(local)).rejects.toThrow('already started');
      await request(runtime.url).get('/agent/health/ready').expect(200, { ready: true });
      for (const path of ['/', '/agent', '/agent/']) {
        const response = await request(runtime.url)
          .post(path)
          .set(version)
          .send(rpc(message('check')))
          .expect(200);
        expect(response.body.result.message.parts).toEqual([{ text: 'ready' }]);
      }
      expect(start).toHaveBeenCalledOnce();
      expect(stop).not.toHaveBeenCalled();
    } finally {
      await Promise.all([runtime.stop(), runtime.stop()]);
    }
    expect(stop).toHaveBeenCalledOnce();
  });

  it('keeps the configured public host and port and exposes idempotent hooks for embedded apps', async () => {
    const start = vi.fn();
    const stop = vi.fn();
    const agent = new Agent({ name: 'Agent', description: 'Embedded' })
      .onStartup(start)
      .onShutdown(stop)
      .skill('check', async () => 'ready');
    const app = new Router().mount('agent', agent).buildApp('agents.example', 8123);
    await Promise.all([app.locals.a2aStart(), app.locals.a2aStart()]);
    try {
      for (const prefix of ['', '/agent']) {
        const response = await request(app)
          .get(prefix + '/.well-known/agent-card.json')
          .expect(200);
        const card = AgentCard.fromJSON(response.body);
        expect(card.supportedInterfaces.map((i) => i.url)).toEqual(
          Array(2).fill('http://agents.example:8123' + prefix),
        );
      }
    } finally {
      await Promise.all([app.locals.a2aClose(), app.locals.a2aClose()]);
    }
    expect(start).toHaveBeenCalledOnce();
    expect(stop).toHaveBeenCalledOnce();
    await expect(app.locals.a2aStart()).rejects.toThrow('closed');
  });

  it('rolls back started children after a failed startup hook', async () => {
    const stop = vi.fn();
    const first = new Agent({ name: 'First', description: 'First' }).onShutdown(stop);
    const second = new Agent({ name: 'Second', description: 'Second' }).onStartup(() => {
      throw new Error('startup failed');
    });
    const notStarted = vi.fn();
    const last = new Agent({ name: 'Last', description: 'Last' }).onShutdown(notStarted);
    const router = new Router().mount('first', first).mount('second', second).mount('last', last);
    await expect(router.run(local)).rejects.toThrow('startup failed');
    expect(stop).toHaveBeenCalledOnce();
    expect(notStarted).not.toHaveBeenCalled();
  });

  it('rejects ambiguous requests and applies the selected body limit before execution', async () => {
    const handler = vi.fn(async () => 'unexpected');
    const router = new Router();
    for (const [name, bodyLimitBytes] of [
      ['one', 256],
      ['two', 1024],
    ] as const) {
      router.mount(name, new Agent({ name, description: name, limits: { bodyLimitBytes } }).skill('echo', handler));
    }
    const runtime = await router.run(local);
    try {
      const ambiguous = message('one/echo');
      ambiguous.message.parts.push(...message('two/echo').message.parts);
      for (const data of [message('echo'), message('unknown/echo'), ambiguous, {}]) {
        const response = await request(runtime.url).post('/').set(version).send(rpc(data));
        expect(response.body.error.code).toBe(-32602);
        const rest = await request(runtime.url).post('/message:send').set(version).send(data).expect(400);
        expect(rest.body.error.status).toBe('INVALID_ARGUMENT');
      }
      for (const [skill, size] of [
        ['one/echo', 300],
        ['two/echo', 2000],
      ] as const)
        await request(runtime.url)
          .post('/')
          .set(version)
          .send(rpc(message(skill, { text: 'x'.repeat(size) })))
          .expect(413);
      expect(handler).not.toHaveBeenCalled();
    } finally {
      await runtime.stop();
    }
  });

  it('rejects ambiguous or nonliteral mounts', () => {
    const router = new Router();
    expect(router.buildMergedCard().supportedInterfaces).toEqual([]);
    const weather = new Agent({ name: 'Weather', description: 'Forecast' });
    router.mount('weather', weather);
    expect(() => router.mount('alias', weather)).toThrow();
    for (const prefix of ['/', 'weather/', '/weather/alerts', '/../weather', '/:agent', '/.well-known', '/{path}']) {
      expect(() => router.mount(prefix, new Agent({ name: 'Other', description: 'Invalid' }))).toThrow();
    }
  });
});

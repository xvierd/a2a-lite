import express, { type Express } from 'express';
import { Server } from 'node:http';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { Agent, APIKeyAuth, CompositeAuth, NoAuth, Router } from '../src/index.js';

afterEach(() => vi.restoreAllMocks());

/** Exercise Express startup and the actual port from server.address() without opening a socket. */
function captureListener(boundAddress: string) {
  const server = new Server();
  vi.spyOn(server, 'address').mockReturnValue({
    address: boundAddress,
    port: 41987,
    family: boundAddress.includes(':') ? 'IPv6' : 'IPv4',
  });
  const listen = vi.spyOn(express.application, 'listen').mockImplementation((_port, _host, callback) => {
    queueMicrotask(callback);
    return server;
  });
  const log = vi.spyOn(console, 'log').mockImplementation(() => {});
  const warn = vi.spyOn(console, 'warn').mockImplementation(() => {});
  return { listen, log, warn, server };
}

describe('HTTP startup', () => {
  it.each(['start', 'run', 'router'] as const)('binds %s to IPv4 loopback by default', async (entry) => {
    const { listen, log, warn } = captureListener('127.0.0.1');
    const agent = new Agent({ name: 'Local', description: 'Local demo' });
    const runtime = entry === 'router' ? await new Router().mount('/demo', agent).run() : await agent[entry]();
    try {
      expect(listen.mock.calls[0].slice(0, 2)).toEqual([8787, '127.0.0.1']);
      expect(log).toHaveBeenCalledWith(expect.stringContaining('127.0.0.1:41987'));
      expect(log).toHaveBeenCalledWith(expect.stringContaining('anonymous access allowed'));
      expect(warn).not.toHaveBeenCalled();
    } finally {
      await runtime.stop();
    }
  });

  it.each([
    ['0.0.0.0', '0.0.0.0', 'localhost', true],
    ['', '::', 'localhost', true],
    ['0.0.0.1', '0.0.0.1', '0.0.0.1', true],
    ['[::]', '::', 'localhost', true],
    ['[::1]', '::1', '[::1]', false],
    ['worker.example', '192.0.2.10', 'worker.example', true],
    ['localhost', '127.0.0.2', 'localhost', false],
    ['::ffff:127.0.0.1', '::ffff:127.0.0.1', '[::ffff:127.0.0.1]', false],
  ] as const)(
    'reports the actual bind and advertises a usable URL for %s',
    async (host, address, advertised, warns) => {
      const { listen, log, warn } = captureListener(address);
      const agent = new Agent({ name: 'Worker', description: 'Local demo' });
      const runtime = await agent.start({ host, port: 0 });
      try {
        const bind = address.includes(':') ? `[${address}]:41987` : `${address}:41987`;
        expect(listen.mock.calls[0].slice(0, 2)).toEqual([0, host.replace(/^\[|\]$/g, '')]);
        expect(log).toHaveBeenCalledWith(expect.stringContaining(bind));
        expect(runtime.url).toBe(`http://${advertised}:41987`);
        const app = listen.mock.contexts[0] as Express;
        expect(app.locals.a2aCard.supportedInterfaces.map((entry: { url: string }) => entry.url)).toEqual([
          runtime.url,
          runtime.url,
        ]);
        if (warns) expect(warn).toHaveBeenCalledWith(expect.stringContaining(`anonymous requests on ${bind}`));
        else expect(warn).not.toHaveBeenCalled();
      } finally {
        await runtime.stop();
      }
    },
  );

  it('identifies the anonymous mount on a mixed router', async () => {
    const { log, warn } = captureListener('0.0.0.0');
    const key = new APIKeyAuth({ keys: ['test-key'] });
    const router = new Router()
      .mount('/open', new Agent({ name: 'Open', description: 'Demo', auth: new CompositeAuth([key, new NoAuth()]) }))
      .mount('/secure', new Agent({ name: 'Secure', description: 'Demo', auth: key }));
    const runtime = await router.run({ host: '0.0.0.0', port: 0 });
    try {
      expect(runtime.url).toBe('http://localhost:41987');
      expect(log).toHaveBeenCalledWith(expect.stringContaining('listening on 0.0.0.0:41987'));
      expect(log).toHaveBeenCalledWith(expect.stringMatching(/\/secure.*APIKeyAuth/));
      const warnings = warn.mock.calls
        .map(([message]) => message)
        .filter((message) => message.includes('anonymous requests'));
      expect(warnings).toEqual([expect.stringMatching(/0\.0\.0\.0:41987\/open.*APIKeyAuth.*BearerAuth.*OAuth2Auth/)]);
    } finally {
      await runtime.stop();
    }
  });

  it('closes the listener and hooks if startup reporting fails', async () => {
    const { server, log } = captureListener('127.0.0.1');
    const close = vi.spyOn(server, 'close');
    log.mockImplementationOnce(() => {
      throw new Error('output unavailable');
    });
    const shutdown = vi.fn();
    const agent = new Agent({ name: 'Local', description: 'Demo' }).onShutdown(shutdown);
    await expect(agent.run({ port: 0 })).rejects.toThrow('output unavailable');
    expect(close).toHaveBeenCalledOnce();
    expect(shutdown).toHaveBeenCalledOnce();
  });
});

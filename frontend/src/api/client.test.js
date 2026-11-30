import { beforeEach, describe, expect, it, vi } from 'vitest';

const json = (body, status = 200) => Promise.resolve(new Response(JSON.stringify(body), { status }));

describe('api client', () => {
  beforeEach(() => {
    vi.resetModules(); // fresh backend-ready state per test
    vi.useRealTimers();
  });

  it('waits for the backend to wake before requesting data', async () => {
    const calls = [];
    let healthAttempts = 0;
    globalThis.fetch = vi.fn((url) => {
      calls.push(url);
      if (url.endsWith('/health')) {
        healthAttempts += 1;
        return healthAttempts < 2 ? Promise.reject(new TypeError('Failed to fetch')) : json({ status: 'healthy' });
      }
      return json({ ingredients: 935 });
    });

    const { default: api, waitForBackend } = await import('./client');
    const ready = waitForBackend({ pollInterval: 1 }); // start the shared poll
    expect(await api.getStats()).toEqual({ ingredients: 935 });
    await ready;
    // Data was only requested after /health succeeded
    expect(calls.findIndex((u) => u.endsWith('/explore/stats')))
      .toBeGreaterThan(calls.lastIndexOf(calls.find((u) => u.endsWith('/health'))));
  });

  it('does not retry real HTTP errors', async () => {
    globalThis.fetch = vi.fn((url) => (
      url.endsWith('/health') ? json({ status: 'healthy' }) : json({ detail: 'Not found' }, 404)
    ));
    const { default: api } = await import('./client');

    await expect(api.getIngredient('nope')).rejects.toMatchObject({ status: 404 });
    expect(globalThis.fetch.mock.calls.filter(([u]) => u.includes('/ingredients/nope'))).toHaveLength(1);
  });

  it('retries once after a network failure', async () => {
    let dataAttempts = 0;
    globalThis.fetch = vi.fn((url) => {
      if (url.endsWith('/health')) return json({ status: 'healthy' });
      dataAttempts += 1;
      return dataAttempts === 1 ? Promise.reject(new TypeError('Failed to fetch')) : json({ id: 'basil' });
    });
    const { default: api } = await import('./client');

    expect(await api.getIngredient('basil')).toEqual({ id: 'basil' });
    expect(dataAttempts).toBe(2);
  });
});

import assert from 'node:assert/strict';
import { beforeEach, test } from 'node:test';

const storage = new Map();
globalThis.localStorage = {
    getItem: (key) => storage.get(key) ?? null,
    setItem: (key, value) => storage.set(key, value),
    removeItem: (key) => storage.delete(key),
};
globalThis.window = { location: { origin: 'http://localhost:8000' } };

const { apiGet, apiPost, closePosition, feedConnection, getApiToken, setApiToken } = await import(
    '../src/api/client.js'
);

let calls;
const reply = (body, status = 200) => {
    globalThis.fetch = async (url, options) => {
        calls.push({ url, ...options });
        return new Response(typeof body === 'string' ? body : JSON.stringify(body), { status });
    };
};

beforeEach(() => {
    storage.clear();
    calls = [];
});

test('requests stay on the same origin and carry the token only when one is set', async () => {
    reply({ ok: true });
    await apiGet('/api/status');
    setApiToken('  secret  ');
    await apiPost('/api/kill-switch', { action: 'trigger' });
    assert.equal(calls[0].url, '/api/status');
    assert.equal(calls[0].headers.Authorization, undefined);
    assert.equal(calls[1].headers.Authorization, 'Bearer secret');
    assert.equal(calls[1].headers['Content-Type'], 'application/json');
    assert.equal(calls[1].body, '{"action":"trigger"}');
});

test('errors keep the status and explain themselves', async () => {
    reply({ detail: 'Position already open' }, 400);
    await assert.rejects(apiGet('/x'), { message: 'Position already open', status: 400 });
    reply({ detail: [{ loc: ['body', 'days'], msg: 'too small' }] }, 422);
    await assert.rejects(apiGet('/x'), { message: 'days: too small', status: 422 });
    reply('<html>bad gateway</html>', 502);
    await assert.rejects(apiGet('/x'), { message: 'Request failed (502)', status: 502 });
});

test('closing a position is one POST without a body', async () => {
    reply({ ok: true });
    await closePosition('crypto', 'BTC/USD', 'alpaca_paper');
    assert.equal(calls[0].url, '/api/positions/crypto/BTC%2FUSD/close?execution_mode=alpaca_paper');
    assert.equal(calls[0].method, 'POST');
    assert.equal(calls[0].body, undefined);
});

test('the feed follows the page origin and passes the token as a subprotocol', () => {
    assert.deepEqual(feedConnection('stocks'), {
        url: 'ws://localhost:8000/ws/stocks?stream=delta',
        protocols: ['quantivision'],
    });
    setApiToken('töken?>');
    window.location.origin = 'https://desk.example';
    const { url, protocols } = feedConnection('crypto');
    assert.equal(url, 'wss://desk.example/ws/crypto?stream=delta');
    const encoded = protocols[1].slice('token.'.length);
    assert.match(encoded, /^[A-Za-z0-9_-]+$/);
    assert.equal(Buffer.from(encoded, 'base64url').toString(), 'töken?>');
});

test('an empty token is forgotten', () => {
    setApiToken('secret');
    setApiToken('   ');
    assert.equal(getApiToken(), '');
});

/**
 * Access to the dashboard API.
 *
 * The page and the API share an origin by default (FastAPI serves the build,
 * and Vite proxies /api and /ws during development). Set VITE_API_BASE at build
 * time when the API lives elsewhere, e.g. https://desk.example.
 */

const API_BASE = (import.meta.env?.VITE_API_BASE ?? '').replace(/\/+$/, '');
const TOKEN_KEY = 'quantivision.apiToken';
const FEED_PROTOCOL = 'quantivision';

export class ApiError extends Error {
    constructor(message, status) {
        super(message);
        this.name = 'ApiError';
        this.status = status;
    }
}

export const getApiToken = () => localStorage.getItem(TOKEN_KEY) ?? '';

export const setApiToken = (token) => {
    const clean = token.trim();
    if (clean) localStorage.setItem(TOKEN_KEY, clean);
    else localStorage.removeItem(TOKEN_KEY);
};

/** FastAPI sends a string for its own errors and a list for validation errors. */
const errorMessage = (body, status) => {
    const detail = body?.detail;
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail)) {
        return detail.map(({ loc = [], msg }) => `${loc.at(-1) ?? 'request'}: ${msg}`).join('; ');
    }
    return `Request failed (${status})`;
};

const request = async (path, options = {}) => {
    const token = getApiToken();
    const resp = await fetch(`${API_BASE}${path}`, {
        ...options,
        headers: {
            ...options.headers,
            ...(token && { Authorization: `Bearer ${token}` }),
        },
    });
    const body = await resp.json().catch(() => null);
    if (!resp.ok) throw new ApiError(errorMessage(body, resp.status), resp.status);
    return body;
};

/** GET a JSON resource. Throws ApiError with a readable message on any failure. */
export const apiGet = (path, options) => request(path, options);

/** POST an optional JSON body. Throws ApiError with a readable message on any failure. */
export const apiPost = (path, payload, options = {}) =>
    request(path, {
        ...options,
        method: 'POST',
        ...(payload !== undefined && {
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
        }),
    });

export const closePosition = (market, symbol, executionMode = 'local') =>
    apiPost(`/api/positions/${market}/${encodeURIComponent(symbol)}/close?execution_mode=${executionMode}`);

/** Address and subprotocols of a market's live feed. */
export const feedConnection = (market) => {
    const url = new URL(`${API_BASE || window.location.origin}/ws/${market}`);
    url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:';
    url.searchParams.set('stream', 'delta');
    const token = getApiToken();
    return {
        url: url.href,
        // Browsers cannot set headers on a WebSocket, so the token travels as a subprotocol
        protocols: token ? [FEED_PROTOCOL, `token.${base64Url(token)}`] : [FEED_PROTOCOL],
    };
};

const base64Url = (text) =>
    btoa(String.fromCharCode(...new TextEncoder().encode(text)))
        .replaceAll('+', '-')
        .replaceAll('/', '_')
        .replace(/=+$/, '');

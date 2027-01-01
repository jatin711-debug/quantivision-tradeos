/**
 * ApiTokenForm — Stores the API token for this browser and reconnects with it
 */

import { useState } from 'react';
import { KeyRound } from 'lucide-react';
import { getApiToken, setApiToken } from '../api/client';

export const ApiTokenForm = () => {
    const [token, setToken] = useState(getApiToken);

    const handleSubmit = (e) => {
        e.preventDefault();
        setApiToken(token);
        // Every open request and feed still uses the old token
        window.location.reload();
    };

    return (
        <form onSubmit={handleSubmit} className="flex items-center gap-2">
            <input
                type="password"
                value={token}
                onChange={(e) => setToken(e.target.value)}
                placeholder="DASHBOARD_API_TOKEN"
                aria-label="API token"
                autoComplete="off"
                className="terminal-input flex-1 font-mono"
            />
            <button type="submit" className="btn btn-ghost py-1.5">
                <KeyRound className="w-3.5 h-3.5" />
                Save
            </button>
        </form>
    );
};

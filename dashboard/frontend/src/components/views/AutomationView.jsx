import { useState } from 'react';
import { useDispatch, useSelector } from 'react-redux';
import { Bot, Check, Clock3, Minus, Pause, Play, ShieldCheck } from 'lucide-react';
import {
    selectActiveSymbol, selectCoins, selectGlobalStats, selectMarketType, setActiveSymbol,
} from '../../store/tradingSlice';

const muted = { color: 'var(--text-muted)' };
const filters = [
    ['adaptive', 'All regimes'], ['trend', 'Trend only'],
    ['range', 'Range only'], ['breakout', 'High-volatility breakout'],
];

const utc = (sec) => sec ? new Date(sec * 1000).toISOString().slice(11, 19) : '—';
const countdown = (row, now) => {
    if (!row?.next_evaluation || row.stale || !now) return '—';
    const seconds = row.next_evaluation - now;
    if (seconds <= 0) return 'Awaiting close';
    return [Math.floor(seconds / 60), seconds % 60].map(n => String(n).padStart(2, '0')).join(':');
};

const Status = ({ value = 'unknown' }) => {
    const color = ({
        enabled: 'success', long: 'success', short: 'danger', halted: 'danger',
        stale: 'warning', blocked: 'warning', cooldown: 'warning', waiting: 'primary',
    })[value] || 'neutral';
    return <span className={`pill pill-${color}`}>{value}</span>;
};

function Controls({ market, stats, onViewChange }) {
    const { automation: cfg, killSwitchActive: halted, autoTradeEnabled: enabled } = stats;
    const [mode, setMode] = useState(cfg.strategy);
    const [tf, setTf] = useState(cfg.timeframe);
    const [risk, setRisk] = useState(String(cfg.risk_pct));
    const [confirm, setConfirm] = useState(false);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState('');
    const dirty = mode !== cfg.strategy || tf !== cfg.timeframe || Number(risk) !== cfg.risk_pct;
    const scope = market === 'stocks' ? 'stock' : 'crypto';

    const submit = async (changes) => {
        if (busy) return;
        setBusy(true);
        setError('');
        try {
            const res = await fetch('http://localhost:8000/api/automation', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ market, ...changes }), signal: AbortSignal.timeout(10000),
            });
            const body = await res.json();
            if (!res.ok || !body.ok || body.market !== market) {
                throw new Error(typeof body.detail === 'string' ? body.detail : 'Unable to change paper settings');
            }
            setConfirm(false);
        } catch (err) {
            setError(err.message);
        } finally {
            setBusy(false);
        }
    };

    return (
        <div className="surface-panel p-4 space-y-3">
            <div className="flex items-center justify-between gap-2 flex-wrap">
                <div>
                    <div className="flex items-center gap-2 mb-1">
                        <Bot className="w-4 h-4" />
                        <h1 className="text-sm font-semibold">Paper Automation</h1>
                        <span className="pill pill-neutral">Local sim</span>
                        <Status value={halted ? 'halted' : enabled ? 'enabled' : 'paused'} />
                    </div>
                    <p className="text-xs" style={muted}>
                        Applies to every {scope} symbol on this server. No orders go to a broker.
                    </p>
                </div>
                {halted ? (
                    <button className="btn btn-ghost" onClick={() => onViewChange('positions')}>Manage halt</button>
                ) : enabled ? (
                    <button className="btn btn-ghost" disabled={busy} onClick={() => submit({ enabled: false })}>
                        <Pause className="w-3.5 h-3.5" /> Pause entries
                    </button>
                ) : confirm ? (
                    <div className="flex gap-2 items-center">
                        <button className="btn btn-ghost" disabled={busy} onClick={() => setConfirm(false)}>Cancel</button>
                        <button className="btn btn-success" disabled={busy || dirty} onClick={() => submit({ enabled: true })}>
                            Confirm {scope} automation
                        </button>
                    </div>
                ) : (
                    <button
                        className="btn btn-success"
                        disabled={busy || dirty}
                        title={dirty ? 'Save settings before enabling entries' : undefined}
                        onClick={() => setConfirm(true)}
                    >
                        <Play className="w-3.5 h-3.5" /> Enable entries
                    </button>
                )}
            </div>
            <form onSubmit={e => {
                e.preventDefault();
                if (!enabled && dirty) submit({ strategy: mode, timeframe: tf, risk_pct: Number(risk) });
            }}>
                <fieldset className="flex flex-wrap gap-3 items-end" disabled={enabled || halted || busy || confirm}>
                    <label className="flex flex-col gap-1 text-[11px]" style={muted}>
                        Adaptive regime
                        <select className="terminal-select" value={mode} onChange={e => setMode(e.target.value)}>
                            {filters.map(([id, label]) => <option key={id} value={id}>{label}</option>)}
                        </select>
                    </label>
                    <label className="flex flex-col gap-1 text-[11px]" style={muted}>
                        Signal candle
                        <select className="terminal-select" value={tf} onChange={e => setTf(e.target.value)}>
                            {(market === 'crypto' ? ['1m', '5m', '15m'] : ['5m', '15m']).map(t => <option key={t}>{t}</option>)}
                        </select>
                    </label>
                    <label className="flex flex-col gap-1 text-[11px]" style={muted}>
                        Risk per trade (%)
                        <input className="terminal-input w-28 font-mono" type="number" min="0.01" max="1" step="0.01"
                            required value={risk} onChange={e => setRisk(e.target.value)} />
                    </label>
                    <button className="btn btn-ghost" type="submit" disabled={!dirty}>Save settings</button>
                </fieldset>
            </form>
            <p className="text-[11px] flex gap-1.5 items-center" style={muted}>
                <ShieldCheck className="w-3.5 h-3.5 shrink-0" />
                {enabled ? 'Pause to edit settings. ' : 'Settings persist across restarts. '}
                Protective exits stay active while paused. Time stops count 96 completed {cfg.native_timeframe} bars.
            </p>
            {error && <div role="alert" className="text-xs price-down">{error}</div>}
        </div>
    );
}

export default function AutomationView({ onViewChange }) {
    const dispatch = useDispatch();
    const market = useSelector(selectMarketType);
    const stats = useSelector(selectGlobalStats);
    const coins = useSelector(selectCoins);
    const symbol = useSelector(selectActiveSymbol);
    const events = useSelector(state => state.trading.decisions);
    const now = useSelector(state => state.trading.serverTime);
    const selected = coins[symbol]?.automation;
    const cfg = stats.automation;
    if (!cfg || stats.autoTradeEnabled === null) {
        return <div className="surface-panel p-4 text-xs">Waiting for a dashboard server with paper automation support.</div>;
    }
    return (
        <div className="h-full space-y-3 overflow-y-auto pr-0.5">
            <Controls key={JSON.stringify(cfg)} market={market} stats={stats} onViewChange={onViewChange} />
            <div className="grid grid-cols-1 xl:grid-cols-3 gap-3">
                <section className="surface-panel xl:col-span-2 min-w-0">
                    <div className="panel-header">
                        <h2 className="panel-title">Monitored symbols</h2>
                        <span className="text-[11px] flex gap-1.5 items-center" style={muted}>
                            <Clock3 className="w-3 h-3" /> Signal checks · {cfg.timeframe} closes
                        </span>
                    </div>
                    <div className="overflow-x-auto">
                        <table className="data-table">
                            <thead><tr>
                                <th>Symbol</th><th>State</th><th>Last check UTC</th><th>Next check</th><th>Reason</th>
                            </tr></thead>
                            <tbody>
                                {Object.entries(coins).map(([sym, q]) => (
                                    <tr key={sym} style={sym === symbol ? { background: 'var(--bg-active)' } : undefined}>
                                        <td>
                                            <button className="font-mono font-semibold hover:underline"
                                                aria-pressed={sym === symbol} onClick={() => dispatch(setActiveSymbol(sym))}>
                                                {sym}
                                            </button>
                                        </td>
                                        <td><Status value={q.automation?.status} /></td>
                                        <td className="font-mono">{utc(q.automation?.last_evaluation)}</td>
                                        <td className="font-mono">{countdown(q.automation, now)}</td>
                                        <td style={{ whiteSpace: 'normal', minWidth: 145 }}>{q.automation?.reason}</td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                    <p className="p-3 text-[11px]" style={muted}>
                        The timer counts down to the next candle close. Entries also require a matching signal and a risk check.
                        {market === 'stocks' && ' Stock candles are checked about once a minute.'}
                    </p>
                </section>
                <section className="surface-panel min-w-0">
                    <div className="panel-header">
                        <h2 className="panel-title">{symbol} · Last check</h2>
                        <span className="text-[11px] font-mono" style={muted}>{selected?.regime?.replaceAll('_', ' ')}</span>
                    </div>
                    <div className="p-3 space-y-2.5 text-xs">
                        <p>{selected?.reason}</p>
                        {selected?.bars < selected?.warmup && (
                            <p className="font-mono" style={muted}>Warmup {selected.bars} / {selected.warmup} closed candles</p>
                        )}
                        {Object.entries(selected?.checks || {}).map(([label, passed]) => (
                            <div className="flex items-center justify-between gap-2" key={label}>
                                <span style={muted}>{label}</span>
                                <span className="flex items-center gap-1 text-[11px]" style={{ color: passed ? 'var(--accent-success)' : 'var(--accent-warning)' }}>
                                    {passed ? <Check size={13} /> : <Minus size={13} />}{passed ? 'Pass' : 'Wait'}
                                </span>
                            </div>
                        ))}
                        <button className="btn btn-ghost text-[11px]" onClick={() => onViewChange('dashboard')}>Open chart</button>
                    </div>
                </section>
            </div>
            <section className="surface-panel">
                <div className="panel-header">
                    <h2 className="panel-title">Decision history · UTC</h2>
                    <span style={muted} className="text-[11px]">Latest 24 events this session</span>
                </div>
                {events.length === 0
                    ? <p className="p-4 text-xs" style={muted}>No decisions recorded this session.</p>
                    : <div className="overflow-x-auto"><table className="data-table">
                        <thead><tr><th>Time</th><th>Symbol</th><th>Decision</th><th>Reason</th></tr></thead>
                        <tbody>{events.map((event, i) => (
                            <tr key={`${event.at}-${event.symbol}-${i}`}>
                                <td className="font-mono">{utc(event.at)}</td>
                                <td className="font-mono">{event.symbol}</td>
                                <td><Status value={event.status} /></td>
                                <td style={{ whiteSpace: 'normal' }}>{event.reason}</td>
                            </tr>
                        ))}</tbody>
                    </table></div>}
            </section>
        </div>
    );
}

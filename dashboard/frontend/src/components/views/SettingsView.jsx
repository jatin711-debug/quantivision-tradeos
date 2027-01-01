/**
 * SettingsView — Broker Connections (Alpaca / Binance), Dry-Run Rebalance & Workspace Preferences
 */

import { useState, useEffect, useCallback } from 'react';
import { useSelector, useDispatch } from 'react-redux';
import {
    Settings,
    RefreshCw,
    Play,
    Loader2,
    CheckCircle2,
    XCircle,
    Sun,
    Moon,
    Contrast,
    Server,
    ExternalLink,
} from 'lucide-react';
import { apiGet, apiPost } from '../../api/client';
import { ApiTokenForm } from '../ApiTokenForm';
import { QuantiVisionMark } from '../BrandLogo';
import { selectTheme, setTheme } from '../../store/themeSlice';
import { selectGlobalStats } from '../../store/tradingSlice';
import { selectViewTimeframe, setViewTimeframe, selectTimeframes } from '../../store/uiSlice';

export const SettingsView = ({ onViewChange }) => {
    const dispatch = useDispatch();
    const theme = useSelector(selectTheme);
    const stats = useSelector(selectGlobalStats);
    const timeframe = useSelector(selectViewTimeframe);
    const timeframes = useSelector(selectTimeframes);

    const [brokers, setBrokers] = useState(null);
    const [statusInfo, setStatusInfo] = useState(null);
    const [loadingBrokers, setLoadingBrokers] = useState(false);

    const [rebalBroker, setRebalBroker] = useState('alpaca');
    const [rebalSymbols, setRebalSymbols] = useState('AAPL,MSFT,NVDA,AMZN,GOOGL,SPY');
    const [rebalUseMl, setRebalUseMl] = useState(true);
    const [rebalLoading, setRebalLoading] = useState(false);
    const [rebalOutput, setRebalOutput] = useState(null);

    const fetchStatus = useCallback(async () => {
        setLoadingBrokers(true);
        try {
            const [nextBrokers, nextStatus] = await Promise.all([
                apiGet('/api/live/brokers'),
                apiGet('/api/status'),
            ]);
            setBrokers(nextBrokers);
            setStatusInfo(nextStatus);
        } catch {
            // ignore network errors
        } finally {
            setLoadingBrokers(false);
        }
    }, []);

    useEffect(() => {
        fetchStatus();
    }, [fetchStatus]);

    const handleBrokerSwitch = (broker) => {
        setRebalBroker(broker);
        setRebalSymbols(
            broker === 'alpaca'
                ? 'AAPL,MSFT,NVDA,AMZN,GOOGL,SPY'
                : 'BTCUSDT,ETHUSDT,SOLUSDT,BNBUSDT,XRPUSDT,AVAXUSDT'
        );
    };

    const runDryRunRebalance = async () => {
        setRebalLoading(true);
        setRebalOutput(null);
        try {
            const syms = rebalSymbols
                .split(',')
                .map((s) => s.trim().toUpperCase())
                .filter(Boolean);
            const shorts = rebalBroker === 'binance';
            const data = await apiPost('/api/live/rebalance', {
                broker: rebalBroker,
                symbols: syms,
                timeframe: '1d',
                top_k_long: 3,
                bottom_k_short: shorts ? 2 : 0,
                allow_shorting: shorts,
                use_ml: rebalUseMl,
                dry_run: true,
            });
            setRebalOutput({ ok: true, data });
        } catch (err) {
            setRebalOutput({ ok: false, error: err.message });
        } finally {
            setRebalLoading(false);
        }
    };

    return (
        <div className="h-full flex flex-col gap-3 overflow-y-auto pr-0.5">
            <div className="surface-panel p-3 flex items-center justify-between">
                <div className="flex items-center gap-2.5">
                    <Settings className="w-4 h-4" style={{ color: 'var(--accent-primary)' }} />
                    <div>
                        <h1 className="text-sm font-semibold">Brokers, Engine &amp; Workspace Settings</h1>
                        <p className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                            Configure appearance, inspect NautilusTrader daemon status &amp; preview Alpaca/Binance rebalances
                        </p>
                    </div>
                </div>
                <button onClick={fetchStatus} disabled={loadingBrokers} className="btn btn-ghost py-1.5">
                    <RefreshCw className={`w-3.5 h-3.5 ${loadingBrokers ? 'animate-spin' : ''}`} />
                    Refresh Status
                </button>
            </div>

            {/* Workspace Preferences + Engine Daemon */}
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
                <div className="surface-panel p-3.5 space-y-3">
                    <div className="panel-title">Workspace Preferences</div>

                    <div className="flex items-center justify-between py-2" style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                        <div>
                            <div className="text-xs font-medium">Color Theme</div>
                            <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                                Pitch Black &amp; Silver, Slate Dark, or Paper Light
                            </div>
                        </div>
                        <div className="segmented-control">
                            <button
                                onClick={() => dispatch(setTheme('black'))}
                                className={`segmented-btn ${theme === 'black' ? 'active' : ''}`}
                            >
                                <Contrast className="w-3.5 h-3.5" /> Black
                            </button>
                            <button
                                onClick={() => dispatch(setTheme('dark'))}
                                className={`segmented-btn ${theme === 'dark' ? 'active' : ''}`}
                            >
                                <Moon className="w-3.5 h-3.5" /> Slate
                            </button>
                            <button
                                onClick={() => dispatch(setTheme('light'))}
                                className={`segmented-btn ${theme === 'light' ? 'active' : ''}`}
                            >
                                <Sun className="w-3.5 h-3.5" /> Light
                            </button>
                        </div>
                    </div>

                    <div className="flex items-center justify-between py-2" style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                        <div>
                            <div className="text-xs font-medium">Default Chart Timeframe</div>
                            <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                                Aggregation window for live streaming bars
                            </div>
                        </div>
                        <div className="segmented-control">
                            {timeframes.map((tf) => (
                                <button
                                    key={tf}
                                    onClick={() => dispatch(setViewTimeframe(tf))}
                                    className={`segmented-btn font-mono text-[11px] px-2 ${timeframe === tf ? 'active' : ''}`}
                                >
                                    {tf}
                                </button>
                            ))}
                        </div>
                    </div>

                    <div className="flex items-center justify-between gap-4 py-2" style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                        <div>
                            <div className="text-xs font-medium">API Token</div>
                            <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                                Needed when the server sets DASHBOARD_API_TOKEN. Kept in this browser
                            </div>
                        </div>
                        <ApiTokenForm />
                    </div>

                    <div className="flex items-center justify-between py-1">
                        <div>
                            <div className="text-xs font-medium">Paper Auto-Execution</div>
                            <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                                Review local entries, signal rules and risk per trade
                            </div>
                        </div>
                        <button
                            onClick={() => onViewChange('automation')}
                            className={`btn py-1 text-xs ${stats.autoTradeEnabled ? 'btn-success' : 'btn-ghost'}`}
                        >
                            {stats.autoTradeEnabled === null ? 'Offline' : stats.killSwitchActive ? 'Halted'
                                : stats.autoTradeEnabled ? 'Enabled · Manage' : 'Paused · Manage'}
                        </button>
                    </div>
                </div>

                {/* Engine & Broker Status */}
                <div className="surface-panel p-3.5 space-y-3">
                    <div className="flex items-center justify-between">
                        <span className="panel-title">Engine &amp; Broker Connectivity</span>
                        <span className="pill pill-success inline-flex items-center gap-1">
                            <Server className="w-3 h-3" /> {statusInfo?.engine || 'NautilusTrader-Hybrid'}
                        </span>
                    </div>

                    <div className="grid grid-cols-2 gap-2 text-xs">
                        {['alpaca', 'binance'].map((name) => {
                            const info = brokers?.[name] || {};
                            const isConn = Boolean(info.connected);
                            return (
                                <div key={name} className="surface-subtle p-2.5 space-y-1">
                                    <div className="flex items-center justify-between">
                                        <span className="font-semibold capitalize">{name}</span>
                                        {isConn ? (
                                            <CheckCircle2 className="w-3.5 h-3.5 price-up" />
                                        ) : (
                                            <XCircle className="w-3.5 h-3.5" style={{ color: 'var(--text-muted)' }} />
                                        )}
                                    </div>
                                    <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                                        {isConn
                                            ? `Equity: $${Number(info.equity || info.balance || 0).toLocaleString()}`
                                            : info.error || 'No API keys in .env (Paper/Public mode active)'}
                                    </div>
                                </div>
                            );
                        })}
                    </div>

                    <div className="grid grid-cols-3 gap-2 text-[11px]">
                        <div className="surface-subtle p-2">
                            <div style={{ color: 'var(--text-muted)' }}>Uptime</div>
                            <div className="font-mono font-semibold mt-0.5">
                                {statusInfo ? `${Math.floor(statusInfo.uptime_seconds / 60)}m ${statusInfo.uptime_seconds % 60}s` : '--'}
                            </div>
                        </div>
                        <div className="surface-subtle p-2">
                            <div style={{ color: 'var(--text-muted)' }}>O(1) Indicators</div>
                            <div className="font-mono font-semibold mt-0.5">{statusInfo?.indicators_count || 32}</div>
                        </div>
                        <div className="surface-subtle p-2">
                            <div style={{ color: 'var(--text-muted)' }}>Risk Cap</div>
                            <div className="font-mono font-semibold mt-0.5">
                                {stats.maxDrawdownLimitPct}% DD / {stats.maxDailyLossLimitPct}% Day
                            </div>
                        </div>
                    </div>
                </div>
            </div>

            {/* Dry-Run Portfolio Rebalance Preview */}
            <div className="surface-panel p-3.5 space-y-3">
                <div className="flex items-center justify-between flex-wrap gap-2">
                    <div>
                        <div className="panel-title">Live Broker Portfolio Rebalance (Dry-Run Preview)</div>
                        <p className="text-[11px] mt-0.5" style={{ color: 'var(--text-muted)' }}>
                            Computes cross-sectional target weights &amp; order diffs without submitting live orders
                        </p>
                    </div>
                    <div className="flex items-center gap-2 flex-wrap">
                        <select
                            value={rebalBroker}
                            onChange={(e) => handleBrokerSwitch(e.target.value)}
                            className="terminal-select"
                        >
                            <option value="alpaca">Alpaca (US Equities)</option>
                            <option value="binance">Binance (Crypto)</option>
                        </select>
                        <input
                            value={rebalSymbols}
                            onChange={(e) => setRebalSymbols(e.target.value)}
                            className="terminal-input w-64 font-mono uppercase"
                        />
                        <label className="flex items-center gap-1.5 text-xs" style={{ color: 'var(--text-secondary)' }}>
                            <input
                                type="checkbox"
                                checked={rebalUseMl}
                                onChange={(e) => setRebalUseMl(e.target.checked)}
                            />
                            Purged ML
                        </label>
                        <button
                            onClick={runDryRunRebalance}
                            disabled={rebalLoading}
                            className="btn btn-primary py-1.5"
                        >
                            {rebalLoading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Play className="w-3.5 h-3.5" />}
                            Preview Rebalance
                        </button>
                    </div>
                </div>

                {rebalOutput && (
                    <div
                        className="p-3 rounded-md font-mono text-[11px] overflow-auto max-h-60"
                        style={{
                            background: 'var(--bg-tertiary)',
                            border: '1px solid var(--border-subtle)',
                            color: rebalOutput.ok ? 'var(--text-primary)' : 'var(--accent-danger)',
                        }}
                    >
                        <pre>{rebalOutput.ok ? JSON.stringify(rebalOutput.data, null, 2) : rebalOutput.error}</pre>
                    </div>
                )}
            </div>

            {/* Credits & Attribution */}
            <div className="surface-panel p-3.5 flex items-center justify-between flex-wrap gap-3">
                <div className="flex items-center gap-3">
                    <QuantiVisionMark size={32} />
                    <div>
                        <div className="text-xs font-semibold" style={{ color: 'var(--text-primary)' }}>
                            QuantiVision Terminal
                        </div>
                        <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                            Quantitative Research &amp; Execution Systems · Credits to QuantiVision
                        </div>
                    </div>
                </div>

                <a
                    href="https://www.quantivision.ca/"
                    target="_blank"
                    rel="noopener noreferrer"
                    className="btn btn-ghost py-1.5 text-xs"
                >
                    <span>quantivision.ca</span>
                    <ExternalLink className="w-3.5 h-3.5" />
                </a>
            </div>
        </div>
    );
};

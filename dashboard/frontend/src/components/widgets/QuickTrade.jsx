/**
 * QuickTrade — Institutional Order Ticket
 * Supports BOTH:
 * - Local Sim (SQLite-persisted PaperExecutionLedger with ATR risk-sizing)
 * - Alpaca Paper (Live routing to paper-api.alpaca.markets with live equity/positions/orders)
 */

import { useState, useEffect, useCallback } from 'react';
import { useSelector, useDispatch } from 'react-redux';
import { ArrowUpRight, ArrowDownRight, X, CheckCircle2, AlertCircle, Loader2, RefreshCw, Database, Cloud } from 'lucide-react';
import { selectActiveCoinData, selectActiveSymbol, selectMarketType, selectGlobalStats } from '../../store/tradingSlice';
import { selectExecutionMode, setExecutionMode } from '../../store/uiSlice';
import { formatPrice, formatSignedCurrency, normalizeSignal } from '../ui';

const API_BASE = 'http://localhost:8000';

const toAlpacaPositionSym = (market, sym) => {
    const s = String(sym || '').toUpperCase();
    if (market === 'crypto') {
        if (s.endsWith('USDT')) return `${s.slice(0, -4)}USD`;
        return s.replace('/', '');
    }
    return s;
};

export const QuickTrade = ({ sendMessage }) => {
    const dispatch = useDispatch();
    const activeSymbol = useSelector(selectActiveSymbol);
    const activeCoin = useSelector(selectActiveCoinData);
    const marketType = useSelector(selectMarketType);
    const stats = useSelector(selectGlobalStats);
    const executionMode = useSelector(selectExecutionMode);

    const [submitting, setSubmitting] = useState(null); // 'LONG' | 'SHORT' | 'CLOSE' | null
    const [feedback, setFeedback] = useState(null); // { ok: bool, text: string }
    const [notionalUsd, setNotionalUsd] = useState(2000);
    const [alpacaState, setAlpacaState] = useState(null);
    const [loadingAlpaca, setLoadingAlpaca] = useState(false);

    const price = activeCoin?.price || 0;
    const localPos = (activeCoin?.positions || [])[0] || null;
    const indicators = activeCoin?.indicators || {};
    const { regime } = normalizeSignal(activeCoin);
    const displaySymbol = marketType === 'stocks' ? activeSymbol : activeSymbol?.replace('USDT', '');

    const fetchAlpacaState = useCallback(async () => {
        setLoadingAlpaca(true);
        try {
            const resp = await fetch(`${API_BASE}/api/live/alpaca/state`);
            if (resp.ok) {
                const data = await resp.json();
                setAlpacaState(data);
            }
        } catch {
            // ignore transient network errors
        } finally {
            setLoadingAlpaca(false);
        }
    }, []);

    useEffect(() => {
        if (executionMode === 'alpaca_paper') {
            fetchAlpacaState();
        }
    }, [executionMode, activeSymbol, marketType, fetchAlpacaState]);

    const alpacaPosSym = toAlpacaPositionSym(marketType, activeSymbol);
    const alpacaPos = (alpacaState?.positions || []).find(
        (p) => String(p.symbol || '').toUpperCase().replace('/', '') === alpacaPosSym
    ) || null;
    const alpacaOpenOrders = alpacaState?.open_orders || [];

    const isAlpaca = executionMode === 'alpaca_paper';
    const shortDisabledOnAlpacaCrypto = isAlpaca && marketType === 'crypto';

    const executeOrder = async (side) => {
        setSubmitting(side);
        setFeedback(null);
        try {
            const payload = {
                market: marketType,
                symbol: activeSymbol,
                side,
                execution_mode: executionMode,
            };
            if (isAlpaca) {
                payload.notional_usd = Math.max(10, Number(notionalUsd) || 2000);
            }
            const resp = await fetch(`${API_BASE}/api/trade/manual`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload),
            });
            const data = await resp.json();
            if (!resp.ok) {
                throw new Error(data.detail || 'Order rejected');
            }
            if (isAlpaca) {
                const ord = data.alpaca_order || {};
                setFeedback({
                    ok: true,
                    text: `Alpaca Paper ${ord.side || side} ${ord.qty} ${ord.symbol} (${ord.status || 'submitted'})`,
                });
                setTimeout(fetchAlpacaState, 600);
            } else {
                setFeedback({
                    ok: true,
                    text: `Opened ${side} ${displaySymbol} @ ${formatPrice(data.position?.entry_price || price)} (saved to SQLite)`,
                });
                sendMessage?.({ action: 'switch_symbol', symbol: activeSymbol });
            }
        } catch (err) {
            setFeedback({ ok: false, text: err.message });
        } finally {
            setSubmitting(null);
        }
    };

    const closePosition = async () => {
        setSubmitting('CLOSE');
        setFeedback(null);
        try {
            const url = isAlpaca
                ? `${API_BASE}/api/positions/${marketType}/${activeSymbol}/close?execution_mode=alpaca_paper`
                : `${API_BASE}/api/positions/${marketType}/${activeSymbol}/close`;
            const resp = await fetch(url, { method: 'POST' });
            const data = await resp.json();
            if (!resp.ok) {
                throw new Error(data.detail || 'Close failed');
            }
            if (isAlpaca) {
                setFeedback({ ok: true, text: `Submitted Alpaca Paper liquidation for ${alpacaPosSym}` });
                setTimeout(fetchAlpacaState, 600);
            } else {
                setFeedback({
                    ok: true,
                    text: `Closed ${displaySymbol} (${formatSignedCurrency(data.trade?.pnl ?? 0)}) · saved to SQLite`,
                });
                sendMessage?.({ action: 'switch_symbol', symbol: activeSymbol });
            }
        } catch (err) {
            setFeedback({ ok: false, text: err.message });
        } finally {
            setSubmitting(null);
        }
    };

    return (
        <div className="surface-panel">
            <div className="panel-header">
                <span className="panel-title">Order Ticket</span>
                <span className="font-mono text-xs font-semibold" style={{ color: 'var(--text-primary)' }}>
                    {displaySymbol}
                </span>
            </div>

            <div className="p-3 space-y-2.5">
                {/* Execution Venue Selector: Local Sim (SQLite) vs Live Alpaca Paper */}
                <div className="flex items-center justify-between gap-2">
                    <div className="segmented-control flex-1 grid grid-cols-2">
                        <button
                            onClick={() => {
                                dispatch(setExecutionMode('local'));
                                setFeedback(null);
                            }}
                            className={`segmented-btn flex items-center justify-center gap-1 text-[10px] py-1 ${!isAlpaca ? 'active' : ''}`}
                            title="Local PaperExecutionLedger persisted to SQLite"
                        >
                            <Database className="w-3 h-3" />
                            <span>Local Sim</span>
                        </button>
                        <button
                            onClick={() => {
                                dispatch(setExecutionMode('alpaca_paper'));
                                setFeedback(null);
                            }}
                            className={`segmented-btn flex items-center justify-center gap-1 text-[10px] py-1 ${isAlpaca ? 'active' : ''}`}
                            title="Route real paper orders directly to Alpaca Paper API"
                        >
                            <Cloud className="w-3 h-3" />
                            <span>Alpaca Paper</span>
                        </button>
                    </div>
                    {isAlpaca && (
                        <button
                            onClick={fetchAlpacaState}
                            disabled={loadingAlpaca}
                            className="p-1.5 rounded hover:bg-white/5"
                            style={{ color: 'var(--text-muted)' }}
                            title="Refresh Alpaca Paper account & positions"
                        >
                            <RefreshCw className={`w-3.5 h-3.5 ${loadingAlpaca ? 'animate-spin' : ''}`} />
                        </button>
                    )}
                </div>

                {/* Live Alpaca Paper Account Banner when Alpaca Mode is active */}
                {isAlpaca && (
                    <div
                        className="p-2 rounded-md text-[11px] space-y-1"
                        style={{
                            background: 'var(--bg-tertiary)',
                            border: '1px solid var(--border-subtle)',
                        }}
                    >
                        {alpacaState?.connected ? (
                            <>
                                <div className="flex items-center justify-between">
                                    <span style={{ color: 'var(--text-muted)' }}>
                                        Alpaca {alpacaState.account?.account_number || 'Paper'}
                                    </span>
                                    <span className="font-mono font-semibold price-up">
                                        ${Number(alpacaState.account?.equity || 0).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                                    </span>
                                </div>
                                <div className="flex items-center justify-between text-[10px]" style={{ color: 'var(--text-muted)' }}>
                                    <span>Positions: {alpacaState.positions?.length || 0}</span>
                                    <span>Open Orders: {alpacaOpenOrders.length}</span>
                                </div>
                            </>
                        ) : (
                            <div className="text-[10px]" style={{ color: 'var(--accent-warning)' }}>
                                {alpacaState?.reason || alpacaState?.error || 'Connecting to Alpaca Paper...'}
                            </div>
                        )}
                    </div>
                )}

                {/* Live Mark Price + Micro Telemetry */}
                <div className="flex items-baseline justify-between">
                    <span className="text-[11px]" style={{ color: 'var(--text-muted)' }}>Mark Price</span>
                    <span className="text-base font-mono font-bold" style={{ color: 'var(--text-primary)' }}>
                        {formatPrice(price)}
                    </span>
                </div>

                <div className="grid grid-cols-3 gap-1.5 text-[10px]">
                    <div className="surface-subtle px-2 py-1.5">
                        <div style={{ color: 'var(--text-muted)' }}>RSI 14</div>
                        <div className="font-mono font-semibold mt-0.5">
                            {indicators.rsi_14 ? Number(indicators.rsi_14).toFixed(1) : '--'}
                        </div>
                    </div>
                    <div className="surface-subtle px-2 py-1.5">
                        <div style={{ color: 'var(--text-muted)' }}>SMC</div>
                        <div className="font-mono font-semibold mt-0.5">
                            {indicators.smc_trend > 0 ? 'BULL' : indicators.smc_trend < 0 ? 'BEAR' : 'NEUT'}
                        </div>
                    </div>
                    <div className="surface-subtle px-2 py-1.5">
                        <div style={{ color: 'var(--text-muted)' }}>Regime</div>
                        <div className="font-medium truncate mt-0.5 capitalize">
                            {String(regime || '--').replace(/_/g, ' ')}
                        </div>
                    </div>
                </div>

                {/* Notional USD Input for Alpaca Paper Orders */}
                {isAlpaca && (
                    <div className="flex items-center justify-between gap-2">
                        <label className="text-[11px]" style={{ color: 'var(--text-muted)' }}>Order Size ($)</label>
                        <input
                            type="number"
                            min={10}
                            max={50000}
                            step={100}
                            value={notionalUsd}
                            onChange={(e) => setNotionalUsd(Number(e.target.value))}
                            className="terminal-input w-28 py-1 px-2 text-right font-mono text-xs"
                        />
                    </div>
                )}

                {/* Open Position Banner or Order Execution Buttons */}
                {isAlpaca ? (
                    <>
                        {alpacaPos && (
                            <div
                                className="p-2.5 rounded-md space-y-2"
                                style={{
                                    background: 'var(--bg-tertiary)',
                                    border: '1px solid var(--border-default)',
                                }}
                            >
                                <div className="flex items-center justify-between text-xs">
                                    <span className="pill pill-success">
                                        ALPACA {alpacaPos.side} {Number(alpacaPos.qty || 0).toFixed(4)}
                                    </span>
                                    <span
                                        className={`font-mono font-semibold ${
                                            (alpacaPos.unrealized_pl || 0) >= 0 ? 'price-up' : 'price-down'
                                        }`}
                                    >
                                        {formatSignedCurrency(alpacaPos.unrealized_pl)}
                                    </span>
                                </div>
                                <div className="flex justify-between text-[11px] font-mono" style={{ color: 'var(--text-muted)' }}>
                                    <span>Avg {formatPrice(alpacaPos.avg_entry_price)}</span>
                                    <span>MV ${Number(alpacaPos.market_value || 0).toFixed(2)}</span>
                                </div>
                                <button
                                    onClick={closePosition}
                                    disabled={submitting !== null}
                                    className="btn btn-danger w-full py-1.5 text-xs"
                                >
                                    {submitting === 'CLOSE' ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <X className="w-3.5 h-3.5" />}
                                    Flatten on Alpaca Paper
                                </button>
                            </div>
                        )}
                        <div className="grid grid-cols-2 gap-2">
                            <button
                                onClick={() => executeOrder('LONG')}
                                disabled={submitting !== null || !alpacaState?.connected}
                                className="btn btn-success py-2 text-xs"
                            >
                                {submitting === 'LONG' ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <ArrowUpRight className="w-3.5 h-3.5" />}
                                Buy Alpaca
                            </button>
                            <button
                                onClick={() => executeOrder('SHORT')}
                                disabled={submitting !== null || !alpacaState?.connected || shortDisabledOnAlpacaCrypto}
                                className="btn btn-danger py-2 text-xs"
                                title={shortDisabledOnAlpacaCrypto ? 'Alpaca Crypto is spot-only (LONG only); US Equities support SHORT' : 'Short on Alpaca Paper'}
                            >
                                {submitting === 'SHORT' ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <ArrowDownRight className="w-3.5 h-3.5" />}
                                {shortDisabledOnAlpacaCrypto ? 'Spot Only' : 'Short Alpaca'}
                            </button>
                        </div>
                        {alpacaOpenOrders.length > 0 && (
                            <div className="text-[10px] space-y-1 pt-1" style={{ borderTop: '1px solid var(--border-subtle)' }}>
                                <div className="font-semibold uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
                                    Pending Alpaca Orders
                                </div>
                                {alpacaOpenOrders.slice(0, 4).map((o) => (
                                    <div key={o.id} className="flex justify-between font-mono">
                                        <span>{o.side} {o.qty} {o.symbol}</span>
                                        <span style={{ color: 'var(--text-muted)' }}>
                                            {o.limit_price ? `@ $${o.limit_price.toFixed(2)}` : o.order_type}
                                        </span>
                                    </div>
                                ))}
                            </div>
                        )}
                    </>
                ) : localPos ? (
                    <div
                        className="p-2.5 rounded-md space-y-2"
                        style={{
                            background: 'var(--bg-tertiary)',
                            border: '1px solid var(--border-default)',
                        }}
                    >
                        <div className="flex items-center justify-between text-xs">
                            <span className={`pill ${localPos.side === 'LONG' ? 'pill-success' : 'pill-danger'}`}>
                                {localPos.side} {Number(localPos.size || 0).toFixed(4)}
                            </span>
                            <span
                                className={`font-mono font-semibold ${
                                    (localPos.unrealized_pnl || 0) >= 0 ? 'price-up' : 'price-down'
                                }`}
                            >
                                {formatSignedCurrency(localPos.unrealized_pnl)}
                            </span>
                        </div>
                        <div className="flex justify-between text-[11px] font-mono" style={{ color: 'var(--text-muted)' }}>
                            <span>Entry {formatPrice(localPos.entry_price)}</span>
                            <span>
                                SL {Number(localPos.stop_loss || 0).toFixed(1)} · TP {Number(localPos.take_profit || 0).toFixed(1)}
                            </span>
                        </div>
                        <button
                            onClick={closePosition}
                            disabled={submitting !== null}
                            className="btn btn-danger w-full py-1.5 text-xs"
                        >
                            {submitting === 'CLOSE' ? (
                                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                            ) : (
                                <X className="w-3.5 h-3.5" />
                            )}
                            Close Position at Market
                        </button>
                    </div>
                ) : (
                    <div className="grid grid-cols-2 gap-2">
                        <button
                            onClick={() => executeOrder('LONG')}
                            disabled={submitting !== null || stats.killSwitchActive || price <= 0}
                            className="btn btn-success py-2 text-xs"
                        >
                            {submitting === 'LONG' ? (
                                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                            ) : (
                                <ArrowUpRight className="w-3.5 h-3.5" />
                            )}
                            Buy / Long
                        </button>
                        <button
                            onClick={() => executeOrder('SHORT')}
                            disabled={submitting !== null || stats.killSwitchActive || price <= 0}
                            className="btn btn-danger py-2 text-xs"
                        >
                            {submitting === 'SHORT' ? (
                                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                            ) : (
                                <ArrowDownRight className="w-3.5 h-3.5" />
                            )}
                            Sell / Short
                        </button>
                    </div>
                )}

                <div className="text-[10px] leading-snug" style={{ color: 'var(--text-muted)' }}>
                    {isAlpaca
                        ? 'Routes live orders directly to Alpaca Paper API (PA3UEHZA73RD).'
                        : 'Local simulator persisted in SQLite · ATR stop (2.0× SL / 3.5× TP).'}
                </div>

                {feedback && (
                    <div
                        className="flex items-start gap-1.5 px-2.5 py-1.5 rounded text-[11px]"
                        style={{
                            background: feedback.ok ? 'var(--accent-success-soft)' : 'var(--accent-danger-soft)',
                            color: feedback.ok ? 'var(--accent-success)' : 'var(--accent-danger)',
                        }}
                    >
                        {feedback.ok ? (
                            <CheckCircle2 className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                        ) : (
                            <AlertCircle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                        )}
                        <span>{feedback.text}</span>
                    </div>
                )}
            </div>
        </div>
    );
};

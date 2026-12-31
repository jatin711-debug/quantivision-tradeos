/**
 * QuickTrade — Institutional Order Ticket wired to POST /api/trade/manual & close
 */

import { useState } from 'react';
import { useSelector } from 'react-redux';
import { ArrowUpRight, ArrowDownRight, X, CheckCircle2, AlertCircle, Loader2 } from 'lucide-react';
import { selectActiveCoinData, selectActiveSymbol, selectMarketType, selectGlobalStats } from '../../store/tradingSlice';
import { formatPrice, formatSignedCurrency, normalizeSignal } from '../ui';

const API_BASE = 'http://localhost:8000';

export const QuickTrade = ({ sendMessage }) => {
    const activeSymbol = useSelector(selectActiveSymbol);
    const activeCoin = useSelector(selectActiveCoinData);
    const marketType = useSelector(selectMarketType);
    const stats = useSelector(selectGlobalStats);

    const [submitting, setSubmitting] = useState(null); // 'LONG' | 'SHORT' | 'CLOSE' | null
    const [feedback, setFeedback] = useState(null); // { ok: bool, text: string }

    const price = activeCoin?.price || 0;
    const openPos = (activeCoin?.positions || [])[0] || null;
    const indicators = activeCoin?.indicators || {};
    const { regime } = normalizeSignal(activeCoin);
    const displaySymbol = marketType === 'stocks' ? activeSymbol : activeSymbol?.replace('USDT', '');

    const executeOrder = async (side) => {
        setSubmitting(side);
        setFeedback(null);
        try {
            const resp = await fetch(`${API_BASE}/api/trade/manual`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    market: marketType,
                    symbol: activeSymbol,
                    side,
                }),
            });
            const data = await resp.json();
            if (!resp.ok) {
                throw new Error(data.detail || 'Order rejected');
            }
            setFeedback({ ok: true, text: `Opened ${side} ${displaySymbol} @ ${formatPrice(data.position?.entry_price || price)}` });
            // Prompt WS refresh
            sendMessage?.({ action: 'switch_symbol', symbol: activeSymbol });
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
            const resp = await fetch(`${API_BASE}/api/positions/${marketType}/${activeSymbol}/close`, {
                method: 'POST',
            });
            const data = await resp.json();
            if (!resp.ok) {
                throw new Error(data.detail || 'Close failed');
            }
            setFeedback({
                ok: true,
                text: `Closed ${displaySymbol} (${formatSignedCurrency(data.trade?.pnl ?? 0)})`,
            });
            sendMessage?.({ action: 'switch_symbol', symbol: activeSymbol });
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
                        <div style={{ color: 'var(--text-muted)' }}>ATR 14</div>
                        <div className="font-mono font-semibold mt-0.5">
                            {indicators.atr_14 ? Number(indicators.atr_14).toFixed(2) : '--'}
                        </div>
                    </div>
                    <div className="surface-subtle px-2 py-1.5">
                        <div style={{ color: 'var(--text-muted)' }}>Regime</div>
                        <div className="font-medium truncate mt-0.5 capitalize">
                            {String(regime || '--').replace(/_/g, ' ')}
                        </div>
                    </div>
                </div>

                {/* Open Position Banner or Order Execution Buttons */}
                {openPos ? (
                    <div
                        className="p-2.5 rounded-md space-y-2"
                        style={{
                            background: 'var(--bg-tertiary)',
                            border: '1px solid var(--border-default)',
                        }}
                    >
                        <div className="flex items-center justify-between text-xs">
                            <span className={`pill ${openPos.side === 'LONG' ? 'pill-success' : 'pill-danger'}`}>
                                {openPos.side} {Number(openPos.size || 0).toFixed(4)}
                            </span>
                            <span
                                className={`font-mono font-semibold ${
                                    (openPos.unrealized_pnl || 0) >= 0 ? 'price-up' : 'price-down'
                                }`}
                            >
                                {formatSignedCurrency(openPos.unrealized_pnl)}
                            </span>
                        </div>
                        <div className="flex justify-between text-[11px] font-mono" style={{ color: 'var(--text-muted)' }}>
                            <span>Entry {formatPrice(openPos.entry_price)}</span>
                            <span>
                                SL {Number(openPos.stop_loss || 0).toFixed(1)} · TP {Number(openPos.take_profit || 0).toFixed(1)}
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
                    Risk-sized automatically via ATR stop (2.0× SL / 3.5× TP) &amp; guardrail caps.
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

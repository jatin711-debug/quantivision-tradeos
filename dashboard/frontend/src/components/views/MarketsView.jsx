/**
 * MarketsView — Full-Page Live Market Screener & Watchlist
 */

import { useState, useMemo } from 'react';
import { useSelector, useDispatch } from 'react-redux';
import { Search, Plus, ArrowUpRight, ArrowDownRight, LineChart, Compass } from 'lucide-react';
import { selectCoins, selectActiveSymbol, selectMarketType, setActiveSymbol } from '../../store/tradingSlice';
import { Badge, formatPrice, formatPct, normalizeSignal } from '../ui';

const API_BASE = 'http://localhost:8000';

export const MarketsView = ({ sendMessage, onOpenChart }) => {
    const dispatch = useDispatch();
    const coins = useSelector(selectCoins);
    const activeSymbol = useSelector(selectActiveSymbol);
    const marketType = useSelector(selectMarketType);

    const [filter, setFilter] = useState('');
    const [newTicker, setNewTicker] = useState('');
    const [orderMsg, setOrderMsg] = useState(null);

    const rows = useMemo(() => {
        const q = filter.trim().toLowerCase();
        return Object.entries(coins || {})
            .filter(([sym]) => !q || sym.toLowerCase().includes(q))
            .map(([sym, data]) => {
                const sig = normalizeSignal(data);
                return { sym, data, ...sig, indicators: data?.indicators || {} };
            });
    }, [coins, filter]);

    const handleJump = (sym) => {
        dispatch(setActiveSymbol(sym));
        sendMessage?.({ action: 'switch_symbol', symbol: sym });
        onOpenChart?.();
    };

    const handleAdd = (e) => {
        e.preventDefault();
        const clean = newTicker.trim().toUpperCase();
        if (!clean) return;
        const fullSym = marketType === 'stocks' ? clean : clean.endsWith('USDT') ? clean : `${clean}USDT`;
        sendMessage?.({
            action: marketType === 'stocks' ? 'add_stock' : 'add_coin',
            symbol: fullSym,
        });
        setNewTicker('');
    };

    const handleQuickOrder = async (e, sym, side) => {
        e.stopPropagation();
        setOrderMsg(null);
        try {
            const resp = await fetch(`${API_BASE}/api/trade/manual`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ market: marketType, symbol: sym, side }),
            });
            const data = await resp.json();
            if (!resp.ok) throw new Error(data.detail || 'Order rejected');
            setOrderMsg({ ok: true, text: `Opened ${side} ${sym} @ ${formatPrice(data.position?.entry_price)}` });
            sendMessage?.({ action: 'switch_symbol', symbol: sym });
        } catch (err) {
            setOrderMsg({ ok: false, text: `${sym}: ${err.message}` });
        }
    };

    return (
        <div className="h-full flex flex-col gap-3 overflow-hidden">
            {/* Header & Controls */}
            <div className="surface-panel p-3 flex items-center justify-between flex-wrap gap-3 shrink-0">
                <div className="flex items-center gap-2.5">
                    <Compass className="w-4 h-4" style={{ color: 'var(--accent-primary)' }} />
                    <div>
                        <h1 className="text-sm font-semibold">
                            {marketType === 'stocks' ? 'US Equities Screener' : 'Crypto Markets Screener'}
                        </h1>
                        <p className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                            Live Nautilus O(1) technicals, regime detection &amp; instant execution
                        </p>
                    </div>
                </div>

                <div className="flex items-center gap-2 flex-wrap">
                    <div className="relative">
                        <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2" style={{ color: 'var(--text-muted)' }} />
                        <input
                            type="text"
                            value={filter}
                            onChange={(e) => setFilter(e.target.value)}
                            placeholder="Filter symbols..."
                            className="terminal-input pl-8 w-44"
                        />
                    </div>

                    <form onSubmit={handleAdd} className="flex items-center gap-1.5">
                        <input
                            type="text"
                            value={newTicker}
                            onChange={(e) => setNewTicker(e.target.value)}
                            placeholder={marketType === 'stocks' ? 'Add e.g. TSLA' : 'Add e.g. AVAX'}
                            className="terminal-input w-32 uppercase font-mono"
                        />
                        <button type="submit" className="btn btn-primary py-1.5">
                            <Plus className="w-3.5 h-3.5" />
                            Add Feed
                        </button>
                    </form>
                </div>
            </div>

            {orderMsg && (
                <div
                    className="px-3 py-2 rounded-md text-xs shrink-0"
                    style={{
                        background: orderMsg.ok ? 'var(--accent-success-soft)' : 'var(--accent-danger-soft)',
                        color: orderMsg.ok ? 'var(--accent-success)' : 'var(--accent-danger)',
                    }}
                >
                    {orderMsg.text}
                </div>
            )}

            {/* Screener Table */}
            <div className="surface-panel flex-1 overflow-auto">
                <table className="data-table">
                    <thead>
                        <tr>
                            <th>Instrument</th>
                            <th className="text-right">Last Price</th>
                            <th className="text-right">Session Δ</th>
                            <th>Signal</th>
                            <th>Regime</th>
                            <th className="text-right">RSI (14)</th>
                            <th className="text-right">VWAP</th>
                            <th className="text-right">ATR (14)</th>
                            <th className="text-right">Actions</th>
                        </tr>
                    </thead>
                    <tbody>
                        {rows.map(({ sym, data, direction, confidence, regime, changePct, indicators }) => {
                            const hasPos = (data.positions || []).length > 0;
                            const rsi = Number(indicators.rsi_14 || 0);
                            return (
                                <tr
                                    key={sym}
                                    onClick={() => handleJump(sym)}
                                    className="cursor-pointer"
                                    style={sym === activeSymbol ? { background: 'var(--bg-active)' } : undefined}
                                >
                                    <td>
                                        <div className="flex items-center gap-2">
                                            <span className="font-mono font-semibold">{sym}</span>
                                            {hasPos && <Badge type="primary">OPEN</Badge>}
                                        </div>
                                    </td>
                                    <td className="text-right font-mono font-semibold">{formatPrice(data.price)}</td>
                                    <td className={`text-right font-mono font-semibold ${changePct >= 0 ? 'price-up' : 'price-down'}`}>
                                        {formatPct(changePct)}
                                    </td>
                                    <td>
                                        <div className="flex items-center gap-1.5">
                                            <Badge
                                                type={
                                                    direction === 'BUY'
                                                        ? 'success'
                                                        : direction === 'SELL'
                                                            ? 'danger'
                                                            : 'neutral'
                                                }
                                            >
                                                {direction}
                                            </Badge>
                                            <span className="font-mono text-[11px]" style={{ color: 'var(--text-muted)' }}>
                                                {(confidence * 100).toFixed(0)}%
                                            </span>
                                        </div>
                                    </td>
                                    <td>
                                        <span className="text-xs capitalize" style={{ color: 'var(--text-secondary)' }}>
                                            {String(regime || 'neutral').replace(/_/g, ' ')}
                                        </span>
                                    </td>
                                    <td
                                        className={`text-right font-mono ${
                                            rsi > 70 ? 'price-down' : rsi > 0 && rsi < 30 ? 'price-up' : ''
                                        }`}
                                    >
                                        {rsi > 0 ? rsi.toFixed(1) : '--'}
                                    </td>
                                    <td className="text-right font-mono" style={{ color: 'var(--text-secondary)' }}>
                                        {indicators.vwap ? formatPrice(indicators.vwap) : '--'}
                                    </td>
                                    <td className="text-right font-mono" style={{ color: 'var(--text-muted)' }}>
                                        {indicators.atr_14 ? Number(indicators.atr_14).toFixed(3) : '--'}
                                    </td>
                                    <td className="text-right">
                                        <div className="inline-flex items-center gap-1">
                                            <button
                                                onClick={(e) => handleQuickOrder(e, sym, 'LONG')}
                                                className="px-2 py-1 rounded text-[11px] font-semibold"
                                                style={{ background: 'var(--accent-success-soft)', color: 'var(--accent-success)' }}
                                                title={`Open Long ${sym}`}
                                            >
                                                <ArrowUpRight className="w-3 h-3 inline" /> Long
                                            </button>
                                            <button
                                                onClick={(e) => handleQuickOrder(e, sym, 'SHORT')}
                                                className="px-2 py-1 rounded text-[11px] font-semibold"
                                                style={{ background: 'var(--accent-danger-soft)', color: 'var(--accent-danger)' }}
                                                title={`Open Short ${sym}`}
                                            >
                                                <ArrowDownRight className="w-3 h-3 inline" /> Short
                                            </button>
                                            <button
                                                onClick={(e) => {
                                                    e.stopPropagation();
                                                    handleJump(sym);
                                                }}
                                                className="btn btn-ghost py-1 px-2 text-[11px]"
                                                title="Open in Terminal Chart"
                                            >
                                                <LineChart className="w-3 h-3" />
                                            </button>
                                        </div>
                                    </td>
                                </tr>
                            );
                        })}
                        {rows.length === 0 && (
                            <tr>
                                <td colSpan="9" className="text-center py-8 text-xs" style={{ color: 'var(--text-muted)' }}>
                                    No instruments match your filter.
                                </td>
                            </tr>
                        )}
                    </tbody>
                </table>
            </div>
        </div>
    );
};

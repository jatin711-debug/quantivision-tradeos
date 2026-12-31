/**
 * BlotterView — Full-Page Execution History with Filters & CSV Export
 */

import { useState, useMemo } from 'react';
import { useSelector } from 'react-redux';
import { History, Download, Search, ArrowUpRight, ArrowDownRight } from 'lucide-react';
import { selectTrades, selectGlobalStats } from '../../store/tradingSlice';
import { formatPrice, formatCurrency, formatSignedCurrency, normalizeTrade } from '../ui';

export const BlotterView = () => {
    const rawTrades = useSelector(selectTrades);
    const stats = useSelector(selectGlobalStats);
    const [sideFilter, setSideFilter] = useState('ALL');
    const [query, setQuery] = useState('');

    const trades = useMemo(() => {
        const q = query.trim().toLowerCase();
        return (rawTrades || [])
            .map(normalizeTrade)
            .filter((t) => (sideFilter === 'ALL' ? true : t.side === sideFilter))
            .filter((t) => !q || t.symbol.toLowerCase().includes(q) || t.reason.toLowerCase().includes(q));
    }, [rawTrades, sideFilter, query]);

    const exportCsv = () => {
        const headers = ['ID', 'Time', 'Symbol', 'Side', 'Qty', 'Entry', 'Exit', 'GrossPnL', 'Fee', 'NetPnL', 'Reason'];
        const rows = trades.map((t) => [
            t.id, t.time, t.symbol, t.side, t.size, t.entryPrice, t.exitPrice, t.grossPnl, t.fee, t.netPnl, t.reason,
        ]);
        const csv = [headers.join(','), ...rows.map((r) => r.join(','))].join('\n');
        const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `nautilus_blotter_${new Date().toISOString().slice(0, 10)}.csv`;
        a.click();
        URL.revokeObjectURL(url);
    };

    return (
        <div className="h-full flex flex-col gap-3 overflow-hidden">
            {/* Header */}
            <div className="surface-panel p-3 flex items-center justify-between flex-wrap gap-3 shrink-0">
                <div className="flex items-center gap-2.5">
                    <History className="w-4 h-4" style={{ color: 'var(--accent-warning)' }} />
                    <div>
                        <h1 className="text-sm font-semibold">Execution Blotter</h1>
                        <p className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                            Complete ledger of closed fills with spread &amp; commission attribution
                        </p>
                    </div>
                </div>

                <div className="flex items-center gap-2 flex-wrap">
                    <div className="segmented-control">
                        {['ALL', 'LONG', 'SHORT'].map((s) => (
                            <button
                                key={s}
                                onClick={() => setSideFilter(s)}
                                className={`segmented-btn text-[11px] px-2.5 py-1 ${sideFilter === s ? 'active' : ''}`}
                            >
                                {s}
                            </button>
                        ))}
                    </div>

                    <div className="relative">
                        <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2" style={{ color: 'var(--text-muted)' }} />
                        <input
                            type="text"
                            value={query}
                            onChange={(e) => setQuery(e.target.value)}
                            placeholder="Filter symbol or reason..."
                            className="terminal-input pl-8 w-44"
                        />
                    </div>

                    <button onClick={exportCsv} disabled={trades.length === 0} className="btn btn-ghost py-1.5">
                        <Download className="w-3.5 h-3.5" />
                        Export CSV
                    </button>
                </div>
            </div>

            {/* Summary Strip */}
            <div className="grid grid-cols-2 md:grid-cols-5 gap-2.5 shrink-0">
                {[
                    { label: 'Total Fills', value: String(stats.totalTrades || trades.length) },
                    {
                        label: 'Net P&L',
                        value: formatSignedCurrency(stats.netPnl),
                        cls: stats.netPnl >= 0 ? 'price-up' : 'price-down',
                    },
                    { label: 'Win Rate', value: `${(stats.winRate || 0).toFixed(1)}%` },
                    { label: 'Profit Factor', value: (stats.profitFactor || 0).toFixed(2) },
                    { label: 'Total Fees', value: formatCurrency(stats.totalFees) },
                ].map((m) => (
                    <div key={m.label} className="surface-panel px-3 py-2.5">
                        <div className="text-[10px] uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
                            {m.label}
                        </div>
                        <div className={`text-sm font-mono font-bold mt-0.5 ${m.cls || ''}`}>{m.value}</div>
                    </div>
                ))}
            </div>

            {/* Table */}
            <div className="surface-panel flex-1 overflow-auto">
                <table className="data-table">
                    <thead>
                        <tr>
                            <th>Timestamp</th>
                            <th>Symbol</th>
                            <th>Side</th>
                            <th className="text-right">Qty</th>
                            <th className="text-right">Entry</th>
                            <th className="text-right">Exit</th>
                            <th className="text-right">Gross P&amp;L</th>
                            <th className="text-right">Fee</th>
                            <th className="text-right">Net P&amp;L</th>
                            <th>Reason</th>
                        </tr>
                    </thead>
                    <tbody>
                        {trades.map((tr) => {
                            const isLong = tr.side === 'LONG' || tr.side === 'BUY';
                            return (
                                <tr key={tr.id}>
                                    <td className="font-mono text-[11px]" style={{ color: 'var(--text-muted)' }}>
                                        {String(tr.time).replace('T', ' ').slice(0, 19) || '--'}
                                    </td>
                                    <td className="font-mono font-semibold">{tr.symbol}</td>
                                    <td>
                                        <span className={`inline-flex items-center gap-0.5 font-semibold text-[11px] ${isLong ? 'price-up' : 'price-down'}`}>
                                            {isLong ? <ArrowUpRight className="w-3 h-3" /> : <ArrowDownRight className="w-3 h-3" />}
                                            {tr.side}
                                        </span>
                                    </td>
                                    <td className="text-right font-mono">{tr.size.toFixed(4)}</td>
                                    <td className="text-right font-mono">{formatPrice(tr.entryPrice)}</td>
                                    <td className="text-right font-mono">{formatPrice(tr.exitPrice)}</td>
                                    <td className={`text-right font-mono ${tr.grossPnl >= 0 ? 'price-up' : 'price-down'}`}>
                                        {formatSignedCurrency(tr.grossPnl)}
                                    </td>
                                    <td className="text-right font-mono" style={{ color: 'var(--text-muted)' }}>
                                        {formatCurrency(tr.fee)}
                                    </td>
                                    <td className={`text-right font-mono font-semibold ${tr.netPnl >= 0 ? 'price-up' : 'price-down'}`}>
                                        {formatSignedCurrency(tr.netPnl)}
                                    </td>
                                    <td>
                                        <span className="pill pill-neutral">{tr.reason}</span>
                                    </td>
                                </tr>
                            );
                        })}
                        {trades.length === 0 && (
                            <tr>
                                <td colSpan="10" className="text-center py-10 text-xs" style={{ color: 'var(--text-muted)' }}>
                                    No closed trades recorded yet in this session.
                                </td>
                            </tr>
                        )}
                    </tbody>
                </table>
            </div>
        </div>
    );
};

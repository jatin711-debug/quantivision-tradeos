/**
 * TradeHistory — Real-time Execution Blotter (normalized for PaperTrade schema)
 */

import { ArrowUpRight, ArrowDownRight, History } from 'lucide-react';
import { formatPrice, formatSignedCurrency, formatCurrency, normalizeTrade } from './ui';

export const TradeHistory = ({ trades = [], compact = true, limit = 25 }) => {
    const normalized = trades.slice(0, limit).map(normalizeTrade);

    return (
        <div className="surface-panel h-full flex flex-col overflow-hidden">
            {!compact && (
                <div className="panel-header">
                    <div className="flex items-center gap-2">
                        <History className="w-3.5 h-3.5" style={{ color: 'var(--accent-warning)' }} />
                        <span className="panel-title">Execution Log</span>
                    </div>
                    <span className="pill pill-neutral font-mono">{trades.length}</span>
                </div>
            )}

            <div className="flex-1 overflow-auto">
                <table className="data-table">
                    <thead>
                        <tr>
                            <th>Time</th>
                            <th>Symbol</th>
                            <th>Side</th>
                            <th className="text-right">Fill</th>
                            <th className="text-right">Net P&amp;L</th>
                            <th className="text-right">Fee</th>
                        </tr>
                    </thead>
                    <tbody>
                        {normalized.map((tr, idx) => {
                            const isLong = tr.side === 'LONG' || tr.side === 'BUY';
                            const isProfit = tr.netPnl >= 0;
                            const timeLabel = String(tr.time).includes('T')
                                ? String(tr.time).split('T')[1].slice(0, 8)
                                : String(tr.time).slice(0, 8);

                            return (
                                <tr key={`${tr.id}-${tr.time}-${idx}`}>
                                    <td className="font-mono" style={{ color: 'var(--text-muted)' }}>
                                        {timeLabel || '--:--:--'}
                                    </td>
                                    <td className="font-mono font-semibold">{tr.symbol}</td>
                                    <td>
                                        <span
                                            className={`inline-flex items-center gap-0.5 text-[11px] font-semibold ${
                                                isLong ? 'price-up' : 'price-down'
                                            }`}
                                        >
                                            {isLong ? (
                                                <ArrowUpRight className="w-3 h-3" />
                                            ) : (
                                                <ArrowDownRight className="w-3 h-3" />
                                            )}
                                            {tr.side}
                                        </span>
                                    </td>
                                    <td className="text-right font-mono" style={{ color: 'var(--text-secondary)' }}>
                                        {formatPrice(tr.exitPrice)}
                                    </td>
                                    <td
                                        className={`text-right font-mono font-semibold ${
                                            isProfit ? 'price-up' : 'price-down'
                                        }`}
                                    >
                                        {formatSignedCurrency(tr.netPnl)}
                                    </td>
                                    <td className="text-right font-mono" style={{ color: 'var(--text-muted)' }}>
                                        {formatCurrency(tr.fee)}
                                    </td>
                                </tr>
                            );
                        })}
                        {normalized.length === 0 && (
                            <tr>
                                <td colSpan="6" className="text-center py-6 text-xs" style={{ color: 'var(--text-muted)' }}>
                                    No executions recorded yet
                                </td>
                            </tr>
                        )}
                    </tbody>
                </table>
            </div>
        </div>
    );
};

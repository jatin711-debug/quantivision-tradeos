/**
 * AnalyticsWidget — Normalized Trade Statistics & Fee Summary
 */

import { useSelector } from 'react-redux';
import { selectGlobalStats, selectTrades } from '../../store/tradingSlice';
import { formatCurrency, formatSignedCurrency, normalizeTrade } from '../ui';

export const AnalyticsWidget = () => {
    const stats = useSelector(selectGlobalStats);
    const rawTrades = useSelector(selectTrades);
    const trades = (rawTrades || []).map(normalizeTrade);

    const wins = trades.filter((t) => t.netPnl > 0).length;
    const losses = trades.filter((t) => t.netPnl <= 0).length;
    const total = trades.length;
    const winRatio = total > 0 ? (wins / total) * 100 : 0;
    const bestTrade = total > 0 ? Math.max(...trades.map((t) => t.netPnl)) : 0;
    const worstTrade = total > 0 ? Math.min(...trades.map((t) => t.netPnl)) : 0;

    return (
        <div className="surface-panel">
            <div className="panel-header">
                <span className="panel-title">Session Stats</span>
                <span className={`pill ${stats.canTrade ? 'pill-success' : 'pill-warning'}`}>
                    {stats.killSwitchActive ? 'Halted' : stats.autoTradeEnabled === null ? 'Offline'
                        : !stats.autoTradeEnabled ? 'Paused' : stats.canTrade ? 'Ready' : 'Monitoring'}
                </span>
            </div>

            <div className="p-3 space-y-2.5 text-xs">
                <div>
                    <div className="flex justify-between text-[11px] mb-1" style={{ color: 'var(--text-muted)' }}>
                        <span className="font-mono">{wins}W / {losses}L</span>
                        <span className="font-mono">{winRatio.toFixed(0)}%</span>
                    </div>
                    <div className="flex h-1.5 rounded-full overflow-hidden" style={{ background: 'var(--bg-tertiary)' }}>
                        <div style={{ width: `${total > 0 ? winRatio : 0}%`, background: 'var(--accent-success)' }} />
                        <div style={{ width: `${total > 0 ? 100 - winRatio : 0}%`, background: 'var(--accent-danger)' }} />
                    </div>
                </div>

                <div className="grid grid-cols-2 gap-2 text-[11px]">
                    <div className="surface-subtle p-2">
                        <div style={{ color: 'var(--text-muted)' }}>Best Fill</div>
                        <div className="font-mono font-semibold price-up mt-0.5">
                            {formatSignedCurrency(bestTrade)}
                        </div>
                    </div>
                    <div className="surface-subtle p-2">
                        <div style={{ color: 'var(--text-muted)' }}>Worst Fill</div>
                        <div className="font-mono font-semibold price-down mt-0.5">
                            {formatSignedCurrency(worstTrade)}
                        </div>
                    </div>
                </div>

                <div className="flex items-center justify-between text-[11px] pt-1.5" style={{ borderTop: '1px solid var(--border-subtle)' }}>
                    <span style={{ color: 'var(--text-muted)' }}>Total Fees Paid</span>
                    <span className="font-mono font-semibold">{formatCurrency(stats.totalFees)}</span>
                </div>
            </div>
        </div>
    );
};

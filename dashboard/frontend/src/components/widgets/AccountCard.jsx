/**
 * AccountCard — Compact Capital, Realized/Unrealized P&L & Win Rate Summary
 */

import { useSelector } from 'react-redux';
import { selectGlobalStats } from '../../store/tradingSlice';
import { formatCurrency, formatSignedCurrency } from '../ui';

export const AccountCard = () => {
    const stats = useSelector(selectGlobalStats);
    const netPnl = stats?.netPnl || 0;
    const capital = stats?.capital || 0;
    const winRate = stats?.winRate || 0;
    const profitFactor = stats?.profitFactor || 0;
    const totalTrades = stats?.totalTrades || 0;
    const isProfit = netPnl >= 0;

    return (
        <div className="surface-panel">
            <div className="panel-header">
                <span className="panel-title">Account Summary</span>
                <span className="text-[11px] font-mono" style={{ color: 'var(--text-muted)' }}>
                    {totalTrades} fills
                </span>
            </div>

            <div className="p-3 space-y-2.5">
                <div className="flex items-baseline justify-between">
                    <span className="text-[11px]" style={{ color: 'var(--text-muted)' }}>Net Equity</span>
                    <span className="text-base font-mono font-bold">{formatCurrency(capital)}</span>
                </div>

                <div className="grid grid-cols-2 gap-2 text-[11px]">
                    <div className="surface-subtle p-2">
                        <div style={{ color: 'var(--text-muted)' }}>Total P&amp;L</div>
                        <div className={`font-mono font-semibold mt-0.5 ${isProfit ? 'price-up' : 'price-down'}`}>
                            {formatSignedCurrency(netPnl)}
                        </div>
                    </div>
                    <div className="surface-subtle p-2">
                        <div style={{ color: 'var(--text-muted)' }}>Win / PF</div>
                        <div className="font-mono font-semibold mt-0.5">
                            {winRate.toFixed(0)}% · {profitFactor.toFixed(2)}
                        </div>
                    </div>
                </div>
            </div>
        </div>
    );
};

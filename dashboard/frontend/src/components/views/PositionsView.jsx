/**
 * PositionsView — Full-Page Open Positions & Portfolio Risk Console
 */

import { useSelector } from 'react-redux';
import { Layers } from 'lucide-react';
import { selectGlobalStats, selectAllPositions, selectMarketType } from '../../store/tradingSlice';
import { PositionsPanel } from '../PositionsPanel';
import { RiskKillSwitchWidget } from '../widgets/RiskKillSwitchWidget';
import { formatCurrency, formatSignedCurrency } from '../ui';

export const PositionsView = ({ sendMessage }) => {
    const stats = useSelector(selectGlobalStats);
    const positions = useSelector(selectAllPositions);
    const marketType = useSelector(selectMarketType);

    const kpis = [
        { label: 'Net Equity', value: formatCurrency(stats.capital), cls: '' },
        {
            label: 'Unrealized P&L',
            value: formatSignedCurrency(stats.unrealizedPnl),
            cls: stats.unrealizedPnl >= 0 ? 'price-up' : 'price-down',
        },
        {
            label: 'Realized P&L',
            value: formatSignedCurrency(stats.realizedPnl),
            cls: stats.realizedPnl >= 0 ? 'price-up' : 'price-down',
        },
        {
            label: 'Gross Exposure',
            value: formatCurrency(stats.grossExposure),
            cls: '',
        },
        {
            label: 'Open Positions',
            value: String(positions.length),
            cls: '',
        },
        {
            label: 'Drawdown',
            value: `${(stats.drawdownPct ?? 0).toFixed(2)}% / ${(stats.maxDrawdownLimitPct ?? 10).toFixed(1)}%`,
            cls: (stats.drawdownPct ?? 0) > 5 ? 'price-down' : '',
        },
    ];

    return (
        <div className="h-full flex flex-col gap-3 overflow-y-auto pr-0.5">
            <div className="surface-panel p-3 flex items-center justify-between">
                <div className="flex items-center gap-2.5">
                    <Layers className="w-4 h-4" style={{ color: 'var(--accent-primary)' }} />
                    <div>
                        <h1 className="text-sm font-semibold">
                            Positions &amp; Risk — {marketType === 'stocks' ? 'US Equities' : 'Crypto'} Ledger
                        </h1>
                        <p className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                            Real-time mark-to-market exposure, ATR protective stops &amp; kill-switch controls
                        </p>
                    </div>
                </div>
            </div>

            <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-2.5">
                {kpis.map((k) => (
                    <div key={k.label} className="surface-panel p-3">
                        <div className="text-[10px] uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
                            {k.label}
                        </div>
                        <div className={`text-sm font-mono font-bold mt-1 ${k.cls}`}>{k.value}</div>
                    </div>
                ))}
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-3 gap-3 flex-1 min-h-[280px]">
                <div className="lg:col-span-2 min-h-[240px]">
                    <PositionsPanel sendMessage={sendMessage} compact={false} />
                </div>
                <div className="space-y-3">
                    <RiskKillSwitchWidget sendMessage={sendMessage} />
                </div>
            </div>
        </div>
    );
};

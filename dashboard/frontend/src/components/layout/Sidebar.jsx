/**
 * Sidebar — Left 52px Navigation Rail (Every item wired to a dedicated view)
 */

import { useSelector } from 'react-redux';
import {
    LayoutDashboard,
    FlaskConical,
    Compass,
    Layers,
    History,
    BarChart3,
    Bot,
    Settings,
    Zap,
    ZapOff,
} from 'lucide-react';
import { selectAllPositions, selectGlobalStats, selectMarketType, selectMarketOpen } from '../../store/tradingSlice';

const NAV_ITEMS = [
    { id: 'dashboard', icon: LayoutDashboard, label: 'Trading Terminal' },
    { id: 'backtest', icon: FlaskConical, label: 'Backtest & ML Lab' },
    { id: 'watchlist', icon: Compass, label: 'Markets & Screener' },
    { id: 'positions', icon: Layers, label: 'Positions & Risk' },
    { id: 'automation', icon: Bot, label: 'Paper Automation' },
    { id: 'history', icon: History, label: 'Execution Blotter' },
    { id: 'analytics', icon: BarChart3, label: 'Analytics & Telemetry' },
];

export const Sidebar = ({ activeView, onViewChange, sendMessage }) => {
    const positions = useSelector(selectAllPositions);
    const stats = useSelector(selectGlobalStats);
    const market = useSelector(selectMarketType);
    const fresh = useSelector(selectMarketOpen);
    const confirmed = stats.autoTradeEnabled !== null && Boolean(stats.automation);
    const autoEnabled = confirmed && stats.autoTradeEnabled && !stats.killSwitchActive;
    const scope = market === 'crypto' ? 'Crypto' : 'Stocks';
    const label = !confirmed ? 'Paper automation · awaiting server'
        : stats.killSwitchActive ? 'Paper trading halted · manage risk'
        : autoEnabled ? `${scope} · Local sim · ${fresh ? 'Auto on' : 'Waiting for data'} · Click to pause`
        : `${scope} · Local sim · Paused · Open automation`;

    const handleToggleAutoTrade = () => {
        if (stats.killSwitchActive) {
            onViewChange?.('positions');
            return;
        }
        if (autoEnabled) sendMessage?.({ action: 'set_auto_trade', enabled: false });
        else onViewChange?.('automation');
    };

    return (
        <aside className="sidebar">
            <div className="flex flex-col gap-1.5 flex-1">
                {NAV_ITEMS.map((item) => {
                    const Icon = item.icon;
                    const isActive = activeView === item.id;
                    const showBadge = item.id === 'positions' && positions.length > 0;
                    return (
                        <button
                            key={item.id}
                            onClick={() => onViewChange?.(item.id)}
                            className={`sidebar-btn ${isActive ? 'active' : ''}`}
                            aria-label={item.label}
                        >
                            <Icon className="w-[18px] h-[18px]" strokeWidth={1.8} />
                            {showBadge && (
                                <span
                                    className="absolute top-1 right-1 min-w-[14px] h-[14px] px-1 rounded-full text-[9px] font-mono font-bold flex items-center justify-center"
                                    style={{ background: 'var(--accent-primary)', color: '#fff' }}
                                >
                                    {positions.length}
                                </span>
                            )}
                            <span className="sidebar-tooltip">{item.label}</span>
                        </button>
                    );
                })}
            </div>

            <div className="w-6 h-px my-2" style={{ background: 'var(--border-default)' }} />

            <div className="flex flex-col gap-1.5">
                {/* Local paper entries only. Enabling goes through the monitor. */}
                <button
                    onClick={handleToggleAutoTrade}
                    className="sidebar-btn"
                    style={{
                        color: autoEnabled ? (fresh ? 'var(--accent-success)' : 'var(--accent-warning)') : 'var(--text-muted)',
                        background: autoEnabled ? (fresh ? 'var(--accent-success-soft)' : 'var(--accent-warning-soft)') : 'transparent',
                    }}
                    aria-label={label}
                    disabled={!confirmed}
                >
                    {autoEnabled ? (
                        <Zap className="w-[17px] h-[17px]" strokeWidth={2} />
                    ) : (
                        <ZapOff className="w-[17px] h-[17px]" strokeWidth={1.8} />
                    )}
                    <span className="sidebar-tooltip">{label}</span>
                </button>

                {/* Settings & Brokers */}
                <button
                    onClick={() => onViewChange?.('settings')}
                    className={`sidebar-btn ${activeView === 'settings' ? 'active' : ''}`}
                    aria-label="Brokers & Settings"
                >
                    <Settings className="w-[18px] h-[18px]" strokeWidth={1.8} />
                    <span className="sidebar-tooltip">Brokers &amp; Settings</span>
                </button>
            </div>
        </aside>
    );
};

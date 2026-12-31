/**
 * Navbar — Compact 48px Institutional Command Bar
 */

import { useSelector, useDispatch } from 'react-redux';
import {
    Search,
    Settings,
    Sun,
    Moon,
    Contrast,
    PanelRight,
    PanelRightClose,
    ShieldAlert,
} from 'lucide-react';
import { toggleTheme, selectTheme } from '../../store/themeSlice';
import {
    selectMarketType,
    selectConnected,
    selectGlobalStats,
    setMarketType,
} from '../../store/tradingSlice';
import {
    selectRightDrawerOpen,
    toggleRightDrawer,
    setCommandPaletteOpen,
} from '../../store/uiSlice';
import { formatSignedCurrency, formatCurrency } from '../ui';
import { QuantiVisionMark } from '../BrandLogo';

export const Navbar = ({ activeView, onViewChange }) => {
    const dispatch = useDispatch();
    const theme = useSelector(selectTheme);
    const marketType = useSelector(selectMarketType);
    const connected = useSelector(selectConnected);
    const stats = useSelector(selectGlobalStats);
    const rightDrawerOpen = useSelector(selectRightDrawerOpen);

    const handleMarketSwitch = (type) => {
        if (type !== marketType) {
            dispatch(setMarketType(type));
        }
    };

    const netPnl = stats?.netPnl || 0;
    const capital = stats?.capital || 0;
    const isProfit = netPnl >= 0;

    return (
        <header className="navbar">
            {/* Brand + Market Switch */}
            <div className="flex items-center gap-3 min-w-0">
                <button
                    onClick={() => onViewChange?.('dashboard')}
                    className="flex items-center gap-2 shrink-0 text-left group"
                    title="QuantiVision Terminal"
                >
                    <QuantiVisionMark size={28} />
                    <div className="hidden sm:flex flex-col leading-none">
                        <span className="text-[13px] font-semibold tracking-tight" style={{ color: 'var(--text-primary)' }}>
                            QuantiVision
                        </span>
                        <span className="text-[9px] font-mono uppercase tracking-[0.14em]" style={{ color: 'var(--text-muted)' }}>
                            Terminal
                        </span>
                    </div>
                </button>

                <div className="h-4 w-px hidden sm:block" style={{ background: 'var(--border-default)' }} />

                {/* Venue Switcher */}
                <div className="segmented-control">
                    <button
                        onClick={() => handleMarketSwitch('crypto')}
                        className={`segmented-btn ${marketType === 'crypto' ? 'active' : ''}`}
                    >
                        <span
                            className="w-1.5 h-1.5 rounded-full"
                            style={{ background: marketType === 'crypto' ? '#f59e0b' : 'var(--text-muted)' }}
                        />
                        Crypto
                    </button>
                    <button
                        onClick={() => handleMarketSwitch('stocks')}
                        className={`segmented-btn ${marketType === 'stocks' ? 'active' : ''}`}
                    >
                        <span
                            className="w-1.5 h-1.5 rounded-full"
                            style={{ background: marketType === 'stocks' ? '#10b981' : 'var(--text-muted)' }}
                        />
                        Equities
                    </button>
                </div>

                {/* Quick Command Search */}
                <button
                    onClick={() => dispatch(setCommandPaletteOpen(true))}
                    className="hidden md:flex items-center gap-2 px-2.5 h-7 rounded-md text-xs transition-colors"
                    style={{
                        background: 'var(--bg-tertiary)',
                        border: '1px solid var(--border-subtle)',
                        color: 'var(--text-muted)',
                    }}
                    title="Search symbols or views (Ctrl+K)"
                >
                    <Search className="w-3.5 h-3.5" />
                    <span>Jump to symbol...</span>
                    <kbd
                        className="ml-2 px-1 py-0.5 text-[10px] font-mono rounded"
                        style={{
                            background: 'var(--bg-secondary)',
                            border: '1px solid var(--border-default)',
                            color: 'var(--text-secondary)',
                        }}
                    >
                        Ctrl K
                    </kbd>
                </button>
            </div>

            {/* Right Telemetry & Actions */}
            <div className="flex items-center gap-2 shrink-0">
                {/* Mobile Search Button */}
                <button
                    onClick={() => dispatch(setCommandPaletteOpen(true))}
                    className="md:hidden btn btn-icon btn-ghost"
                    title="Search (Ctrl+K)"
                >
                    <Search className="w-3.5 h-3.5" />
                </button>

                {/* Kill-Switch Alert Pill */}
                {stats.killSwitchActive && (
                    <button
                        onClick={() => onViewChange?.('positions')}
                        className="pill pill-danger cursor-pointer"
                        title={stats.killSwitchReason || 'Trading Halted'}
                    >
                        <ShieldAlert className="w-3 h-3" />
                        <span>HALTED</span>
                    </button>
                )}

                {/* Equity + P&L Strip */}
                <div
                    className="flex items-center gap-3 px-2.5 h-7 rounded-md text-xs"
                    style={{
                        background: 'var(--bg-tertiary)',
                        border: '1px solid var(--border-subtle)',
                    }}
                >
                    <div className="hidden lg:flex items-center gap-1.5">
                        <span className="text-[10px] uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
                            Equity
                        </span>
                        <span className="font-mono font-semibold" style={{ color: 'var(--text-primary)' }}>
                            {formatCurrency(capital)}
                        </span>
                    </div>
                    <div className="hidden lg:block h-3 w-px" style={{ background: 'var(--border-default)' }} />
                    <div className="flex items-center gap-1.5">
                        <span className="text-[10px] uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
                            P&amp;L
                        </span>
                        <span className={`font-mono font-semibold ${isProfit ? 'price-up' : 'price-down'}`}>
                            {formatSignedCurrency(netPnl)}
                        </span>
                    </div>
                </div>

                {/* Live Feed Dot */}
                <div
                    className="flex items-center gap-1.5 px-2 h-7 rounded-md text-[11px] font-medium"
                    style={{
                        background: connected ? 'var(--accent-success-soft)' : 'var(--accent-danger-soft)',
                        color: connected ? 'var(--accent-success)' : 'var(--accent-danger)',
                    }}
                    title={connected ? 'WebSocket feed connected' : 'Reconnecting to backend...'}
                >
                    <span
                        className={`w-1.5 h-1.5 rounded-full ${connected ? 'animate-pulse' : ''}`}
                        style={{ background: connected ? 'var(--accent-success)' : 'var(--accent-danger)' }}
                    />
                    <span className="hidden sm:inline">{connected ? 'LIVE' : 'OFFLINE'}</span>
                </div>

                {/* Theme Cycle: Black (Noir) -> Slate Dark -> Light */}
                <button
                    onClick={() => dispatch(toggleTheme())}
                    className="btn btn-icon btn-ghost"
                    title={
                        theme === 'black'
                            ? 'Theme: Black & Silver (click for Slate Dark)'
                            : theme === 'dark'
                                ? 'Theme: Slate Dark (click for Light)'
                                : 'Theme: Light (click for Black & Silver)'
                    }
                >
                    {theme === 'black' ? (
                        <Contrast className="w-3.5 h-3.5" />
                    ) : theme === 'dark' ? (
                        <Moon className="w-3.5 h-3.5" />
                    ) : (
                        <Sun className="w-3.5 h-3.5" />
                    )}
                </button>

                {/* Settings Shortcut */}
                <button
                    onClick={() => onViewChange?.('settings')}
                    className="btn btn-icon btn-ghost"
                    style={
                        activeView === 'settings'
                            ? {
                                  background: 'var(--bg-active)',
                                  color: 'var(--accent-primary)',
                                  borderColor: 'var(--accent-primary-border)',
                              }
                            : undefined
                    }
                    title="Brokers & Settings"
                >
                    <Settings className="w-3.5 h-3.5" />
                </button>

                {/* Flexible Inspector Rail Toggle */}
                <button
                    onClick={() => dispatch(toggleRightDrawer())}
                    className="btn btn-icon btn-ghost"
                    style={
                        rightDrawerOpen
                            ? {
                                  background: 'var(--bg-active)',
                                  color: 'var(--accent-primary)',
                                  borderColor: 'var(--accent-primary-border)',
                              }
                            : undefined
                    }
                    title={rightDrawerOpen ? 'Hide Order & Risk Drawer' : 'Show Order & Risk Drawer'}
                >
                    {rightDrawerOpen ? (
                        <PanelRightClose className="w-3.5 h-3.5" />
                    ) : (
                        <PanelRight className="w-3.5 h-3.5" />
                    )}
                </button>
            </div>
        </header>
    );
};

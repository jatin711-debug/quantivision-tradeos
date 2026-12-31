/**
 * Nautilus Terminal — Main Application Shell
 * Flexible multi-view institutional workspace with collapsible inspector & blotter.
 */

import { useState, useEffect, lazy, Suspense } from 'react';
import { useSelector, useDispatch } from 'react-redux';
import { Activity, ChevronDown, ChevronUp, Columns2, Layers, History, Cpu, Loader2 } from 'lucide-react';
import { useWebSocket } from './hooks/useWebSocket';

import {
    selectConnected,
    selectActiveSymbol,
    selectActiveCoinData,
    selectCoins,
    selectAllPositions,
    selectTrades,
    selectMarketType,
} from './store/tradingSlice';
import { selectTheme, setTheme } from './store/themeSlice';
import {
    selectRightDrawerOpen,
    setRightDrawerOpen,
    selectBottomPanelCollapsed,
    toggleBottomPanel,
    selectBottomTab,
    setBottomTab,
} from './store/uiSlice';

import { Navbar } from './components/layout/Navbar';
import { Sidebar } from './components/layout/Sidebar';
import { CommandPalette } from './components/CommandPalette';
import { BootScreen } from './components/BootScreen';

import { ChartSection } from './components/ChartSection';
import { PositionsPanel } from './components/PositionsPanel';
import { TradeHistory } from './components/TradeHistory';
import { CoinTabs } from './components/CoinTabs';

import { AccountCard } from './components/widgets/AccountCard';
import { SignalPanel } from './components/widgets/SignalPanel';
import { QuickTrade } from './components/widgets/QuickTrade';
import { WatchlistWidget } from './components/widgets/WatchlistWidget';
import { AnalyticsWidget } from './components/widgets/AnalyticsWidget';
import { RiskKillSwitchWidget } from './components/widgets/RiskKillSwitchWidget';

const BacktestLabView = lazy(() => import('./components/BacktestLabView').then((m) => ({ default: m.BacktestLabView })));
const MarketsView = lazy(() => import('./components/views/MarketsView').then((m) => ({ default: m.MarketsView })));
const PositionsView = lazy(() => import('./components/views/PositionsView').then((m) => ({ default: m.PositionsView })));
const BlotterView = lazy(() => import('./components/views/BlotterView').then((m) => ({ default: m.BlotterView })));
const AnalyticsView = lazy(() => import('./components/views/AnalyticsView').then((m) => ({ default: m.AnalyticsView })));
const AutomationView = lazy(() => import('./components/views/AutomationView'));
const SettingsView = lazy(() => import('./components/views/SettingsView').then((m) => ({ default: m.SettingsView })));

const ViewFallback = () => (
    <div className="h-full flex items-center justify-center gap-2 text-xs" style={{ color: 'var(--text-muted)' }}>
        <Loader2 className="w-4 h-4 animate-spin" />
        <span>Loading view...</span>
    </div>
);

const WS_URLS = {
    crypto: 'ws://localhost:8000/ws/crypto',
    stocks: 'ws://localhost:8000/ws/stocks',
};

const InlineIndicatorStrip = ({ coinData }) => {
    const ind = coinData?.indicators || {};
    const fields = [
        ['EMA 9', ind.ema_9], ['EMA 21', ind.ema_21], ['EMA 50', ind.ema_50],
        ['VWAP', ind.vwap], ['RSI 14', ind.rsi_14], ['MACD', ind.macd],
        ['ATR 14', ind.atr_14], ['BB Upper', ind.bb_upper], ['BB Lower', ind.bb_lower],
        ['VP POC', ind.vp_poc], ['VP VAH', ind.vp_vah], ['VP VAL', ind.vp_val],
        ['SMC Trend', ind.smc_trend], ['Squeeze Mom', ind.squeeze_momentum], ['FVG Score', ind.fvg_imbalance_score],
        ['Swing High', ind.smc_swing_high], ['Swing Low', ind.smc_swing_low], ['Vol Ratio', ind.vol_ratio],
    ];
    return (
        <div className="surface-panel h-full overflow-auto p-2.5">
            <div className="grid grid-cols-3 sm:grid-cols-4 md:grid-cols-6 gap-2">
                {fields.map(([label, raw]) => {
                    const num = Number(raw);
                    const hasVal = raw !== undefined && raw !== null && Number.isFinite(num);
                    return (
                        <div key={label} className="surface-subtle px-2.5 py-2">
                            <div className="text-[10px]" style={{ color: 'var(--text-muted)' }}>{label}</div>
                            <div className="font-mono text-xs font-semibold mt-0.5">
                                {!hasVal ? '--' : Math.abs(num) >= 100 ? num.toFixed(2) : num.toFixed(4)}
                            </div>
                        </div>
                    );
                })}
            </div>
        </div>
    );
};

function App() {
    const dispatch = useDispatch();
    const theme = useSelector(selectTheme);
    const [activeView, setActiveView] = useState('dashboard');
    const [bootComplete, setBootComplete] = useState(false);

    const marketType = useSelector(selectMarketType);
    const connected = useSelector(selectConnected);
    const activeSymbol = useSelector(selectActiveSymbol);
    const activeCoinData = useSelector(selectActiveCoinData);
    const coins = useSelector(selectCoins);
    const allPositions = useSelector(selectAllPositions);
    const trades = useSelector(selectTrades);

    const rightDrawerOpen = useSelector(selectRightDrawerOpen);
    const bottomCollapsed = useSelector(selectBottomPanelCollapsed);
    const bottomTab = useSelector(selectBottomTab);

    useEffect(() => {
        document.documentElement.setAttribute('data-theme', theme);
    }, [theme]);

    const { sendMessage } = useWebSocket(WS_URLS[marketType]);

    // Show institutional Boot / GPU Pre-Warm screen on initial launch until ready or skipped
    const hasMarketData = Object.keys(coins).length > 0;
    if (!bootComplete) {
        return (
            <BootScreen
                wsConnected={connected}
                hasMarketData={hasMarketData}
                onReady={() => setBootComplete(true)}
                onSkip={() => setBootComplete(true)}
            />
        );
    }

    // Allow jumping straight into Backtest Lab or Settings even before live feed finishes preloading
    const needsLiveFeed = !['backtest', 'settings'].includes(activeView);
    if (needsLiveFeed && (!connected || !hasMarketData)) {
        return (
            <div
                className="min-h-screen flex items-center justify-center p-6"
                style={{ background: 'var(--bg-canvas)' }}
            >
                <div className="surface-panel p-8 max-w-md w-full text-center space-y-5">
                    <div
                        className="w-12 h-12 rounded-xl mx-auto flex items-center justify-center"
                        style={{ background: 'var(--bg-active)', color: 'var(--accent-primary)' }}
                    >
                        <Activity className="w-6 h-6 animate-pulse" />
                    </div>
                    <div>
                        <h2 className="text-base font-semibold">QuantiVision Terminal</h2>
                        <p className="text-xs mt-1" style={{ color: 'var(--text-muted)' }}>
                            Connecting to {marketType === 'stocks' ? 'US Equities' : 'Crypto'} stream on localhost:8000...
                        </p>
                    </div>
                    <div className="flex items-center justify-center gap-2">
                        <button onClick={() => setActiveView('backtest')} className="btn btn-primary">
                            Open Backtest Lab
                        </button>
                        <button
                            onClick={() => dispatch(setTheme(theme === 'dark' ? 'light' : 'dark'))}
                            className="btn btn-ghost"
                        >
                            {theme === 'dark' ? 'Light Mode' : 'Dark Mode'}
                        </button>
                    </div>
                </div>
            </div>
        );
    }

    const renderMainContent = () => {
        switch (activeView) {
            case 'backtest':
                return <Suspense fallback={<ViewFallback />}><BacktestLabView /></Suspense>;
            case 'watchlist':
                return (
                    <Suspense fallback={<ViewFallback />}>
                        <MarketsView
                            sendMessage={sendMessage}
                            onOpenChart={() => setActiveView('dashboard')}
                        />
                    </Suspense>
                );
            case 'positions':
                return <Suspense fallback={<ViewFallback />}><PositionsView sendMessage={sendMessage} /></Suspense>;
            case 'history':
                return <Suspense fallback={<ViewFallback />}><BlotterView /></Suspense>;
            case 'analytics':
                return <Suspense fallback={<ViewFallback />}><AnalyticsView /></Suspense>;
            case 'automation':
                return <Suspense fallback={<ViewFallback />}><AutomationView key={marketType} onViewChange={setActiveView} /></Suspense>;
            case 'settings':
                return <Suspense fallback={<ViewFallback />}><SettingsView onViewChange={setActiveView} /></Suspense>;
            case 'dashboard':
            default:
                return (
                    <div className="h-full flex flex-col gap-2.5 min-h-0">
                        {/* Single-row Live Instrument Strip */}
                        <div className="shrink-0">
                            <CoinTabs
                                coins={Object.keys(coins)}
                                activeSymbol={activeSymbol}
                                sendMessage={sendMessage}
                                data={{ coins }}
                                marketType={marketType}
                            />
                        </div>

                        {/* Primary Chart Canvas — always gets priority vertical space */}
                        <div className="flex-1 min-h-0 overflow-hidden">
                            <ChartSection />
                        </div>

                        {/* Flexible, Collapsible Bottom Blotter */}
                        <div
                            className="shrink-0 flex flex-col min-h-0 transition-all"
                            style={{ height: bottomCollapsed ? '34px' : '196px' }}
                        >
                            {/* Blotter Control Bar */}
                            <div
                                className="flex items-center justify-between px-2.5 h-[34px] rounded-t-lg shrink-0"
                                style={{
                                    background: 'var(--bg-secondary)',
                                    border: '1px solid var(--border-default)',
                                    borderBottom: bottomCollapsed ? '1px solid var(--border-default)' : 'none',
                                    borderRadius: bottomCollapsed ? '8px' : '8px 8px 0 0',
                                }}
                            >
                                <div className="flex items-center gap-1">
                                    {[
                                        { id: 'split', label: 'Split', icon: Columns2 },
                                        { id: 'positions', label: `Positions (${allPositions.length})`, icon: Layers },
                                        { id: 'history', label: `Executions (${trades.length})`, icon: History },
                                        { id: 'indicators', label: 'Indicators', icon: Cpu },
                                    ].map((t) => {
                                        const Icon = t.icon;
                                        const isActive = !bottomCollapsed && bottomTab === t.id;
                                        return (
                                            <button
                                                key={t.id}
                                                onClick={() => dispatch(setBottomTab(t.id))}
                                                className="flex items-center gap-1.5 px-2 py-1 rounded text-[11px] font-medium transition-colors"
                                                style={{
                                                    background: isActive ? 'var(--bg-elevated)' : 'transparent',
                                                    color: isActive ? 'var(--text-primary)' : 'var(--text-muted)',
                                                }}
                                            >
                                                <Icon className="w-3 h-3" />
                                                <span>{t.label}</span>
                                            </button>
                                        );
                                    })}
                                </div>

                                <button
                                    onClick={() => dispatch(toggleBottomPanel())}
                                    className="flex items-center gap-1 px-2 py-0.5 rounded text-[11px] hover:bg-white/5"
                                    style={{ color: 'var(--text-muted)' }}
                                    title={bottomCollapsed ? 'Expand blotter' : 'Collapse blotter to maximize chart'}
                                >
                                    {bottomCollapsed ? (
                                        <>
                                            <ChevronUp className="w-3.5 h-3.5" />
                                            <span className="hidden sm:inline">Expand</span>
                                        </>
                                    ) : (
                                        <>
                                            <ChevronDown className="w-3.5 h-3.5" />
                                            <span className="hidden sm:inline">Collapse</span>
                                        </>
                                    )}
                                </button>
                            </div>

                            {/* Blotter Content */}
                            {!bottomCollapsed && (
                                <div className="flex-1 min-h-0 pt-1.5">
                                    {bottomTab === 'split' && (
                                        <div className="h-full grid grid-cols-1 md:grid-cols-2 gap-2.5">
                                            <PositionsPanel sendMessage={sendMessage} compact />
                                            <TradeHistory trades={trades} compact />
                                        </div>
                                    )}
                                    {bottomTab === 'positions' && (
                                        <PositionsPanel sendMessage={sendMessage} compact />
                                    )}
                                    {bottomTab === 'history' && (
                                        <TradeHistory trades={trades} compact limit={50} />
                                    )}
                                    {bottomTab === 'indicators' && (
                                        <InlineIndicatorStrip coinData={activeCoinData} />
                                    )}
                                </div>
                            )}
                        </div>
                    </div>
                );
        }
    };

    const showInspector = rightDrawerOpen && activeView === 'dashboard';

    return (
        <div className="terminal-shell">
            <Navbar activeView={activeView} onViewChange={setActiveView} />
            <Sidebar
                activeView={activeView}
                onViewChange={setActiveView}
                sendMessage={sendMessage}
            />

            <div className="terminal-body">
                <main className="terminal-main p-2.5">
                    {renderMainContent()}
                </main>

                {/* Mobile/Narrow Overlay Backdrop when Inspector Drawer is open */}
                {showInspector && (
                    <div
                        className="fixed inset-0 z-30 lg:hidden"
                        style={{ background: 'rgba(0, 0, 0, 0.45)' }}
                        onClick={() => dispatch(setRightDrawerOpen(false))}
                    />
                )}

                {/* Collapsible Right Inspector Rail */}
                {showInspector && (
                    <aside className="terminal-inspector p-2.5 space-y-2.5">
                        <QuickTrade sendMessage={sendMessage} />
                        <RiskKillSwitchWidget sendMessage={sendMessage} />
                        <AccountCard />
                        <SignalPanel sendMessage={sendMessage} />
                        <WatchlistWidget sendMessage={sendMessage} />
                        <AnalyticsWidget />
                    </aside>
                )}
            </div>

            <CommandPalette sendMessage={sendMessage} onViewChange={setActiveView} />
        </div>
    );
}

export default App;

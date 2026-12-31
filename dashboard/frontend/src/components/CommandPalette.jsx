/**
 * CommandPalette — Fast Ctrl+K symbol jump, dynamic ticker add, and workspace navigation
 */

import { useEffect, useState, useMemo } from 'react';
import { useSelector, useDispatch } from 'react-redux';
import { Search, Plus, ArrowRight, X, LayoutDashboard, FlaskConical, Compass, Layers, History, BarChart3, Settings, Bot } from 'lucide-react';
import {
    selectCommandPaletteOpen,
    setCommandPaletteOpen,
} from '../store/uiSlice';
import {
    selectCoins,
    selectMarketType,
    setActiveSymbol,
} from '../store/tradingSlice';
import { formatPrice, formatPct, normalizeSignal } from './ui';

const QUICK_VIEWS = [
    { id: 'dashboard', label: 'Trading Terminal', icon: LayoutDashboard },
    { id: 'backtest', label: 'Backtest & ML Lab', icon: FlaskConical },
    { id: 'watchlist', label: 'Markets & Screener', icon: Compass },
    { id: 'positions', label: 'Positions & Risk', icon: Layers },
    { id: 'automation', label: 'Paper Automation', icon: Bot },
    { id: 'history', label: 'Execution Blotter', icon: History },
    { id: 'analytics', label: 'Analytics & Telemetry', icon: BarChart3 },
    { id: 'settings', label: 'Brokers & Settings', icon: Settings },
];

export const CommandPalette = ({ sendMessage, onViewChange }) => {
    const dispatch = useDispatch();
    const isOpen = useSelector(selectCommandPaletteOpen);
    const coins = useSelector(selectCoins);
    const marketType = useSelector(selectMarketType);
    const [query, setQuery] = useState('');

    useEffect(() => {
        const onKeyDown = (e) => {
            if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
                e.preventDefault();
                dispatch(setCommandPaletteOpen(!isOpen));
            } else if (e.key === 'Escape' && isOpen) {
                dispatch(setCommandPaletteOpen(false));
            }
        };
        window.addEventListener('keydown', onKeyDown);
        return () => window.removeEventListener('keydown', onKeyDown);
    }, [dispatch, isOpen]);

    useEffect(() => {
        if (!isOpen) setQuery('');
    }, [isOpen]);

    const loadedSymbols = useMemo(() => {
        const q = query.trim().toLowerCase();
        return Object.entries(coins || {}).filter(([sym]) =>
            !q || sym.toLowerCase().includes(q)
        );
    }, [coins, query]);

    const matchingViews = useMemo(() => {
        const q = query.trim().toLowerCase();
        return QUICK_VIEWS.filter((v) => !q || v.label.toLowerCase().includes(q));
    }, [query]);

    if (!isOpen) return null;

    const cleanQuery = query.trim().toUpperCase();
    const candidateSym =
        marketType === 'stocks'
            ? cleanQuery
            : cleanQuery.endsWith('USDT')
                ? cleanQuery
                : cleanQuery
                    ? `${cleanQuery}USDT`
                    : '';
    const canAddCustom = cleanQuery.length >= 2 && !coins[candidateSym];

    const handleSelectSymbol = (sym) => {
        dispatch(setActiveSymbol(sym));
        sendMessage?.({ action: 'switch_symbol', symbol: sym });
        onViewChange?.('dashboard');
        dispatch(setCommandPaletteOpen(false));
    };

    const handleAddSymbol = () => {
        if (!candidateSym) return;
        sendMessage?.({
            action: marketType === 'stocks' ? 'add_stock' : 'add_coin',
            symbol: candidateSym,
        });
        dispatch(setActiveSymbol(candidateSym));
        onViewChange?.('dashboard');
        dispatch(setCommandPaletteOpen(false));
    };

    return (
        <div
            className="fixed inset-0 z-50 flex items-start justify-center pt-[12vh] px-4"
            style={{ background: 'rgba(0, 0, 0, 0.65)', backdropFilter: 'blur(4px)' }}
            onClick={() => dispatch(setCommandPaletteOpen(false))}
        >
            <div
                className="w-full max-w-lg rounded-xl overflow-hidden"
                style={{
                    background: 'var(--bg-secondary)',
                    border: '1px solid var(--border-strong)',
                    boxShadow: 'var(--shadow-lg)',
                }}
                onClick={(e) => e.stopPropagation()}
            >
                <div
                    className="flex items-center gap-2.5 px-3.5 py-3"
                    style={{ borderBottom: '1px solid var(--border-subtle)' }}
                >
                    <Search className="w-4 h-4 shrink-0" style={{ color: 'var(--text-muted)' }} />
                    <input
                        type="text"
                        value={query}
                        onChange={(e) => setQuery(e.target.value)}
                        onKeyDown={(e) => {
                            if (e.key === 'Enter') {
                                if (loadedSymbols.length > 0) {
                                    handleSelectSymbol(loadedSymbols[0][0]);
                                } else if (canAddCustom) {
                                    handleAddSymbol();
                                }
                            }
                        }}
                        placeholder={`Search ${marketType === 'stocks' ? 'US equities (e.g. NVDA, TSLA)' : 'crypto pairs (e.g. ETH, SOL, AVAX)'} or views...`}
                        className="flex-1 bg-transparent text-sm outline-none"
                        style={{ color: 'var(--text-primary)' }}
                        autoFocus
                    />
                    <button
                        onClick={() => dispatch(setCommandPaletteOpen(false))}
                        className="p-1 rounded hover:bg-white/5"
                        style={{ color: 'var(--text-muted)' }}
                    >
                        <X className="w-4 h-4" />
                    </button>
                </div>

                <div className="max-h-[55vh] overflow-y-auto p-2 space-y-3">
                    {canAddCustom && (
                        <div>
                            <div className="px-2 py-1 text-[10px] font-semibold uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
                                Add Live Feed
                            </div>
                            <button
                                onClick={handleAddSymbol}
                                className="w-full flex items-center justify-between px-3 py-2 rounded-md text-xs hover:bg-white/5 transition-colors"
                            >
                                <span className="flex items-center gap-2 font-medium" style={{ color: 'var(--accent-primary)' }}>
                                    <Plus className="w-3.5 h-3.5" />
                                    Add &amp; stream <span className="font-mono font-bold">{candidateSym}</span>
                                </span>
                                <span className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                                    Enter ↵
                                </span>
                            </button>
                        </div>
                    )}

                    {loadedSymbols.length > 0 && (
                        <div>
                            <div className="px-2 py-1 text-[10px] font-semibold uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
                                Active {marketType === 'stocks' ? 'Equities' : 'Crypto Pairs'}
                            </div>
                            {loadedSymbols.map(([sym, data]) => {
                                const { changePct } = normalizeSignal(data);
                                return (
                                    <button
                                        key={sym}
                                        onClick={() => handleSelectSymbol(sym)}
                                        className="w-full flex items-center justify-between px-3 py-2 rounded-md text-xs hover:bg-white/5 transition-colors"
                                    >
                                        <span className="font-mono font-semibold" style={{ color: 'var(--text-primary)' }}>
                                            {sym}
                                        </span>
                                        <div className="flex items-center gap-3 font-mono">
                                            <span>{formatPrice(data.price)}</span>
                                            <span className={changePct >= 0 ? 'price-up' : 'price-down'}>
                                                {formatPct(changePct)}
                                            </span>
                                        </div>
                                    </button>
                                );
                            })}
                        </div>
                    )}

                    {matchingViews.length > 0 && (
                        <div>
                            <div className="px-2 py-1 text-[10px] font-semibold uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
                                Workspace Views
                            </div>
                            {matchingViews.map((v) => {
                                const Icon = v.icon;
                                return (
                                    <button
                                        key={v.id}
                                        onClick={() => {
                                            onViewChange?.(v.id);
                                            dispatch(setCommandPaletteOpen(false));
                                        }}
                                        className="w-full flex items-center justify-between px-3 py-2 rounded-md text-xs hover:bg-white/5 transition-colors"
                                    >
                                        <span className="flex items-center gap-2" style={{ color: 'var(--text-secondary)' }}>
                                            <Icon className="w-3.5 h-3.5" />
                                            {v.label}
                                        </span>
                                        <ArrowRight className="w-3 h-3" style={{ color: 'var(--text-muted)' }} />
                                    </button>
                                );
                            })}
                        </div>
                    )}
                </div>
            </div>
        </div>
    );
};

/**
 * CoinTabs — Compact Single-Row Live Ticker Strip with Dynamic Add/Remove
 */

import { useDispatch } from 'react-redux';
import { useState, useEffect, useRef } from 'react';
import { Plus, X, Loader2, Search } from 'lucide-react';
import { setActiveSymbol } from '../store/tradingSlice';
import { formatPrice, formatPct, normalizeSignal } from './ui';

const TOP_COINS = [
    { s: 'BTC', n: 'Bitcoin' }, { s: 'ETH', n: 'Ethereum' }, { s: 'SOL', n: 'Solana' },
    { s: 'BNB', n: 'BNB' }, { s: 'XRP', n: 'Ripple' }, { s: 'ADA', n: 'Cardano' },
    { s: 'AVAX', n: 'Avalanche' }, { s: 'DOGE', n: 'Dogecoin' }, { s: 'DOT', n: 'Polkadot' },
    { s: 'LINK', n: 'Chainlink' }, { s: 'UNI', n: 'Uniswap' }, { s: 'LTC', n: 'Litecoin' },
    { s: 'NEAR', n: 'NEAR Protocol' }, { s: 'ATOM', n: 'Cosmos' }, { s: 'AAVE', n: 'Aave' },
    { s: 'ARB', n: 'Arbitrum' }, { s: 'OP', n: 'Optimism' }, { s: 'SUI', n: 'Sui' },
    { s: 'APT', n: 'Aptos' }, { s: 'INJ', n: 'Injective' }, { s: 'RENDER', n: 'Render' },
    { s: 'FIL', n: 'Filecoin' }, { s: 'ETC', n: 'Ethereum Classic' }, { s: 'TRX', n: 'TRON' },
];

const TOP_STOCKS = [
    { s: 'AAPL', n: 'Apple' }, { s: 'MSFT', n: 'Microsoft' }, { s: 'NVDA', n: 'NVIDIA' },
    { s: 'AMZN', n: 'Amazon' }, { s: 'GOOGL', n: 'Alphabet' }, { s: 'META', n: 'Meta' },
    { s: 'TSLA', n: 'Tesla' }, { s: 'AMD', n: 'AMD' }, { s: 'SPY', n: 'SPDR S&P 500' },
    { s: 'QQQ', n: 'Invesco QQQ' }, { s: 'JPM', n: 'JPMorgan Chase' }, { s: 'V', n: 'Visa' },
    { s: 'NFLX', n: 'Netflix' }, { s: 'COIN', n: 'Coinbase' }, { s: 'PLTR', n: 'Palantir' },
    { s: 'AVGO', n: 'Broadcom' }, { s: 'CRM', n: 'Salesforce' }, { s: 'UBER', n: 'Uber' },
    { s: 'COST', n: 'Costco' }, { s: 'DIS', n: 'Disney' }, { s: 'BA', n: 'Boeing' },
    { s: 'INTC', n: 'Intel' }, { s: 'WMT', n: 'Walmart' }, { s: 'GS', n: 'Goldman Sachs' },
];

export const CoinTabs = ({ coins, activeSymbol, sendMessage, data, marketType = 'crypto' }) => {
    const dispatch = useDispatch();
    const [isAdding, setIsAdding] = useState(false);
    const [searchQuery, setSearchQuery] = useState('');
    const [pendingSymbol, setPendingSymbol] = useState(null);
    const dropdownRef = useRef(null);

    const isStocks = marketType === 'stocks';
    const assetList = isStocks ? TOP_STOCKS : TOP_COINS;

    const handleSelect = (symbol) => {
        dispatch(setActiveSymbol(symbol));
        sendMessage?.({ action: 'switch_symbol', symbol });
    };

    const handleRemove = (e, symbol) => {
        e.stopPropagation();
        if (coins.length <= 1) return;
        sendMessage?.({ action: 'remove_symbol', symbol });
    };

    const handleAddAsset = (rawSymbol) => {
        const clean = rawSymbol.trim().toUpperCase();
        if (!clean) return;
        const fullSymbol = isStocks ? clean : clean.endsWith('USDT') ? clean : `${clean}USDT`;
        setPendingSymbol(fullSymbol);
        sendMessage?.({
            action: isStocks ? 'add_stock' : 'add_coin',
            symbol: fullSymbol,
        });
        setSearchQuery('');
        setIsAdding(false);
    };

    // Clear pending loader once symbol appears or after safety timeout
    useEffect(() => {
        if (!pendingSymbol) return;
        if (coins.includes(pendingSymbol)) {
            dispatch(setActiveSymbol(pendingSymbol));
            setPendingSymbol(null);
            return;
        }
        const timer = setTimeout(() => setPendingSymbol(null), 10000);
        return () => clearTimeout(timer);
    }, [pendingSymbol, coins, dispatch]);

    // Close dropdown on outside click
    useEffect(() => {
        if (!isAdding) return;
        const onClick = (e) => {
            if (dropdownRef.current && !dropdownRef.current.contains(e.target)) {
                setIsAdding(false);
            }
        };
        document.addEventListener('mousedown', onClick);
        return () => document.removeEventListener('mousedown', onClick);
    }, [isAdding]);

    const filteredAssets = assetList
        .filter((c) => !coins.includes(isStocks ? c.s : `${c.s}USDT`))
        .filter(
            (c) =>
                c.s.toLowerCase().includes(searchQuery.toLowerCase()) ||
                c.n.toLowerCase().includes(searchQuery.toLowerCase())
        );

    const customTicker = searchQuery.trim().toUpperCase();
    const customFull = customTicker
        ? isStocks
            ? customTicker
            : customTicker.endsWith('USDT')
                ? customTicker
                : `${customTicker}USDT`
        : '';
    const canAddCustom = customTicker.length >= 2 && !coins.includes(customFull);

    return (
        <div
            className="flex items-center gap-1.5 px-2 py-1.5 rounded-lg"
            style={{
                background: 'var(--bg-secondary)',
                border: '1px solid var(--border-default)',
            }}
        >
            {/* Scrollable ticker strip */}
            <div className="flex items-center gap-1.5 overflow-x-auto flex-1 min-w-0">
                {coins.map((symbol) => {
                    const coinData = data?.coins?.[symbol] || {};
                    const { changePct } = normalizeSignal(coinData);
                    const isActive = activeSymbol === symbol;
                    const shortName = isStocks ? symbol : symbol.replace('USDT', '');
                    const hasPos = (coinData.positions || []).length > 0;

                    return (
                        <div
                            key={symbol}
                            role="button"
                            tabIndex={0}
                            onClick={() => handleSelect(symbol)}
                            onKeyDown={(e) => {
                                if (e.key === 'Enter' || e.key === ' ') handleSelect(symbol);
                            }}
                            className="group flex items-center gap-2 px-2.5 py-1 rounded-md cursor-pointer select-none shrink-0 transition-all"
                            style={{
                                background: isActive ? 'var(--bg-elevated)' : 'transparent',
                                border: `1px solid ${isActive ? 'var(--border-strong)' : 'transparent'}`,
                            }}
                        >
                            <div className="flex items-center gap-1.5">
                                {hasPos && (
                                    <span
                                        className="w-1.5 h-1.5 rounded-full"
                                        style={{ background: 'var(--accent-primary)' }}
                                        title="Open position"
                                    />
                                )}
                                <span
                                    className="text-xs font-semibold tracking-tight"
                                    style={{ color: isActive ? 'var(--text-primary)' : 'var(--text-secondary)' }}
                                >
                                    {shortName}
                                </span>
                            </div>

                            <span
                                className="text-[11px] font-mono"
                                style={{ color: isActive ? 'var(--text-primary)' : 'var(--text-muted)' }}
                            >
                                {formatPrice(coinData.price)}
                            </span>

                            <span
                                className={`text-[10px] font-mono font-medium ${
                                    changePct >= 0 ? 'price-up' : 'price-down'
                                }`}
                            >
                                {formatPct(changePct)}
                            </span>

                            {coins.length > 1 && (
                                <button
                                    onClick={(e) => handleRemove(e, symbol)}
                                    className="opacity-0 group-hover:opacity-100 p-0.5 rounded hover:bg-white/10 transition-opacity"
                                    style={{ color: 'var(--text-muted)' }}
                                    title={`Remove ${shortName}`}
                                >
                                    <X className="w-3 h-3" />
                                </button>
                            )}
                        </div>
                    );
                })}

                {pendingSymbol && (
                    <div
                        className="flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs shrink-0"
                        style={{
                            background: 'var(--bg-tertiary)',
                            color: 'var(--accent-primary)',
                        }}
                    >
                        <Loader2 className="w-3 h-3 animate-spin" />
                        <span className="font-mono">Loading {pendingSymbol}...</span>
                    </div>
                )}
            </div>

            {/* Add Asset Trigger & Popover */}
            <div className="relative shrink-0" ref={dropdownRef}>
                <button
                    onClick={() => setIsAdding((v) => !v)}
                    className="flex items-center gap-1 px-2.5 py-1 rounded-md text-xs font-medium transition-colors"
                    style={{
                        background: isAdding ? 'var(--bg-elevated)' : 'var(--bg-tertiary)',
                        border: '1px solid var(--border-subtle)',
                        color: isAdding ? 'var(--text-primary)' : 'var(--text-secondary)',
                    }}
                >
                    <Plus className="w-3.5 h-3.5" />
                    <span>Add {isStocks ? 'Ticker' : 'Pair'}</span>
                </button>

                {isAdding && (
                    <div
                        className="absolute top-full right-0 mt-1.5 w-64 rounded-lg z-50 overflow-hidden"
                        style={{
                            background: 'var(--bg-secondary)',
                            border: '1px solid var(--border-strong)',
                            boxShadow: 'var(--shadow-lg)',
                        }}
                    >
                        <div
                            className="flex items-center gap-2 px-2.5 py-2"
                            style={{ borderBottom: '1px solid var(--border-subtle)' }}
                        >
                            <Search className="w-3.5 h-3.5" style={{ color: 'var(--text-muted)' }} />
                            <input
                                type="text"
                                value={searchQuery}
                                onChange={(e) => setSearchQuery(e.target.value)}
                                onKeyDown={(e) => {
                                    if (e.key === 'Enter' && canAddCustom) {
                                        handleAddAsset(customTicker);
                                    }
                                }}
                                placeholder={isStocks ? 'Ticker (e.g. NVDA, TSLA)...' : 'Coin (e.g. AVAX, LINK)...'}
                                className="flex-1 bg-transparent text-xs outline-none"
                                style={{ color: 'var(--text-primary)' }}
                                autoFocus
                            />
                        </div>

                        <div className="max-h-60 overflow-y-auto p-1">
                            {canAddCustom && !filteredAssets.some((a) => a.s === customTicker) && (
                                <button
                                    onClick={() => handleAddAsset(customTicker)}
                                    className="w-full flex items-center justify-between px-2.5 py-1.5 rounded text-xs hover:bg-white/5"
                                    style={{ color: 'var(--accent-primary)' }}
                                >
                                    <span className="font-mono font-semibold">+ Add {customFull}</span>
                                    <span className="text-[10px]" style={{ color: 'var(--text-muted)' }}>Custom</span>
                                </button>
                            )}

                            {filteredAssets.length > 0 ? (
                                filteredAssets.map((asset) => (
                                    <button
                                        key={asset.s}
                                        onClick={() => handleAddAsset(asset.s)}
                                        className="w-full flex items-center justify-between px-2.5 py-1.5 rounded text-xs hover:bg-white/5 transition-colors"
                                    >
                                        <span className="font-mono font-semibold" style={{ color: 'var(--text-primary)' }}>
                                            {asset.s}
                                        </span>
                                        <span className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                                            {asset.n}
                                        </span>
                                    </button>
                                ))
                            ) : !canAddCustom ? (
                                <div className="px-3 py-4 text-center text-xs" style={{ color: 'var(--text-muted)' }}>
                                    No matching symbols
                                </div>
                            ) : null}
                        </div>
                    </div>
                )}
            </div>
        </div>
    );
};

/**
 * WatchlistWidget — Clickable Instrument Watchlist synced via switch_symbol
 */

import { useSelector, useDispatch } from 'react-redux';
import { selectCoins, selectActiveSymbol, setActiveSymbol, selectMarketType } from '../../store/tradingSlice';
import { formatPrice, formatPct, normalizeSignal } from '../ui';

export const WatchlistWidget = ({ sendMessage }) => {
    const dispatch = useDispatch();
    const coins = useSelector(selectCoins);
    const activeSymbol = useSelector(selectActiveSymbol);
    const marketType = useSelector(selectMarketType);
    const symbols = Object.keys(coins);

    const handleSelect = (symbol) => {
        dispatch(setActiveSymbol(symbol));
        sendMessage?.({ action: 'switch_symbol', symbol });
    };

    return (
        <div className="surface-panel">
            <div className="panel-header">
                <span className="panel-title">Watchlist</span>
                <span className="pill pill-neutral font-mono">{symbols.length}</span>
            </div>

            <div className="p-1.5 max-h-[180px] overflow-y-auto space-y-0.5">
                {symbols.map((symbol) => {
                    const data = coins[symbol];
                    const { changePct } = normalizeSignal(data);
                    const isPositive = changePct >= 0;
                    const displaySymbol = marketType === 'stocks' ? symbol : symbol.replace('USDT', '');

                    return (
                        <button
                            key={symbol}
                            onClick={() => handleSelect(symbol)}
                            className="w-full flex items-center justify-between px-2 py-1.5 rounded text-xs transition-colors hover:bg-white/5"
                            style={{
                                background: symbol === activeSymbol ? 'var(--bg-active)' : undefined,
                            }}
                        >
                            <span className="font-mono font-semibold">{displaySymbol}</span>
                            <div className="flex items-center gap-2 font-mono">
                                <span>{formatPrice(data?.price)}</span>
                                <span className={`text-[11px] w-14 text-right ${isPositive ? 'price-up' : 'price-down'}`}>
                                    {formatPct(changePct)}
                                </span>
                            </div>
                        </button>
                    );
                })}
            </div>
        </div>
    );
};

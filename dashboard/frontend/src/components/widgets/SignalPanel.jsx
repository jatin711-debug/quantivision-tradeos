/**
 * SignalPanel — Clickable Live Alpha Signals across Active Instruments
 */

import { useSelector, useDispatch } from 'react-redux';
import { selectCoins, selectActiveSymbol, selectMarketType, setActiveSymbol } from '../../store/tradingSlice';
import { formatPrice, normalizeSignal } from '../ui';

export const SignalPanel = ({ sendMessage }) => {
    const dispatch = useDispatch();
    const coins = useSelector(selectCoins);
    const activeSymbol = useSelector(selectActiveSymbol);
    const marketType = useSelector(selectMarketType);
    const symbols = Object.keys(coins);

    const handleSelect = (sym) => {
        dispatch(setActiveSymbol(sym));
        sendMessage?.({ action: 'switch_symbol', symbol: sym });
    };

    return (
        <div className="surface-panel">
            <div className="panel-header">
                <div className="flex items-center gap-1.5">
                    <span className="panel-title">Alpha Signals</span>
                    <span className="w-1.5 h-1.5 rounded-full animate-pulse" style={{ background: 'var(--accent-success)' }} />
                </div>
                <span className="text-[10px] font-mono" style={{ color: 'var(--text-muted)' }}>
                    {symbols.length} feeds
                </span>
            </div>

            <div className="p-1.5 max-h-[180px] overflow-y-auto space-y-0.5">
                {symbols.length > 0 ? (
                    symbols.map((sym) => {
                        const data = coins[sym];
                        const { direction, confidence } = normalizeSignal(data);
                        const shortName = marketType === 'stocks' ? sym : sym.replace('USDT', '');
                        const pillClass =
                            direction === 'BUY'
                                ? 'pill-success'
                                : direction === 'SELL'
                                    ? 'pill-danger'
                                    : 'pill-neutral';

                        return (
                            <button
                                key={sym}
                                onClick={() => handleSelect(sym)}
                                className="w-full flex items-center justify-between px-2 py-1.5 rounded text-xs transition-colors"
                                style={{
                                    background: sym === activeSymbol ? 'var(--bg-active)' : 'transparent',
                                }}
                            >
                                <div className="flex items-center gap-2 min-w-0">
                                    <span className="font-mono font-semibold">{shortName}</span>
                                    <span className="font-mono text-[11px]" style={{ color: 'var(--text-muted)' }}>
                                        {formatPrice(data?.price)}
                                    </span>
                                </div>
                                <div className="flex items-center gap-1.5 shrink-0">
                                    <span className={`pill ${pillClass}`}>{direction}</span>
                                    <span className="font-mono text-[10px] w-7 text-right" style={{ color: 'var(--text-muted)' }}>
                                        {(confidence * 100).toFixed(0)}%
                                    </span>
                                </div>
                            </button>
                        );
                    })
                ) : (
                    <div className="py-4 text-center text-xs" style={{ color: 'var(--text-muted)' }}>
                        Warming up signal engine...
                    </div>
                )}
            </div>
        </div>
    );
};

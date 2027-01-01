/**
 * PositionsPanel — Active Positions across the current market with 1-Click Close
 */

import { useState } from 'react';
import { useSelector, useDispatch } from 'react-redux';
import { Layers, X } from 'lucide-react';
import { closePosition } from '../api/client';
import {
    selectAllPositions,
    selectActiveSymbol,
    selectGlobalStats,
    selectMarketType,
    setActiveSymbol,
} from '../store/tradingSlice';
import { formatPrice, formatSignedCurrency } from './ui';

export const PositionsPanel = ({ sendMessage, compact = true }) => {
    const dispatch = useDispatch();
    const positions = useSelector(selectAllPositions);
    const activeSymbol = useSelector(selectActiveSymbol);
    const marketType = useSelector(selectMarketType);
    const maxHoldingBars = useSelector(selectGlobalStats).automation?.max_holding_bars;
    const [closingSym, setClosingSym] = useState(null);
    const [closeError, setCloseError] = useState(null);

    const handleClose = async (e, symbol) => {
        e.stopPropagation();
        setClosingSym(symbol);
        setCloseError(null);
        try {
            await closePosition(marketType, symbol);
        } catch (err) {
            setCloseError(`${symbol} was not closed: ${err.message}`);
        } finally {
            setClosingSym(null);
        }
    };

    const handleJump = (symbol) => {
        dispatch(setActiveSymbol(symbol));
        sendMessage?.({ action: 'switch_symbol', symbol });
    };

    return (
        <div className="surface-panel h-full flex flex-col overflow-hidden">
            {!compact && (
                <div className="panel-header">
                    <div className="flex items-center gap-2">
                        <Layers className="w-3.5 h-3.5" style={{ color: 'var(--accent-primary)' }} />
                        <span className="panel-title">Open Positions</span>
                    </div>
                    <span className="pill pill-primary font-mono">{positions.length}</span>
                </div>
            )}

            {closeError && (
                <div
                    role="alert"
                    className="px-3 py-1.5 text-[11px] shrink-0"
                    style={{ background: 'var(--accent-danger-soft)', color: 'var(--accent-danger)' }}
                >
                    {closeError}
                </div>
            )}

            <div className="flex-1 overflow-auto">
                {positions.length > 0 ? (
                    <table className="data-table">
                        <thead>
                            <tr>
                                <th>Symbol</th>
                                <th>Side</th>
                                <th className="text-right">Qty</th>
                                <th className="text-right">Entry</th>
                                <th className="text-right">SL / TP</th>
                                <th className="text-right">uPnL</th>
                                <th className="text-right">Action</th>
                            </tr>
                        </thead>
                        <tbody>
                            {positions.map((pos) => {
                                const isLong = pos.side === 'LONG';
                                const isProfit = (pos.unrealized_pnl || 0) >= 0;
                                const isActive = pos.symbol === activeSymbol;
                                return (
                                    <tr
                                        key={`${pos.symbol}-${pos.id}`}
                                        onClick={() => handleJump(pos.symbol)}
                                        className="cursor-pointer"
                                        style={isActive ? { background: 'var(--bg-active)' } : undefined}
                                    >
                                        <td className="font-mono font-semibold">
                                            <div>{pos.symbol}</div>
                                            <div className="text-[10px] font-normal" style={{ color: 'var(--text-muted)' }}>
                                                {String(pos.source || 'unknown').toUpperCase()}
                                                {pos.source && pos.source !== 'unknown' ? ` · ${pos.bars_held ?? 0}/${maxHoldingBars ?? '--'}b` : ''}
                                            </div>
                                        </td>
                                        <td>
                                            <span className={`pill ${isLong ? 'pill-success' : 'pill-danger'}`}>
                                                {pos.side}
                                            </span>
                                        </td>
                                        <td className="text-right font-mono">{Number(pos.size || 0).toFixed(4)}</td>
                                        <td className="text-right font-mono">{formatPrice(pos.entry_price)}</td>
                                        <td className="text-right font-mono text-[11px]">
                                            <span className="price-down">{Number(pos.stop_loss || 0).toFixed(1)}</span>
                                            <span className="mx-1" style={{ color: 'var(--text-muted)' }}>/</span>
                                            <span className="price-up">{Number(pos.take_profit || 0).toFixed(1)}</span>
                                        </td>
                                        <td className={`text-right font-mono font-semibold ${isProfit ? 'price-up' : 'price-down'}`}>
                                            {formatSignedCurrency(pos.unrealized_pnl)}
                                        </td>
                                        <td className="text-right">
                                            <button
                                                onClick={(e) => handleClose(e, pos.symbol)}
                                                disabled={closingSym === pos.symbol}
                                                className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-medium transition-colors"
                                                style={{
                                                    background: 'var(--accent-danger-soft)',
                                                    color: 'var(--accent-danger)',
                                                }}
                                                title="Close position at market"
                                            >
                                                <X className="w-3 h-3" />
                                                Close
                                            </button>
                                        </td>
                                    </tr>
                                );
                            })}
                        </tbody>
                    </table>
                ) : (
                    <div className="h-full flex flex-col items-center justify-center py-6 text-xs gap-1" style={{ color: 'var(--text-muted)' }}>
                        <span>No open positions</span>
                        <span className="text-[11px]">Use the Order Ticket or Auto-Trade to open a position</span>
                    </div>
                )}
            </div>
        </div>
    );
};

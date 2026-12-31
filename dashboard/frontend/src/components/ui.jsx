/**
 * Shared UI Primitives & Formatting Helpers
 */

export const Card = ({ children, className = '', style }) => (
    <div className={`surface-panel ${className}`} style={style}>
        {children}
    </div>
);

export const Badge = ({ children, type = 'neutral', className = '' }) => {
    const map = {
        neutral: 'pill-neutral',
        success: 'pill-success',
        danger: 'pill-danger',
        warning: 'pill-warning',
        active: 'pill-primary',
        primary: 'pill-primary',
    };
    return (
        <span className={`pill ${map[type] || 'pill-neutral'} ${className}`}>
            {children}
        </span>
    );
};

export const formatPrice = (price) => {
    const n = Number(price || 0);
    if (!Number.isFinite(n) || n === 0) return '$0.00';
    if (Math.abs(n) >= 1000) {
        return `$${n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
    }
    if (Math.abs(n) >= 1) {
        return `$${n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 4 })}`;
    }
    return `$${n.toFixed(5)}`;
};

export const formatSignedCurrency = (val) => {
    const n = Number(val || 0);
    const sign = n > 0 ? '+' : n < 0 ? '-' : '';
    return `${sign}$${Math.abs(n).toLocaleString('en-US', {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
    })}`;
};

export const formatCurrency = (val) => {
    const n = Number(val || 0);
    return `$${n.toLocaleString('en-US', {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
    })}`;
};

export const formatPct = (val) => {
    const n = Number(val || 0);
    return `${n >= 0 ? '+' : ''}${n.toFixed(2)}%`;
};

export const normalizeSignal = (coinData) => {
    const sig = coinData?.signal || {};
    let direction = coinData?.signal_direction;
    if (!direction) {
        const num = sig.direction ?? 0;
        direction = num > 0 ? 'BUY' : num < 0 ? 'SELL' : 'HOLD';
    }
    const confidence = coinData?.signal_confidence ?? sig.confidence ?? 0;
    const regime = sig.regime || 'neutral';
    const reason = sig.reason || '';
    const changePct = coinData?.change_pct ?? coinData?.price_change_pct ?? 0;
    return { direction, confidence, regime, reason, changePct };
};

export const normalizeTrade = (t) => ({
    id: t.id,
    symbol: t.symbol,
    side: t.side,
    entryPrice: Number(t.entry_price ?? 0),
    exitPrice: Number(t.exit_price ?? 0),
    size: Number(t.size ?? t.qty ?? 0),
    grossPnl: Number(t.gross_pnl ?? 0),
    fee: Number(t.fees ?? t.fee ?? 0),
    netPnl: Number(t.pnl ?? t.net_pnl ?? 0),
    reason: t.reason || 'SIGNAL',
    time: t.time || t.exit_time || t.timestamp || '',
    entryTime: t.entry_time || '',
    entryReason: t.entry_reason || '',
    source: t.source || 'unknown',
    barsHeld: Number(t.bars_held ?? 0),
});

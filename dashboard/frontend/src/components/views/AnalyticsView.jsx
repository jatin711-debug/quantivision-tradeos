/**
 * AnalyticsView — Live Equity Curve, Performance Telemetry & 30+ O(1) Indicator Matrix
 */

import { useSelector } from 'react-redux';
import {
    ResponsiveContainer,
    AreaChart,
    Area,
    XAxis,
    YAxis,
    Tooltip,
    CartesianGrid,
} from 'recharts';
import { BarChart3 } from 'lucide-react';
import {
    selectGlobalStats,
    selectActiveSymbol,
    selectActiveCoinData,
    selectTrades,
} from '../../store/tradingSlice';
import { formatCurrency, formatSignedCurrency, normalizeTrade } from '../ui';

const INDICATOR_GROUPS = [
    {
        title: 'Trend & Moving Averages',
        items: [
            ['ema_9', 'EMA 9'], ['ema_21', 'EMA 21'], ['ema_50', 'EMA 50'],
            ['ema_200', 'EMA 200'], ['hma_20', 'HMA 20'], ['vwap', 'VWAP'],
        ],
    },
    {
        title: 'Momentum & Oscillators',
        items: [
            ['rsi_14', 'RSI (14)'], ['macd', 'MACD'], ['macd_signal', 'MACD Signal'],
            ['macd_hist', 'MACD Hist'], ['stoch_k', 'Stoch %K'], ['cci_20', 'CCI (20)'],
        ],
    },
    {
        title: 'Volatility & Channels',
        items: [
            ['atr_14', 'ATR (14)'], ['bb_upper', 'BB Upper'], ['bb_lower', 'BB Lower'],
            ['kc_upper', 'KC Upper'], ['dc_upper', 'DC Upper'], ['vol_ratio', 'Vol Ratio'],
        ],
    },
    {
        title: 'Microstructure & Z-Scores',
        items: [
            ['efficiency_ratio', 'Efficiency Ratio'], ['return_zscore_20', 'Return Z (20)'],
            ['volume_zscore_20', 'Volume Z (20)'], ['bar_imbalance', 'Bar Imbalance'],
            ['roc_10', 'ROC (10)'], ['adx_14', 'ADX (14)'],
        ],
    },
];

export const AnalyticsView = () => {
    const stats = useSelector(selectGlobalStats);
    const activeSymbol = useSelector(selectActiveSymbol);
    const activeCoin = useSelector(selectActiveCoinData);
    const rawTrades = useSelector(selectTrades);

    const trades = (rawTrades || []).map(normalizeTrade);
    const indicators = activeCoin?.indicators || {};

    const equityData =
        stats.equityCurve && stats.equityCurve.length > 1
            ? stats.equityCurve.map((pt, i) => ({
                  idx: i + 1,
                  time: pt.time || pt.timestamp || `#${i + 1}`,
                  equity: Number(pt.equity ?? pt.value ?? stats.capital),
              }))
            : [
                  { idx: 1, time: 'Start', equity: stats.initialCapital || stats.capital || 10000 },
                  { idx: 2, time: 'Now', equity: stats.capital || stats.initialCapital || 10000 },
              ];

    const wins = trades.filter((t) => t.netPnl > 0).length;
    const losses = trades.filter((t) => t.netPnl <= 0).length;

    return (
        <div className="h-full flex flex-col gap-3 overflow-y-auto pr-0.5">
            <div className="surface-panel p-3 flex items-center justify-between">
                <div className="flex items-center gap-2.5">
                    <BarChart3 className="w-4 h-4" style={{ color: 'var(--accent-cyan)' }} />
                    <div>
                        <h1 className="text-sm font-semibold">Performance Analytics &amp; Streaming Telemetry</h1>
                        <p className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                            Live equity curve &amp; compiled Nautilus O(1) feature snapshot for {activeSymbol}
                        </p>
                    </div>
                </div>
            </div>

            {/* Equity Curve + Session Metrics */}
            <div className="grid grid-cols-1 lg:grid-cols-3 gap-3">
                <div className="surface-panel p-3 lg:col-span-2">
                    <div className="flex items-center justify-between mb-2">
                        <span className="panel-title">Session Equity Curve</span>
                        <span className="font-mono text-xs font-semibold">{formatCurrency(stats.capital)}</span>
                    </div>
                    <div style={{ width: '100%', height: 220 }}>
                        <ResponsiveContainer>
                            <AreaChart data={equityData}>
                                <defs>
                                    <linearGradient id="liveEqGrad" x1="0" y1="0" x2="0" y2="1">
                                        <stop offset="5%" stopColor="#3b82f6" stopOpacity={0.3} />
                                        <stop offset="95%" stopColor="#3b82f6" stopOpacity={0} />
                                    </linearGradient>
                                </defs>
                                <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.12)" />
                                <XAxis dataKey="time" hide />
                                <YAxis
                                    domain={['auto', 'auto']}
                                    tick={{ fontSize: 11, fill: '#7b879e' }}
                                    width={68}
                                />
                                <Tooltip
                                    contentStyle={{
                                        background: 'var(--bg-elevated)',
                                        border: '1px solid var(--border-strong)',
                                        borderRadius: 6,
                                        fontSize: 12,
                                    }}
                                    formatter={(v) => [formatCurrency(v), 'Equity']}
                                />
                                <Area
                                    type="monotone"
                                    dataKey="equity"
                                    stroke="#3b82f6"
                                    fill="url(#liveEqGrad)"
                                    strokeWidth={2}
                                />
                            </AreaChart>
                        </ResponsiveContainer>
                    </div>
                </div>

                <div className="surface-panel p-3 flex flex-col justify-between gap-2">
                    <span className="panel-title">Risk &amp; Expectancy</span>
                    <div className="grid grid-cols-2 gap-2 text-xs">
                        <div className="surface-subtle p-2.5">
                            <div className="text-[10px] uppercase" style={{ color: 'var(--text-muted)' }}>Net P&amp;L</div>
                            <div className={`font-mono font-bold mt-0.5 ${stats.netPnl >= 0 ? 'price-up' : 'price-down'}`}>
                                {formatSignedCurrency(stats.netPnl)}
                            </div>
                        </div>
                        <div className="surface-subtle p-2.5">
                            <div className="text-[10px] uppercase" style={{ color: 'var(--text-muted)' }}>Win / Loss</div>
                            <div className="font-mono font-bold mt-0.5">{wins}W / {losses}L</div>
                        </div>
                        <div className="surface-subtle p-2.5">
                            <div className="text-[10px] uppercase" style={{ color: 'var(--text-muted)' }}>Profit Factor</div>
                            <div className="font-mono font-bold mt-0.5">{(stats.profitFactor || 0).toFixed(2)}</div>
                        </div>
                        <div className="surface-subtle p-2.5">
                            <div className="text-[10px] uppercase" style={{ color: 'var(--text-muted)' }}>Drawdown</div>
                            <div className="font-mono font-bold mt-0.5">{(stats.drawdownPct || 0).toFixed(2)}%</div>
                        </div>
                        <div className="surface-subtle p-2.5">
                            <div className="text-[10px] uppercase" style={{ color: 'var(--text-muted)' }}>Total Fees</div>
                            <div className="font-mono font-bold mt-0.5">{formatCurrency(stats.totalFees)}</div>
                        </div>
                        <div className="surface-subtle p-2.5">
                            <div className="text-[10px] uppercase" style={{ color: 'var(--text-muted)' }}>Daily Return</div>
                            <div className={`font-mono font-bold mt-0.5 ${(stats.dailyPnlPct || 0) >= 0 ? 'price-up' : 'price-down'}`}>
                                {(stats.dailyPnlPct || 0) >= 0 ? '+' : ''}{(stats.dailyPnlPct || 0).toFixed(2)}%
                            </div>
                        </div>
                    </div>
                </div>
            </div>

            {/* Live Compiled O(1) Feature Matrix */}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {INDICATOR_GROUPS.map((group) => (
                    <div key={group.title} className="surface-panel p-3">
                        <div className="panel-title mb-2.5">{group.title} — {activeSymbol}</div>
                        <div className="grid grid-cols-3 gap-2">
                            {group.items.map(([key, label]) => {
                                const raw = indicators[key];
                                const val = Number.isFinite(Number(raw)) ? Number(raw) : null;
                                return (
                                    <div key={key} className="surface-subtle px-2.5 py-2">
                                        <div className="text-[10px]" style={{ color: 'var(--text-muted)' }}>{label}</div>
                                        <div className="font-mono text-xs font-semibold mt-0.5">
                                            {val === null ? '--' : Math.abs(val) >= 100 ? val.toFixed(2) : val.toFixed(4)}
                                        </div>
                                    </div>
                                );
                            })}
                        </div>
                    </div>
                ))}
            </div>
        </div>
    );
};

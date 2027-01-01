/**
 * BacktestLabView — NautilusTrader Rust Backtest, Cross-Sectional Portfolio & Purged ML Lab
 */

import { useState } from 'react';
import {
    ResponsiveContainer,
    AreaChart,
    Area,
    XAxis,
    YAxis,
    Tooltip,
    CartesianGrid,
} from 'recharts';
import { Play, Loader2, FlaskConical, AlertTriangle } from 'lucide-react';
import { apiPost } from '../api/client';
import { formatCurrency } from './ui';

const DEFAULT_PORTFOLIOS = {
    equities: 'AAPL,MSFT,NVDA,AMZN,GOOGL,META,AMD,JPM,V,SPY,QQQ',
    crypto: 'BTCUSDT,ETHUSDT,SOLUSDT,BNBUSDT,XRPUSDT,AVAXUSDT,LINKUSDT,ADAUSDT',
};

// How sure a Sharpe ratio is. Short or uneven records score low even when the ratio looks high.
const SHARPE_PASS_PCT = 95;
const SHARPE_HINT = `Chance that the true Sharpe ratio is above zero. ${SHARPE_PASS_PCT}% is the usual pass mark. Interest that idle cash would have earned is not deducted.`;

const formatSigned = (amount) => `${amount < 0 ? '-' : '+'}${formatCurrency(Math.abs(amount))}`;

const fundingHint = (coverage) => {
    if (coverage == null) return 'Only perpetual futures pay or receive funding';
    return `Paid (-) or received (+) on open positions. Rates known for ${coverage}% of the period.`;
};

/** Where the candles came from, so a simulated result is never mistaken for a real one. */
const DataProvenance = ({ result }) => {
    const skipped = Object.entries(result.skipped_symbols || {});
    return (
        <div className="flex items-center flex-wrap gap-2 text-[11px]" style={{ color: 'var(--text-muted)' }}>
            {result.synthetic ? (
                <span className="pill pill-warning">Simulated data, not market prices</span>
            ) : (
                <span className="pill pill-neutral">Data: {result.data_source}</span>
            )}
            {skipped.length > 0 && (
                <span title={skipped.map(([sym, why]) => `${sym}: ${why}`).join('\n')}>
                    Left out: {skipped.map(([sym]) => sym).join(', ')}
                </span>
            )}
        </div>
    );
};

export const BacktestLabView = () => {
    const [assetClass, setAssetClass] = useState('equities');
    const [symbol, setSymbol] = useState('NVDA');
    const [portfolioSymbols, setPortfolioSymbols] = useState(DEFAULT_PORTFOLIOS.equities);
    const [timeframe, setTimeframe] = useState('1d');
    const [strategy, setStrategy] = useState('portfolio');
    const [capital, setCapital] = useState(100000);
    const [useMaker, setUseMaker] = useState(true);
    const [allowSynthetic, setAllowSynthetic] = useState(false);
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState(null);
    const [result, setResult] = useState(null);

    const handleAssetSwitch = (nextAsset) => {
        setAssetClass(nextAsset);
        setPortfolioSymbols(DEFAULT_PORTFOLIOS[nextAsset]);
        if (nextAsset === 'equities') {
            setSymbol('NVDA');
            setTimeframe('1d');
            if (strategy === 'carry_trend') setStrategy('portfolio');
        } else {
            setSymbol('BTCUSDT');
            setTimeframe('4h');
        }
    };

    const runBacktest = async () => {
        setLoading(true);
        setError(null);
        setResult(null);
        try {
            let data;
            if (strategy === 'portfolio' || strategy === 'portfolio_ml') {
                const syms = portfolioSymbols
                    .split(',')
                    .map((s) => s.trim().toUpperCase())
                    .filter(Boolean);
                data = await apiPost('/api/backtest/portfolio', {
                    asset_class: assetClass,
                    symbols: syms,
                    timeframe,
                    capital: Number(capital),
                    bars: 1200,
                    days: 730,
                    top_k_long: 3,
                    bottom_k_short: assetClass === 'crypto' ? 2 : 0,
                    rebalance_every_bars: timeframe === '1d' ? (assetClass === 'crypto' ? 7 : 21) : 12,
                    use_maker_rebalance: useMaker,
                    use_ml: strategy === 'portfolio_ml',
                    walk_forward: strategy === 'portfolio_ml',
                    allow_shorting: assetClass === 'crypto',
                    allow_synthetic: allowSynthetic,
                });
            } else {
                data = await apiPost('/api/backtest', {
                    asset_class: assetClass,
                    symbol: symbol.trim().toUpperCase(),
                    timeframe,
                    strategy,
                    capital: Number(capital),
                    bars: 1500,
                    days: 730,
                    folds: 3,
                    use_maker_entries: useMaker,
                    allow_shorting: true,
                    allow_synthetic: allowSynthetic,
                });
            }
            setResult(data);
        } catch (err) {
            setError(err.message);
        } finally {
            setLoading(false);
        }
    };

    const rep = result?.report;
    const isWF = result?.mode === 'ml_walkforward' || result?.mode === 'portfolio_ml_wf';
    const isPortfolio = result?.mode === 'portfolio';

    return (
        <div className="h-full overflow-y-auto space-y-3 pr-0.5">
            {/* Control Header */}
            <div className="surface-panel p-3.5 space-y-3">
                <div className="flex items-center justify-between flex-wrap gap-2">
                    <div className="flex items-center gap-2.5">
                        <FlaskConical className="w-4 h-4" style={{ color: 'var(--accent-cyan)' }} />
                        <div>
                            <h1 className="text-sm font-semibold">NautilusTrader Backtest &amp; Portfolio Lab</h1>
                            <p className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                                Deterministic Rust core · Maker-first post-only execution · Purged walk-forward cross-sectional ML
                            </p>
                        </div>
                    </div>

                    <button
                        onClick={runBacktest}
                        disabled={loading}
                        className="btn btn-primary py-1.5 px-4"
                    >
                        {loading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Play className="w-3.5 h-3.5" />}
                        {loading ? 'Running Engine...' : 'Run Backtest'}
                    </button>
                </div>

                {/* Parameter Toolbar */}
                <div className="flex items-center flex-wrap gap-2 pt-2" style={{ borderTop: '1px solid var(--border-subtle)' }}>
                    <select
                        value={assetClass}
                        onChange={(e) => handleAssetSwitch(e.target.value)}
                        className="terminal-select"
                    >
                        <option value="equities">US Equities (Alpaca / YF)</option>
                        <option value="crypto">Crypto (Binance + Funding)</option>
                    </select>

                    <select
                        value={strategy}
                        onChange={(e) => setStrategy(e.target.value)}
                        className="terminal-select"
                    >
                        <option value="portfolio">Cross-Sectional Portfolio (Factor)</option>
                        <option value="portfolio_ml">Cross-Sectional Portfolio + Purged ML (OOS WF)</option>
                        {assetClass === 'crypto' && (
                            <option value="carry_trend">Crypto Carry + Trend (Maker-First)</option>
                        )}
                        <option value="adaptive">Adaptive Regime Strategy</option>
                        <option value="ml_walkforward">Single-Asset Walk-Forward ML</option>
                    </select>

                    {strategy === 'portfolio' || strategy === 'portfolio_ml' ? (
                        <input
                            value={portfolioSymbols}
                            onChange={(e) => setPortfolioSymbols(e.target.value)}
                            placeholder="AAPL,MSFT,NVDA..."
                            className="terminal-input w-64 font-mono uppercase"
                        />
                    ) : (
                        <input
                            value={symbol}
                            onChange={(e) => setSymbol(e.target.value)}
                            placeholder="Symbol"
                            className="terminal-input w-28 font-mono uppercase"
                        />
                    )}

                    <select
                        value={timeframe}
                        onChange={(e) => setTimeframe(e.target.value)}
                        className="terminal-select font-mono"
                    >
                        <option value="15m">15m</option>
                        <option value="1h">1h</option>
                        <option value="4h">4h</option>
                        <option value="1d">1d</option>
                    </select>

                    <input
                        type="number"
                        value={capital}
                        onChange={(e) => setCapital(e.target.value)}
                        className="terminal-input w-28 font-mono"
                        title="Initial Capital (USD)"
                    />

                    <label className="flex items-center gap-1.5 text-xs px-2 cursor-pointer" style={{ color: 'var(--text-secondary)' }}>
                        <input
                            type="checkbox"
                            checked={useMaker}
                            onChange={(e) => setUseMaker(e.target.checked)}
                        />
                        Maker-First
                    </label>

                    <label
                        className="flex items-center gap-1.5 text-xs px-2 cursor-pointer"
                        style={{ color: 'var(--text-secondary)' }}
                        title="Use generated candles when a data provider is unavailable"
                    >
                        <input
                            type="checkbox"
                            checked={allowSynthetic}
                            onChange={(e) => setAllowSynthetic(e.target.checked)}
                        />
                        Allow simulated data
                    </label>
                </div>
            </div>

            {error && (
                <div
                    className="p-3 rounded-lg text-xs flex items-center gap-2"
                    style={{
                        background: 'var(--accent-danger-soft)',
                        color: 'var(--accent-danger)',
                        border: '1px solid rgba(244,63,94,0.3)',
                    }}
                >
                    <AlertTriangle className="w-4 h-4 shrink-0" />
                    <span>{error}</span>
                </div>
            )}

            {!rep && !loading && !error && (
                <div className="surface-panel p-10 text-center space-y-2">
                    <FlaskConical className="w-8 h-8 mx-auto" style={{ color: 'var(--text-muted)' }} />
                    <div className="text-sm font-medium">Ready to Simulate</div>
                    <p className="text-xs max-w-md mx-auto" style={{ color: 'var(--text-muted)' }}>
                        Configure your asset universe, strategy model, and timeframe above, then click{' '}
                        <strong style={{ color: 'var(--text-primary)' }}>Run Backtest</strong> to execute inside the NautilusTrader Rust engine.
                    </p>
                </div>
            )}

            {rep && <DataProvenance result={result} />}

            {rep && !isWF && (
                <>
                    <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-9 gap-2.5">
                        {[
                            {
                                label: 'Total Return',
                                value: `${rep.total_return_pct >= 0 ? '+' : ''}${rep.total_return_pct}%`,
                                cls: rep.total_return_pct >= 0 ? 'price-up' : 'price-down',
                            },
                            {
                                label: 'Sharpe Ratio',
                                value: Number(rep.sharpe_ratio).toFixed(2),
                                cls: '',
                            },
                            {
                                label: 'Chance Sharpe > 0',
                                value: `${Number(rep.sharpe_confidence_pct).toFixed(0)}%`,
                                cls: rep.sharpe_confidence_pct >= SHARPE_PASS_PCT ? 'price-up' : '',
                                hint: SHARPE_HINT,
                            },
                            { label: 'Max Drawdown', value: `${Number(rep.max_drawdown_pct).toFixed(2)}%`, cls: 'price-down' },
                            { label: 'Win Rate', value: `${Number(rep.win_rate_pct).toFixed(1)}%`, cls: '' },
                            { label: 'Profit Factor', value: Number(rep.profit_factor).toFixed(2), cls: '' },
                            { label: 'Maker / Taker', value: `${rep.maker_fills || 0} / ${rep.taker_fills || 0}`, cls: '' },
                            { label: 'Commissions', value: formatCurrency(rep.total_commissions), cls: '' },
                            {
                                label: 'Net Funding',
                                value: rep.funding_coverage_pct == null ? 'None' : formatSigned(rep.net_funding),
                                cls: '',
                                hint: fundingHint(rep.funding_coverage_pct),
                            },
                        ].map((kpi) => (
                            <div key={kpi.label} className="surface-panel p-3" title={kpi.hint}>
                                <div className="text-[10px] uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
                                    {kpi.label}
                                </div>
                                <div className={`text-sm font-mono font-bold mt-1 ${kpi.cls}`}>{kpi.value}</div>
                            </div>
                        ))}
                    </div>

                    <div className="surface-panel p-3.5">
                        <div className="panel-title mb-3">
                            Equity Curve — {isPortfolio ? `${rep.symbols?.length} Symbols Portfolio` : rep.symbol} ({rep.timeframe})
                        </div>
                        <div style={{ width: '100%', height: 240 }}>
                            <ResponsiveContainer>
                                <AreaChart data={rep.equity_curve || []}>
                                    <defs>
                                        <linearGradient id="btEqGrad" x1="0" y1="0" x2="0" y2="1">
                                            <stop offset="5%" stopColor="#3b82f6" stopOpacity={0.32} />
                                            <stop offset="95%" stopColor="#3b82f6" stopOpacity={0} />
                                        </linearGradient>
                                    </defs>
                                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.12)" />
                                    <XAxis dataKey="time" hide />
                                    <YAxis domain={['auto', 'auto']} tick={{ fontSize: 11, fill: '#7b879e' }} width={72} />
                                    <Tooltip
                                        contentStyle={{
                                            background: 'var(--bg-elevated)',
                                            border: '1px solid var(--border-strong)',
                                            borderRadius: 6,
                                            fontSize: 12,
                                        }}
                                        formatter={(v) => [formatCurrency(v), 'Equity']}
                                    />
                                    <Area type="monotone" dataKey="equity" stroke="#3b82f6" fill="url(#btEqGrad)" strokeWidth={2} />
                                </AreaChart>
                            </ResponsiveContainer>
                        </div>
                    </div>

                    {isPortfolio && rep.pnl_by_symbol && (
                        <div className="surface-panel p-3.5">
                            <div className="panel-title mb-2.5">Realized P&amp;L Attribution by Symbol</div>
                            <div className="grid grid-cols-2 sm:grid-cols-4 md:grid-cols-6 gap-2 text-xs">
                                {Object.entries(rep.pnl_by_symbol)
                                    .sort((a, b) => b[1] - a[1])
                                    .map(([sym, pnl]) => (
                                        <div key={sym} className="surface-subtle p-2.5">
                                            <div className="font-mono font-semibold" style={{ color: 'var(--text-secondary)' }}>{sym}</div>
                                            <div className={`font-mono font-bold mt-0.5 ${pnl >= 0 ? 'price-up' : 'price-down'}`}>
                                                {pnl >= 0 ? '+' : ''}${Number(pnl).toLocaleString()}
                                            </div>
                                        </div>
                                    ))}
                            </div>
                        </div>
                    )}

                    <div className="surface-panel overflow-hidden">
                        <div className="panel-header">
                            <span className="panel-title">Executed Trades</span>
                            <span className="pill pill-neutral font-mono">{rep.trades?.length || 0}</span>
                        </div>
                        <div className="overflow-x-auto max-h-64">
                            <table className="data-table">
                                <thead>
                                    <tr>
                                        <th>Symbol</th>
                                        <th>Side</th>
                                        <th className="text-right">Entry</th>
                                        <th className="text-right">Exit</th>
                                        <th className="text-right">Realized P&amp;L</th>
                                    </tr>
                                </thead>
                                <tbody>
                                    {(rep.trades || []).slice(-30).reverse().map((t, i) => (
                                        <tr key={i}>
                                            <td className="font-mono font-semibold">{t.symbol}</td>
                                            <td className={String(t.side).includes('LONG') || String(t.side).includes('BUY') ? 'price-up font-semibold' : 'price-down font-semibold'}>
                                                {t.side}
                                            </td>
                                            <td className="text-right font-mono">${Number(t.entry_price).toFixed(2)}</td>
                                            <td className="text-right font-mono">${Number(t.exit_price).toFixed(2)}</td>
                                            <td className={`text-right font-mono font-semibold ${t.realized_pnl >= 0 ? 'price-up' : 'price-down'}`}>
                                                {t.realized_pnl >= 0 ? '+' : ''}${Number(t.realized_pnl).toFixed(2)}
                                            </td>
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        </div>
                    </div>
                </>
            )}

            {rep && isWF && (
                <div className="surface-panel p-3.5 space-y-3">
                    <div className="panel-title">
                        Purged Out-Of-Sample Walk-Forward ML Results ({rep.n_folds} Folds)
                    </div>
                    <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-2.5">
                        <div className="surface-subtle p-3">
                            <div className="text-[10px] uppercase" style={{ color: 'var(--text-muted)' }}>OOS Return</div>
                            <div className={`text-base font-mono font-bold mt-0.5 ${rep.oos_total_return_pct >= 0 ? 'price-up' : 'price-down'}`}>
                                {rep.oos_total_return_pct >= 0 ? '+' : ''}{rep.oos_total_return_pct}%
                            </div>
                        </div>
                        <div className="surface-subtle p-3">
                            <div className="text-[10px] uppercase" style={{ color: 'var(--text-muted)' }}>OOS Avg Sharpe</div>
                            <div className="text-base font-mono font-bold mt-0.5">{rep.oos_avg_sharpe}</div>
                        </div>
                        <div className="surface-subtle p-3" title={SHARPE_HINT}>
                            <div className="text-[10px] uppercase" style={{ color: 'var(--text-muted)' }}>Chance Sharpe &gt; 0</div>
                            <div className={`text-base font-mono font-bold mt-0.5 ${rep.oos_sharpe_confidence_pct >= SHARPE_PASS_PCT ? 'price-up' : ''}`}>
                                {Number(rep.oos_sharpe_confidence_pct).toFixed(0)}%
                            </div>
                        </div>
                        <div className="surface-subtle p-3">
                            <div className="text-[10px] uppercase" style={{ color: 'var(--text-muted)' }}>
                                {result?.mode === 'portfolio_ml_wf' ? 'OOS Avg Rank IC' : 'OOS Avg AUC'}
                            </div>
                            <div className="text-base font-mono font-bold mt-0.5">
                                {result?.mode === 'portfolio_ml_wf' ? rep.oos_avg_rank_ic : rep.oos_avg_auc}
                            </div>
                        </div>
                        <div className="surface-subtle p-3">
                            <div className="text-[10px] uppercase" style={{ color: 'var(--text-muted)' }}>OOS Max DD</div>
                            <div className="text-base font-mono font-bold price-down mt-0.5">{rep.oos_max_drawdown_pct}%</div>
                        </div>
                        <div className="surface-subtle p-3">
                            <div className="text-[10px] uppercase" style={{ color: 'var(--text-muted)' }}>Trades / Win%</div>
                            <div className="text-base font-mono font-bold mt-0.5">
                                {rep.oos_total_trades} / {rep.oos_win_rate_pct}%
                            </div>
                        </div>
                    </div>

                    {rep.equity_curve && rep.equity_curve.length > 0 && (
                        <div style={{ width: '100%', height: 220 }}>
                            <ResponsiveContainer>
                                <AreaChart data={rep.equity_curve}>
                                    <defs>
                                        <linearGradient id="wfEqGrad" x1="0" y1="0" x2="0" y2="1">
                                            <stop offset="5%" stopColor="#8b5cf6" stopOpacity={0.32} />
                                            <stop offset="95%" stopColor="#8b5cf6" stopOpacity={0} />
                                        </linearGradient>
                                    </defs>
                                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.12)" />
                                    <XAxis dataKey="time" hide />
                                    <YAxis domain={['auto', 'auto']} tick={{ fontSize: 11, fill: '#7b879e' }} width={72} />
                                    <Tooltip
                                        contentStyle={{
                                            background: 'var(--bg-elevated)',
                                            border: '1px solid var(--border-strong)',
                                            borderRadius: 6,
                                            fontSize: 12,
                                        }}
                                        formatter={(v) => [formatCurrency(v), 'OOS Equity']}
                                    />
                                    <Area type="monotone" dataKey="equity" stroke="#8b5cf6" fill="url(#wfEqGrad)" strokeWidth={2} />
                                </AreaChart>
                            </ResponsiveContainer>
                        </div>
                    )}

                    <div className="overflow-x-auto">
                        <table className="data-table">
                            <thead>
                                <tr>
                                    <th>Fold</th>
                                    <th>Window</th>
                                    <th className="text-right">{result?.mode === 'portfolio_ml_wf' ? 'OOS Rank IC' : 'OOS AUC'}</th>
                                    <th className="text-right">OOS Return</th>
                                    <th className="text-right">OOS Sharpe</th>
                                    <th className="text-right">Max DD</th>
                                    <th className="text-right">Trades</th>
                                </tr>
                            </thead>
                            <tbody>
                                {(rep.folds || []).map((f) => (
                                    <tr key={f.fold}>
                                        <td className="font-mono font-semibold">Fold {f.fold}</td>
                                        <td className="font-mono" style={{ color: 'var(--text-muted)' }}>
                                            {f.test_start.slice(0, 10)} → {f.test_end.slice(0, 10)}
                                        </td>
                                        <td className="text-right font-mono">
                                            {result?.mode === 'portfolio_ml_wf' ? f.oos_rank_ic : f.oos_auc}
                                        </td>
                                        <td className={`text-right font-mono font-semibold ${f.oos_return_pct >= 0 ? 'price-up' : 'price-down'}`}>
                                            {f.oos_return_pct >= 0 ? '+' : ''}{f.oos_return_pct}%
                                        </td>
                                        <td className="text-right font-mono">{f.oos_sharpe}</td>
                                        <td className="text-right font-mono price-down">{f.oos_max_dd_pct}%</td>
                                        <td className="text-right font-mono">{f.oos_trades}</td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                </div>
            )}
        </div>
    );
};

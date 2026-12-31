/**
 * NautilusTrader Deterministic Backtest, Carry+Trend, Walk-Forward ML &
 * Multi-Asset Cross-Sectional Portfolio Lab View.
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
import { Card } from './ui';

const API_BASE = 'http://localhost:8000';

const DEFAULT_PORTFOLIOS = {
    equities: 'AAPL,MSFT,NVDA,AMZN,GOOGL,META,AMD,JPM,V,SPY,QQQ',
    crypto: 'BTCUSDT,ETHUSDT,SOLUSDT,BNBUSDT,XRPUSDT,AVAXUSDT,LINKUSDT,ADAUSDT',
};

export const BacktestLabView = () => {
    const [assetClass, setAssetClass] = useState('equities');
    const [symbol, setSymbol] = useState('NVDA');
    const [portfolioSymbols, setPortfolioSymbols] = useState(DEFAULT_PORTFOLIOS.equities);
    const [timeframe, setTimeframe] = useState('1d');
    const [strategy, setStrategy] = useState('portfolio');
    const [capital, setCapital] = useState(100000);
    const [useMaker, setUseMaker] = useState(true);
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
        try {
            let resp;
            if (strategy === 'portfolio' || strategy === 'portfolio_ml') {
                const syms = portfolioSymbols
                    .split(',')
                    .map((s) => s.trim().toUpperCase())
                    .filter(Boolean);
                resp = await fetch(`${API_BASE}/api/backtest/portfolio`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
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
                        allow_synthetic: true,
                    }),
                });
            } else {
                resp = await fetch(`${API_BASE}/api/backtest`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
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
                        allow_synthetic: true,
                    }),
                });
            }
            const data = await resp.json();
            if (!resp.ok) {
                throw new Error(data.detail || 'Backtest failed');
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
        <div className="h-full overflow-y-auto space-y-4 pr-1">
            {/* Control Bar */}
            <Card className="p-4">
                <div className="flex items-center justify-between flex-wrap gap-3">
                    <div className="flex items-center gap-2">
                        <FlaskConical className="w-5 h-5 text-cyan-400" />
                        <div>
                            <h2 className="text-sm font-bold">NautilusTrader Backtest &amp; Portfolio Lab</h2>
                            <p className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                                Rust-native deterministic execution • Maker-First Post-Only Limits • Purged Cross-Sectional ML Ranker
                            </p>
                        </div>
                    </div>

                    <div className="flex items-center flex-wrap gap-2">
                        <select
                            value={assetClass}
                            onChange={(e) => handleAssetSwitch(e.target.value)}
                            className="px-2.5 py-1.5 rounded text-xs border border-slate-700 bg-slate-900 text-slate-100"
                        >
                            <option value="equities">US Equities (Alpaca/YF)</option>
                            <option value="crypto">Crypto (Binance + HL Funding)</option>
                        </select>

                        <select
                            value={strategy}
                            onChange={(e) => setStrategy(e.target.value)}
                            className="px-2.5 py-1.5 rounded text-xs border border-slate-700 bg-slate-900 text-slate-100"
                        >
                            <option value="portfolio">Cross-Sectional Portfolio (Factor)</option>
                            <option value="portfolio_ml">Cross-Sectional Portfolio + Purged ML Ranker (OOS WF)</option>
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
                                className="w-56 px-2.5 py-1.5 rounded text-xs border border-slate-700 bg-slate-900 text-slate-100 uppercase"
                            />
                        ) : (
                            <input
                                value={symbol}
                                onChange={(e) => setSymbol(e.target.value)}
                                placeholder="Symbol"
                                className="w-24 px-2.5 py-1.5 rounded text-xs border border-slate-700 bg-slate-900 text-slate-100 uppercase"
                            />
                        )}

                        <select
                            value={timeframe}
                            onChange={(e) => setTimeframe(e.target.value)}
                            className="px-2.5 py-1.5 rounded text-xs border border-slate-700 bg-slate-900 text-slate-100"
                        >
                            <option value="15m">15m</option>
                            <option value="1h">1h</option>
                            <option value="4h">4h</option>
                            <option value="1d">1d</option>
                        </select>

                        <label className="flex items-center gap-1.5 text-xs text-slate-300 px-2">
                            <input
                                type="checkbox"
                                checked={useMaker}
                                onChange={(e) => setUseMaker(e.target.checked)}
                            />
                            Maker-First
                        </label>

                        <input
                            type="number"
                            value={capital}
                            onChange={(e) => setCapital(e.target.value)}
                            className="w-24 px-2 py-1.5 rounded text-xs border border-slate-700 bg-slate-900 text-slate-100"
                        />

                        <button
                            onClick={runBacktest}
                            disabled={loading}
                            className="px-4 py-1.5 rounded text-xs font-semibold flex items-center gap-1.5 bg-cyan-500 hover:bg-cyan-400 text-slate-950 disabled:opacity-50"
                        >
                            {loading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Play className="w-3.5 h-3.5" />}
                            {loading ? 'Running Engine...' : 'Run Backtest'}
                        </button>
                    </div>
                </div>
            </Card>

            {error && (
                <Card className="p-3 border border-red-500/40 bg-red-500/10 text-red-300 text-xs flex items-center gap-2">
                    <AlertTriangle className="w-4 h-4 shrink-0" />
                    <span>{error}</span>
                </Card>
            )}

            {rep && !isWF && (
                <>
                    {/* KPI Grid */}
                    <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-7 gap-3">
                        {[
                            { label: 'Total Return', value: `${rep.total_return_pct >= 0 ? '+' : ''}${rep.total_return_pct}%`, color: rep.total_return_pct >= 0 ? 'text-emerald-400' : 'text-red-400' },
                            { label: 'Sharpe Ratio', value: rep.sharpe_ratio.toFixed(2), color: rep.sharpe_ratio >= 1 ? 'text-emerald-400' : 'text-amber-300' },
                            { label: 'Max Drawdown', value: `${rep.max_drawdown_pct.toFixed(2)}%`, color: 'text-red-400' },
                            { label: 'Win Rate', value: `${rep.win_rate_pct.toFixed(1)}%`, color: 'text-cyan-400' },
                            { label: 'Profit Factor', value: rep.profit_factor.toFixed(2), color: rep.profit_factor >= 1.2 ? 'text-emerald-400' : 'text-amber-300' },
                            { label: 'Maker / Taker', value: `${rep.maker_fills || 0} / ${rep.taker_fills || 0}`, color: 'text-purple-400' },
                            { label: 'Commissions', value: `$${rep.total_commissions.toFixed(0)}`, color: 'text-slate-200' },
                        ].map((kpi) => (
                            <Card key={kpi.label} className="p-3">
                                <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>{kpi.label}</div>
                                <div className={`text-base font-bold mt-0.5 ${kpi.color}`}>{kpi.value}</div>
                            </Card>
                        ))}
                    </div>

                    {/* Equity Curve */}
                    <Card className="p-4">
                        <h3 className="text-xs font-semibold uppercase tracking-wider mb-3">
                            Equity Curve — {isPortfolio ? `${rep.symbols?.length} Symbols Portfolio` : rep.symbol} ({rep.timeframe})
                        </h3>
                        <div style={{ width: '100%', height: 240 }}>
                            <ResponsiveContainer>
                                <AreaChart data={rep.equity_curve || []}>
                                    <defs>
                                        <linearGradient id="eqGrad" x1="0" y1="0" x2="0" y2="1">
                                            <stop offset="5%" stopColor="#22d3ee" stopOpacity={0.35} />
                                            <stop offset="95%" stopColor="#22d3ee" stopOpacity={0} />
                                        </linearGradient>
                                    </defs>
                                    <CartesianGrid strokeDasharray="3 3" stroke="#1f2937" />
                                    <XAxis dataKey="time" hide />
                                    <YAxis domain={['auto', 'auto']} tick={{ fontSize: 11, fill: '#9ca3af' }} width={70} />
                                    <Tooltip
                                        contentStyle={{ background: '#0f172a', border: '1px solid #334155', fontSize: 12 }}
                                        formatter={(v) => [`$${Number(v).toLocaleString()}`, 'Equity']}
                                    />
                                    <Area type="monotone" dataKey="equity" stroke="#22d3ee" fill="url(#eqGrad)" strokeWidth={2} />
                                </AreaChart>
                            </ResponsiveContainer>
                        </div>
                    </Card>

                    {/* Per-Symbol Attribution for Portfolio Mode */}
                    {isPortfolio && rep.pnl_by_symbol && (
                        <Card className="p-4">
                            <h3 className="text-xs font-semibold uppercase tracking-wider mb-2">
                                Realized P&amp;L Attribution by Symbol
                            </h3>
                            <div className="grid grid-cols-2 sm:grid-cols-4 md:grid-cols-6 gap-2 text-xs">
                                {Object.entries(rep.pnl_by_symbol)
                                    .sort((a, b) => b[1] - a[1])
                                    .map(([sym, pnl]) => (
                                        <div key={sym} className="p-2 rounded bg-slate-900/90 border border-slate-800">
                                            <div className="text-slate-400 font-semibold">{sym}</div>
                                            <div className={`font-bold ${pnl >= 0 ? 'text-emerald-400' : 'text-red-400'}`}>
                                                {pnl >= 0 ? '+' : ''}${Number(pnl).toLocaleString()}
                                            </div>
                                        </div>
                                    ))}
                            </div>
                        </Card>
                    )}

                    {/* Trade Ledger */}
                    <Card className="p-4">
                        <h3 className="text-xs font-semibold uppercase tracking-wider mb-2">
                            Executed Trades ({rep.trades?.length || 0})
                        </h3>
                        <div className="overflow-x-auto max-h-60">
                            <table className="w-full text-xs text-left">
                                <thead>
                                    <tr className="border-b border-slate-800 text-slate-400">
                                        <th className="py-1.5">Symbol</th>
                                        <th className="py-1.5">Side</th>
                                        <th className="py-1.5">Entry</th>
                                        <th className="py-1.5">Exit</th>
                                        <th className="py-1.5 text-right">Realized P&amp;L</th>
                                    </tr>
                                </thead>
                                <tbody>
                                    {(rep.trades || []).slice(-30).reverse().map((t, i) => (
                                        <tr key={i} className="border-b border-slate-800/50">
                                            <td className="py-1.5 font-semibold">{t.symbol}</td>
                                            <td className={`py-1.5 font-semibold ${String(t.side).includes('LONG') || String(t.side).includes('BUY') ? 'text-emerald-400' : 'text-red-400'}`}>
                                                {t.side}
                                            </td>
                                            <td className="py-1.5">${Number(t.entry_price).toFixed(2)}</td>
                                            <td className="py-1.5">${Number(t.exit_price).toFixed(2)}</td>
                                            <td className={`py-1.5 text-right font-semibold ${t.realized_pnl >= 0 ? 'text-emerald-400' : 'text-red-400'}`}>
                                                {t.realized_pnl >= 0 ? '+' : ''}${Number(t.realized_pnl).toFixed(2)}
                                            </td>
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        </div>
                    </Card>
                </>
            )}

            {rep && isWF && (
                <Card className="p-4 space-y-3">
                    <h3 className="text-xs font-semibold uppercase tracking-wider">
                        Purged Out-Of-Sample Walk-Forward ML Results ({rep.n_folds} Folds)
                    </h3>
                    <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
                        <div className="p-3 rounded bg-slate-900">
                            <div className="text-[11px] text-slate-400">OOS Return</div>
                            <div className={`text-lg font-bold ${rep.oos_total_return_pct >= 0 ? 'text-emerald-400' : 'text-red-400'}`}>
                                {rep.oos_total_return_pct >= 0 ? '+' : ''}{rep.oos_total_return_pct}%
                            </div>
                        </div>
                        <div className="p-3 rounded bg-slate-900">
                            <div className="text-[11px] text-slate-400">OOS Avg Sharpe</div>
                            <div className="text-lg font-bold text-cyan-400">{rep.oos_avg_sharpe}</div>
                        </div>
                        <div className="p-3 rounded bg-slate-900">
                            <div className="text-[11px] text-slate-400">
                                {result?.mode === 'portfolio_ml_wf' ? 'OOS Avg Rank IC' : 'OOS Avg ML AUC'}
                            </div>
                            <div className="text-lg font-bold text-purple-400">
                                {result?.mode === 'portfolio_ml_wf' ? rep.oos_avg_rank_ic : rep.oos_avg_auc}
                            </div>
                        </div>
                        <div className="p-3 rounded bg-slate-900">
                            <div className="text-[11px] text-slate-400">OOS Max DD</div>
                            <div className="text-lg font-bold text-red-400">{rep.oos_max_drawdown_pct}%</div>
                        </div>
                        <div className="p-3 rounded bg-slate-900">
                            <div className="text-[11px] text-slate-400">OOS Trades / Win%</div>
                            <div className="text-lg font-bold">{rep.oos_total_trades} / {rep.oos_win_rate_pct}%</div>
                        </div>
                    </div>

                    {rep.equity_curve && rep.equity_curve.length > 0 && (
                        <div style={{ width: '100%', height: 220 }}>
                            <ResponsiveContainer>
                                <AreaChart data={rep.equity_curve}>
                                    <defs>
                                        <linearGradient id="wfEqGrad" x1="0" y1="0" x2="0" y2="1">
                                            <stop offset="5%" stopColor="#a855f7" stopOpacity={0.35} />
                                            <stop offset="95%" stopColor="#a855f7" stopOpacity={0} />
                                        </linearGradient>
                                    </defs>
                                    <CartesianGrid strokeDasharray="3 3" stroke="#1f2937" />
                                    <XAxis dataKey="time" hide />
                                    <YAxis domain={['auto', 'auto']} tick={{ fontSize: 11, fill: '#9ca3af' }} width={70} />
                                    <Tooltip
                                        contentStyle={{ background: '#0f172a', border: '1px solid #334155', fontSize: 12 }}
                                        formatter={(v) => [`$${Number(v).toLocaleString()}`, 'OOS Equity']}
                                    />
                                    <Area type="monotone" dataKey="equity" stroke="#a855f7" fill="url(#wfEqGrad)" strokeWidth={2} />
                                </AreaChart>
                            </ResponsiveContainer>
                        </div>
                    )}

                    <table className="w-full text-xs text-left">
                        <thead>
                            <tr className="border-b border-slate-800 text-slate-400">
                                <th className="py-1.5">Fold</th>
                                <th className="py-1.5">Window</th>
                                <th className="py-1.5">{result?.mode === 'portfolio_ml_wf' ? 'Val Rank IC' : 'Val AUC'}</th>
                                <th className="py-1.5">OOS Return</th>
                                <th className="py-1.5">OOS Sharpe</th>
                                <th className="py-1.5">Max DD</th>
                                <th className="py-1.5 text-right">Trades</th>
                            </tr>
                        </thead>
                        <tbody>
                            {(rep.folds || []).map((f) => (
                                <tr key={f.fold} className="border-b border-slate-800/50">
                                    <td className="py-1.5 font-semibold">Fold {f.fold}</td>
                                    <td className="py-1.5 text-slate-400">{f.test_start.slice(0, 10)} → {f.test_end.slice(0, 10)}</td>
                                    <td className="py-1.5">{result?.mode === 'portfolio_ml_wf' ? f.val_rank_ic : f.val_auc}</td>
                                    <td className={`py-1.5 font-semibold ${f.oos_return_pct >= 0 ? 'text-emerald-400' : 'text-red-400'}`}>
                                        {f.oos_return_pct >= 0 ? '+' : ''}{f.oos_return_pct}%
                                    </td>
                                    <td className="py-1.5">{f.oos_sharpe}</td>
                                    <td className="py-1.5 text-red-400">{f.oos_max_dd_pct}%</td>
                                    <td className="py-1.5 text-right">{f.oos_trades}</td>
                                </tr>
                            ))}
                        </tbody>
                    </table>
                </Card>
            )}
        </div>
    );
};

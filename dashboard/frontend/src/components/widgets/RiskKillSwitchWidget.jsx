/**
 * Institutional Risk Guardrails & Emergency Kill Switch Widget.
 */

import { useSelector } from 'react-redux';
import { ShieldAlert, ShieldCheck, OctagonAlert, RotateCcw } from 'lucide-react';
import { Card } from '../ui';
import { selectGlobalStats, selectMarketType } from '../../store/tradingSlice';

export const RiskKillSwitchWidget = ({ sendMessage }) => {
    const stats = useSelector(selectGlobalStats);
    const marketType = useSelector(selectMarketType);

    const ddPct = stats.drawdownPct ?? 0;
    const maxDd = stats.maxDrawdownLimitPct ?? 10;
    const ddRatio = Math.min(100, (ddPct / Math.max(maxDd, 0.1)) * 100);
    const dailyPct = stats.dailyPnlPct ?? 0;
    const killActive = Boolean(stats.killSwitchActive);

    const handleTriggerKill = () => {
        sendMessage?.({
            action: 'kill_switch',
            reason: `Manual Dashboard Kill Switch (${marketType})`,
        });
    };

    const handleResetKill = () => {
        sendMessage?.({ action: 'reset_kill_switch' });
    };

    return (
        <Card className="p-3">
            <div className="flex items-center justify-between mb-2">
                <div className="flex items-center gap-2">
                    {killActive ? (
                        <ShieldAlert className="w-4 h-4 text-red-400" />
                    ) : (
                        <ShieldCheck className="w-4 h-4 text-emerald-400" />
                    )}
                    <span className="text-xs font-semibold uppercase tracking-wider">
                        Risk Guardrails
                    </span>
                </div>
                <span
                    className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${
                        killActive
                            ? 'bg-red-500/20 text-red-400'
                            : 'bg-emerald-500/20 text-emerald-400'
                    }`}
                >
                    {killActive ? 'HALTED' : 'ARMED'}
                </span>
            </div>

            {killActive && stats.killSwitchReason && (
                <div className="mb-2 p-2 rounded text-[11px] bg-red-500/15 text-red-300 border border-red-500/30">
                    {stats.killSwitchReason}
                </div>
            )}

            {/* Drawdown bar */}
            <div className="mb-2">
                <div className="flex justify-between text-[11px] mb-1">
                    <span style={{ color: 'var(--text-muted)' }}>Drawdown</span>
                    <span className={ddPct >= maxDd * 0.7 ? 'text-red-400 font-semibold' : ''}>
                        {ddPct.toFixed(2)}% / {maxDd.toFixed(1)}%
                    </span>
                </div>
                <div className="w-full h-1.5 rounded-full overflow-hidden bg-slate-800">
                    <div
                        className={`h-full transition-all ${
                            ddRatio > 75 ? 'bg-red-500' : ddRatio > 40 ? 'bg-amber-400' : 'bg-emerald-400'
                        }`}
                        style={{ width: `${ddRatio}%` }}
                    />
                </div>
            </div>

            <div className="grid grid-cols-2 gap-2 text-[11px] mb-3">
                <div className="p-2 rounded" style={{ background: 'var(--bg-primary)' }}>
                    <div style={{ color: 'var(--text-muted)' }}>Daily P&L</div>
                    <div className={`font-semibold ${dailyPct >= 0 ? 'text-emerald-400' : 'text-red-400'}`}>
                        {dailyPct >= 0 ? '+' : ''}{dailyPct.toFixed(2)}%
                    </div>
                </div>
                <div className="p-2 rounded" style={{ background: 'var(--bg-primary)' }}>
                    <div style={{ color: 'var(--text-muted)' }}>Gross Exposure</div>
                    <div className="font-semibold">
                        ${(stats.grossExposure ?? 0).toLocaleString(undefined, { maximumFractionDigits: 0 })}
                    </div>
                </div>
            </div>

            {killActive ? (
                <button
                    onClick={handleResetKill}
                    className="w-full py-1.5 px-3 rounded text-xs font-semibold flex items-center justify-center gap-1.5 bg-emerald-600 hover:bg-emerald-500 text-white transition"
                >
                    <RotateCcw className="w-3.5 h-3.5" />
                    Reset Kill Switch &amp; Resume
                </button>
            ) : (
                <button
                    onClick={handleTriggerKill}
                    className="w-full py-1.5 px-3 rounded text-xs font-semibold flex items-center justify-center gap-1.5 bg-red-600/90 hover:bg-red-500 text-white transition"
                >
                    <OctagonAlert className="w-3.5 h-3.5" />
                    Emergency Kill Switch (Flatten)
                </button>
            )}
        </Card>
    );
};

/**
 * RiskKillSwitchWidget — Institutional Drawdown Guardrails & Emergency Flatten
 */

import { useSelector } from 'react-redux';
import { ShieldAlert, ShieldCheck, OctagonAlert, RotateCcw } from 'lucide-react';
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
            reason: `Manual Kill Switch (${marketType})`,
        });
    };

    const handleResetKill = () => {
        sendMessage?.({ action: 'reset_kill_switch' });
    };

    return (
        <div className="surface-panel">
            <div className="panel-header">
                <div className="flex items-center gap-1.5">
                    {killActive ? (
                        <ShieldAlert className="w-3.5 h-3.5" style={{ color: 'var(--accent-danger)' }} />
                    ) : (
                        <ShieldCheck className="w-3.5 h-3.5" style={{ color: 'var(--accent-success)' }} />
                    )}
                    <span className="panel-title">Risk Guardrails</span>
                </div>
                <span className={`pill ${killActive ? 'pill-danger' : 'pill-success'}`}>
                    {killActive ? 'HALTED' : 'ARMED'}
                </span>
            </div>

            <div className="p-3 space-y-2.5">
                {killActive && stats.killSwitchReason && (
                    <div
                        className="px-2.5 py-1.5 rounded text-[11px]"
                        style={{
                            background: 'var(--accent-danger-soft)',
                            color: 'var(--accent-danger)',
                        }}
                    >
                        {stats.killSwitchReason}
                    </div>
                )}

                {/* Drawdown Progress */}
                <div>
                    <div className="flex justify-between text-[11px] mb-1">
                        <span style={{ color: 'var(--text-muted)' }}>Max Drawdown</span>
                        <span className="font-mono font-semibold">
                            {ddPct.toFixed(2)}% / {maxDd.toFixed(1)}%
                        </span>
                    </div>
                    <div
                        className="w-full h-1.5 rounded-full overflow-hidden"
                        style={{ background: 'var(--bg-tertiary)' }}
                    >
                        <div
                            className="h-full transition-all"
                            style={{
                                width: `${Math.max(ddRatio, 1)}%`,
                                background:
                                    ddRatio > 75
                                        ? 'var(--accent-danger)'
                                        : ddRatio > 40
                                            ? 'var(--accent-warning)'
                                            : 'var(--accent-success)',
                            }}
                        />
                    </div>
                </div>

                {/* Daily P&L & Exposure */}
                <div className="grid grid-cols-2 gap-2 text-[11px]">
                    <div className="surface-subtle p-2">
                        <div style={{ color: 'var(--text-muted)' }}>Daily P&amp;L</div>
                        <div className={`font-mono font-semibold mt-0.5 ${dailyPct >= 0 ? 'price-up' : 'price-down'}`}>
                            {dailyPct >= 0 ? '+' : ''}{dailyPct.toFixed(2)}%
                        </div>
                    </div>
                    <div className="surface-subtle p-2">
                        <div style={{ color: 'var(--text-muted)' }}>Gross Exposure</div>
                        <div className="font-mono font-semibold mt-0.5">
                            ${(stats.grossExposure ?? 0).toLocaleString(undefined, { maximumFractionDigits: 0 })}
                        </div>
                    </div>
                </div>

                {killActive ? (
                    <button onClick={handleResetKill} className="btn btn-success w-full py-1.5 text-xs">
                        <RotateCcw className="w-3.5 h-3.5" />
                        Reset halt · keep entries paused
                    </button>
                ) : (
                    <button
                        onClick={handleTriggerKill}
                        className="btn w-full py-1.5 text-xs"
                        style={{
                            background: 'var(--accent-danger-soft)',
                            color: 'var(--accent-danger)',
                            border: '1px solid rgba(244, 63, 94, 0.28)',
                        }}
                    >
                        <OctagonAlert className="w-3.5 h-3.5" />
                        Emergency Kill Switch
                    </button>
                )}
            </div>
        </div>
    );
};

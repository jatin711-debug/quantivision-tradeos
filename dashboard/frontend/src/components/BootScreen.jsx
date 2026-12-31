/**
 * BootScreen — Institutional Terminal Initialization & GPU Model Pre-Warm Screen
 * Polls GET /api/boot/status while feeds & CUDA foundation models (Chronos-3 Base + TimesFM 3.0)
 * load into VRAM, with a non-blocking skip option to enter the terminal immediately.
 */

import { useEffect, useState } from 'react';
import { CheckCircle2, Loader2, Cpu, Radio, Sparkles, ArrowRight, AlertCircle } from 'lucide-react';

const API_BASE = 'http://localhost:8000';

const StepRow = ({ label, detail, status }) => {
    // status: 'done' | 'loading' | 'pending' | 'warn'
    return (
        <div
            className="flex items-center justify-between gap-3 px-3 py-2.5 rounded-md"
            style={{
                background: 'var(--bg-tertiary)',
                border: `1px solid ${
                    status === 'loading'
                        ? 'rgba(59, 130, 246, 0.45)'
                        : status === 'done'
                            ? 'rgba(16, 185, 129, 0.25)'
                            : 'var(--border-subtle)'
                }`,
            }}
        >
            <div className="flex items-center gap-2.5 min-w-0">
                {status === 'done' && (
                    <CheckCircle2 className="w-4 h-4 shrink-0" style={{ color: 'var(--accent-success)' }} />
                )}
                {status === 'loading' && (
                    <Loader2 className="w-4 h-4 shrink-0 animate-spin" style={{ color: 'var(--accent-primary)' }} />
                )}
                {status === 'pending' && (
                    <span
                        className="w-3.5 h-3.5 rounded-full shrink-0 border"
                        style={{ borderColor: 'var(--border-strong)' }}
                    />
                )}
                {status === 'warn' && (
                    <AlertCircle className="w-4 h-4 shrink-0" style={{ color: 'var(--accent-warning)' }} />
                )}
                <div className="min-w-0">
                    <div className="text-xs font-medium truncate" style={{ color: 'var(--text-primary)' }}>
                        {label}
                    </div>
                    <div className="text-[11px] truncate" style={{ color: 'var(--text-muted)' }}>
                        {detail}
                    </div>
                </div>
            </div>

            <span
                className={`pill shrink-0 ${
                    status === 'done'
                        ? 'pill-success'
                        : status === 'loading'
                            ? 'pill-primary'
                            : status === 'warn'
                                ? 'pill-warning'
                                : 'pill-neutral'
                }`}
            >
                {status === 'done'
                    ? 'Ready'
                    : status === 'loading'
                        ? 'Loading'
                        : status === 'warn'
                            ? 'Skipped'
                            : 'Queued'}
            </span>
        </div>
    );
};

export const BootScreen = ({ wsConnected, hasMarketData, onReady, onSkip }) => {
    const [boot, setBoot] = useState(null);
    const [pollError, setPollError] = useState(false);

    useEffect(() => {
        let active = true;
        let timer = null;

        const poll = async () => {
            try {
                const resp = await fetch(`${API_BASE}/api/boot/status`);
                if (!resp.ok) throw new Error('boot status unavailable');
                const data = await resp.json();
                if (!active) return;
                setBoot(data);
                setPollError(false);

                if (data.ready && wsConnected && hasMarketData) {
                    setTimeout(() => {
                        if (active) onReady?.();
                    }, 450);
                    return;
                }
            } catch {
                if (active) setPollError(true);
            }
            if (active) {
                timer = setTimeout(poll, 600);
            }
        };

        poll();
        return () => {
            active = false;
            if (timer) clearTimeout(timer);
        };
    }, [wsConnected, hasMarketData, onReady]);

    const hw = boot?.hardware;
    const gpu = boot?.gpu;
    const feeds = boot?.feeds;
    const progress = boot?.overall_progress ?? (wsConnected ? 15 : 5);
    const vramUsed = gpu?.vram_allocated_mb ?? 0;
    const vramTotal = gpu?.vram_total_mb || (hw?.vram_gb ? hw.vram_gb * 1024 : 0);
    const vramPct = vramTotal > 0 ? Math.min(100, (vramUsed / vramTotal) * 100) : 0;

    const feedStatus = feeds?.ready && wsConnected ? 'done' : 'loading';
    const hwStatus = hw ? 'done' : 'loading';

    const chronosStatus = !hw
        ? 'pending'
        : !hw.chronos_installed || hw.device === 'cpu'
            ? 'warn'
            : gpu?.chronos3_loaded
                ? 'done'
                : gpu?.stage === 'loading_chronos3'
                    ? 'loading'
                    : gpu?.ready
                        ? 'warn'
                        : 'pending';

    const timesfmStatus = !hw
        ? 'pending'
        : !hw.timesfm_installed || hw.device === 'cpu' || hw.low_vram_mode
            ? 'warn'
            : gpu?.timesfm3_loaded
                ? 'done'
                : gpu?.stage === 'loading_timesfm3'
                    ? 'loading'
                    : gpu?.ready
                        ? 'warn'
                        : 'pending';

    return (
        <div
            className="min-h-screen w-full flex items-center justify-center p-6"
            style={{ background: 'var(--bg-canvas)' }}
        >
            <div
                className="surface-panel w-full max-w-lg p-6 space-y-5"
                style={{ boxShadow: 'var(--shadow-lg)' }}
            >
                {/* Brand Header */}
                <div className="flex items-center justify-between gap-3">
                    <div className="flex items-center gap-3">
                        <div
                            className="w-10 h-10 rounded-lg flex items-center justify-center font-mono font-bold text-sm"
                            style={{ background: 'var(--accent-primary)', color: '#ffffff' }}
                        >
                            NT
                        </div>
                        <div>
                            <h1 className="text-base font-semibold tracking-tight">
                                Nautilus Terminal
                            </h1>
                            <p className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                                Initializing Rust Engine, Market Feeds &amp; Local CUDA Models
                            </p>
                        </div>
                    </div>

                    <span className="font-mono text-sm font-bold" style={{ color: 'var(--accent-primary)' }}>
                        {progress}%
                    </span>
                </div>

                {/* Overall Progress Bar */}
                <div className="space-y-1.5">
                    <div
                        className="w-full h-1.5 rounded-full overflow-hidden"
                        style={{ background: 'var(--bg-tertiary)' }}
                    >
                        <div
                            className="h-full transition-all duration-300"
                            style={{
                                width: `${Math.max(4, progress)}%`,
                                background: 'var(--accent-primary)',
                            }}
                        />
                    </div>
                    <div className="flex items-center justify-between text-[11px]" style={{ color: 'var(--text-muted)' }}>
                        <span className="truncate">
                            {pollError
                                ? 'Waiting for FastAPI backend on localhost:8000...'
                                : gpu?.message || 'Bootstrapping services...'}
                        </span>
                        {hw?.gpu_name && (
                            <span className="font-mono shrink-0 ml-2" style={{ color: 'var(--text-secondary)' }}>
                                {hw.device.toUpperCase()}
                            </span>
                        )}
                    </div>
                </div>

                {/* Boot Checklist */}
                <div className="space-y-2">
                    <StepRow
                        label="Market Data & WebSocket Streams"
                        detail={
                            feeds
                                ? `Crypto ${feeds.crypto_loaded}/${feeds.crypto_total} · Equities ${feeds.stocks_loaded}/${feeds.stocks_total}`
                                : 'Connecting to Binance Vision & Equities feeds...'
                        }
                        status={feedStatus}
                    />
                    <StepRow
                        label="Hardware & CUDA Runtime"
                        detail={
                            hw
                                ? `${hw.gpu_name} · ${hw.vram_gb} GB VRAM · ${
                                      hw.low_vram_mode ? 'Sequential Offload' : 'Full Resident VRAM'
                                  }`
                                : 'Probing PyTorch CUDA device...'
                        }
                        status={hwStatus}
                    />
                    <StepRow
                        label="Amazon Chronos-3 Base (473M · fp16)"
                        detail={
                            gpu?.chronos3_loaded
                                ? `Resident in CUDA VRAM (${gpu.chronos3_id})`
                                : gpu?.stage === 'loading_chronos3'
                                    ? 'Transferring weights to GPU memory...'
                                    : 'Zero-shot probabilistic quantile cone + event steering'
                        }
                        status={chronosStatus}
                    />
                    <StepRow
                        label="Google TimesFM 3.0 (330M · PyTorch)"
                        detail={
                            gpu?.timesfm3_loaded
                                ? `Resident in CUDA VRAM (${gpu.timesfm3_id})`
                                : gpu?.stage === 'loading_timesfm3'
                                    ? 'Transferring weights to GPU memory...'
                                    : 'Foundation time-series transformer for ensemble mode'
                        }
                        status={timesfmStatus}
                    />
                </div>

                {/* Live GPU VRAM Meter */}
                {vramTotal > 0 && (
                    <div
                        className="p-3 rounded-md space-y-1.5"
                        style={{
                            background: 'var(--bg-tertiary)',
                            border: '1px solid var(--border-subtle)',
                        }}
                    >
                        <div className="flex items-center justify-between text-[11px]">
                            <span className="flex items-center gap-1.5 font-medium" style={{ color: 'var(--text-secondary)' }}>
                                <Cpu className="w-3.5 h-3.5" style={{ color: 'var(--accent-cyan)' }} />
                                GPU VRAM Allocation
                            </span>
                            <span className="font-mono font-semibold" style={{ color: 'var(--text-primary)' }}>
                                {vramUsed.toFixed(0)} / {vramTotal.toFixed(0)} MB ({vramPct.toFixed(0)}%)
                            </span>
                        </div>
                        <div
                            className="w-full h-1.5 rounded-full overflow-hidden"
                            style={{ background: 'var(--bg-secondary)' }}
                        >
                            <div
                                className="h-full transition-all duration-300"
                                style={{
                                    width: `${Math.max(2, vramPct)}%`,
                                    background: vramPct > 88 ? 'var(--accent-warning)' : 'var(--accent-cyan)',
                                }}
                            />
                        </div>
                    </div>
                )}

                {gpu?.error && (
                    <div
                        className="px-3 py-2 rounded text-[11px]"
                        style={{
                            background: 'var(--accent-warning-soft)',
                            color: 'var(--accent-warning)',
                        }}
                    >
                        {gpu.error}
                    </div>
                )}

                {/* Footer Actions */}
                <div className="flex items-center justify-between pt-1">
                    <div className="flex items-center gap-3 text-[11px]" style={{ color: 'var(--text-muted)' }}>
                        <span className="flex items-center gap-1">
                            <Radio className="w-3 h-3" style={{ color: wsConnected ? 'var(--accent-success)' : 'var(--text-muted)' }} />
                            {wsConnected ? 'WS Live' : 'Connecting'}
                        </span>
                        <span className="flex items-center gap-1">
                            <Sparkles className="w-3 h-3" style={{ color: 'var(--accent-purple)' }} />
                            50 O(1) Indicators
                        </span>
                    </div>

                    <button
                        onClick={onSkip}
                        disabled={!wsConnected || !hasMarketData}
                        className="btn btn-ghost py-1.5 text-xs"
                        title="Enter terminal immediately while GPU models finish loading in background"
                    >
                        <span>Enter Terminal</span>
                        <ArrowRight className="w-3.5 h-3.5" />
                    </button>
                </div>
            </div>
        </div>
    );
};

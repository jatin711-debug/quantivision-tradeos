/**
 * BootScreen — QuantiVision Institutional Launch & GPU Telemetry Sequence
 * Displays real backend/CUDA startup progress with a smooth, deliberate staged
 * cadence (~2.8s minimum) and graceful fade-out into the trading terminal.
 */

import { useEffect, useState, useRef } from 'react';
import { Check, Loader2, Cpu, Radio, ShieldCheck, ArrowRight, AlertCircle } from 'lucide-react';
import { apiGet } from '../api/client';
import { ApiTokenForm } from './ApiTokenForm';
import { QuantiVisionMark } from './BrandLogo';

const STAGES = [
    { id: 'feeds', label: 'Market Data & Orderbook Streams' },
    { id: 'cuda', label: 'CUDA Hardware & VRAM Allocation' },
    { id: 'chronos', label: 'Amazon Chronos-3 Base (473M · FP16)' },
    { id: 'timesfm', label: 'Google TimesFM 3.0 (330M · PyTorch)' },
];

const SubsystemRow = ({ index, label, detail, state }) => {
    // state: 'done' | 'active' | 'pending' | 'warn'
    return (
        <div
            className="flex items-center justify-between gap-3 px-3.5 py-2.5 rounded-lg transition-all duration-300"
            style={{
                background:
                    state === 'active'
                        ? 'var(--bg-active)'
                        : state === 'done'
                            ? 'rgba(16, 185, 129, 0.04)'
                            : 'var(--bg-tertiary)',
                border: `1px solid ${
                    state === 'active'
                        ? 'var(--accent-primary-border)'
                        : state === 'done'
                            ? 'rgba(16, 185, 129, 0.22)'
                            : 'var(--border-subtle)'
                }`,
                opacity: state === 'pending' ? 0.55 : 1,
            }}
        >
            <div className="flex items-center gap-3 min-w-0">
                <div
                    className="w-6 h-6 rounded-md flex items-center justify-center shrink-0 font-mono text-[10px] font-semibold transition-colors duration-300"
                    style={{
                        background:
                            state === 'done'
                                ? 'var(--accent-success-soft)'
                                : state === 'active'
                                    ? 'var(--bg-active)'
                                    : state === 'warn'
                                        ? 'var(--accent-warning-soft)'
                                        : 'var(--bg-secondary)',
                        color:
                            state === 'done'
                                ? 'var(--accent-success)'
                                : state === 'active'
                                    ? 'var(--accent-primary)'
                                    : state === 'warn'
                                        ? 'var(--accent-warning)'
                                        : 'var(--text-muted)',
                    }}
                >
                    {state === 'done' ? (
                        <Check className="w-3.5 h-3.5" strokeWidth={2.5} />
                    ) : state === 'active' ? (
                        <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    ) : state === 'warn' ? (
                        <AlertCircle className="w-3.5 h-3.5" />
                    ) : (
                        `0${index + 1}`
                    )}
                </div>

                <div className="min-w-0">
                    <div
                        className="text-xs font-medium truncate tracking-tight"
                        style={{ color: 'var(--text-primary)' }}
                    >
                        {label}
                    </div>
                    <div
                        className="text-[11px] font-mono truncate mt-0.5"
                        style={{ color: 'var(--text-muted)' }}
                    >
                        {detail}
                    </div>
                </div>
            </div>

            <span
                className={`pill shrink-0 font-mono ${
                    state === 'done'
                        ? 'pill-success'
                        : state === 'active'
                            ? 'pill-primary'
                            : state === 'warn'
                                ? 'pill-warning'
                                : 'pill-neutral'
                }`}
            >
                {state === 'done'
                    ? 'Online'
                    : state === 'active'
                        ? 'Syncing'
                        : state === 'warn'
                            ? 'Standby'
                            : 'Queued'}
            </span>
        </div>
    );
};

export const BootScreen = ({ wsConnected, hasMarketData, onReady, onSkip }) => {
    const [boot, setBoot] = useState(null);
    const [pollError, setPollError] = useState(null);
    // Deliberate staged reveal (0..4) so even warm-cache boots feel crisp & readable
    const [revealedStep, setRevealedStep] = useState(0);
    const [displayProgress, setDisplayProgress] = useState(6);
    const [exiting, setExiting] = useState(false);
    const mountedAtRef = useRef(Date.now());
    const completedRef = useRef(false);

    // Poll backend boot telemetry
    useEffect(() => {
        let active = true;
        let timer = null;

        const poll = async () => {
            try {
                const data = await apiGet('/api/boot/status');
                if (!active) return;
                setBoot(data);
                setPollError(null);
            } catch (err) {
                if (active) setPollError(err);
            }
            if (active && !completedRef.current) {
                timer = setTimeout(poll, 550);
            }
        };

        poll();
        return () => {
            active = false;
            if (timer) clearTimeout(timer);
        };
    }, []);

    // Smoothly advance staged visual milestones (~520ms cadence) capped by actual backend readiness
    useEffect(() => {
        const hw = boot?.hardware;
        const gpu = boot?.gpu;
        const feeds = boot?.feeds;

        const feedsDone = Boolean(feeds?.ready && wsConnected);
        const hwDone = Boolean(hw);
        const chronosDone = Boolean(
            hw && (gpu?.chronos3_loaded || !hw.chronos_installed || hw.device === 'cpu' || gpu?.ready)
        );
        const timesfmDone = Boolean(
            hw && (gpu?.timesfm3_loaded || !hw.timesfm_installed || hw.device === 'cpu' || hw.low_vram_mode || gpu?.ready)
        );

        let maxAllowed = 0;
        if (feedsDone) maxAllowed = 1;
        if (feedsDone && hwDone) maxAllowed = 2;
        if (feedsDone && hwDone && chronosDone) maxAllowed = 3;
        if (feedsDone && hwDone && chronosDone && timesfmDone && boot?.ready && hasMarketData) {
            maxAllowed = 4;
        }

        if (revealedStep < maxAllowed) {
            const delay = revealedStep === 0 ? 480 : 540;
            const t = setTimeout(() => {
                setRevealedStep((prev) => Math.min(prev + 1, maxAllowed));
            }, delay);
            return () => clearTimeout(t);
        }
    }, [boot, wsConnected, hasMarketData, revealedStep]);

    // Smoothly interpolate displayed progress bar
    useEffect(() => {
        const backendPct = boot?.overall_progress ?? 10;
        const stagedPct = [10, 32, 58, 84, 100][revealedStep] ?? 100;
        const target = Math.min(stagedPct, Math.max(stagedPct === 100 ? 100 : 0, backendPct));
        const clampedTarget = revealedStep === 4 ? 100 : Math.min(stagedPct, Math.max(12, backendPct));

        const interval = setInterval(() => {
            setDisplayProgress((curr) => {
                if (curr >= clampedTarget) return clampedTarget;
                const step = Math.max(1, Math.ceil((clampedTarget - curr) / 5));
                return Math.min(clampedTarget, curr + step);
            });
        }, 40);
        return () => clearInterval(interval);
    }, [boot?.overall_progress, revealedStep]);

    // Hold briefly at 100% ("All Systems Nominal"), then fade cleanly into terminal
    useEffect(() => {
        if (revealedStep < 4 || completedRef.current) return;
        const elapsed = Date.now() - mountedAtRef.current;
        const minDurationMs = 2700;
        const holdMs = Math.max(650, minDurationMs - elapsed);

        const fadeTimer = setTimeout(() => {
            completedRef.current = true;
            setExiting(true);
            setTimeout(() => onReady?.(), 360);
        }, holdMs);

        return () => clearTimeout(fadeTimer);
    }, [revealedStep, onReady]);

    const hw = boot?.hardware;
    const gpu = boot?.gpu;
    const feeds = boot?.feeds;

    const vramUsed = revealedStep >= 3 ? (gpu?.vram_allocated_mb ?? 0) : revealedStep === 2 ? Math.round((gpu?.vram_allocated_mb ?? 0) * 0.45) : 0;
    const vramTotal = gpu?.vram_total_mb || (hw?.vram_gb ? hw.vram_gb * 1024 : 0);
    const vramPct = vramTotal > 0 ? Math.min(100, (vramUsed / vramTotal) * 100) : 0;

    const getStepState = (idx) => {
        if (idx === 0) return revealedStep >= 1 ? 'done' : 'active';
        if (idx === 1) return revealedStep >= 2 ? 'done' : revealedStep === 1 ? 'active' : 'pending';
        if (idx === 2) {
            if (revealedStep >= 3) return gpu?.chronos3_loaded ? 'done' : 'warn';
            return revealedStep === 2 ? 'active' : 'pending';
        }
        if (idx === 3) {
            if (revealedStep >= 4) return gpu?.timesfm3_loaded ? 'done' : 'warn';
            return revealedStep === 3 ? 'active' : 'pending';
        }
        return 'pending';
    };

    const stepDetails = [
        feeds
            ? `Crypto ${feeds.crypto_loaded}/${feeds.crypto_total} pairs · Equities ${feeds.stocks_loaded}/${feeds.stocks_total} tickers`
            : 'Establishing Binance Vision & Equities WebSocket feeds...',
        hw
            ? `${hw.gpu_name} · ${hw.vram_gb.toFixed(1)} GB VRAM · ${hw.low_vram_mode ? 'Sequential Offload' : 'Full Resident Mode'}`
            : 'Inspecting PyTorch CUDA device & memory budget...',
        gpu?.chronos3_loaded && revealedStep >= 3
            ? `Hot in VRAM · ${gpu.chronos3_id}`
            : 'Loading zero-shot probabilistic quantile weights...',
        gpu?.timesfm3_loaded && revealedStep >= 4
            ? `Hot in VRAM · ${gpu.timesfm3_id}`
            : 'Loading foundation transformer weights for ensemble...',
    ];

    const statusLine =
        pollError
            ? pollError.status
                ? pollError.message
                : 'Waiting for the QuantiVision server...'
            : revealedStep >= 4
                ? 'All subsystems nominal — launching workspace...'
                : revealedStep === 3
                    ? 'Verifying Google TimesFM 3.0 CUDA tensor resident state...'
                    : revealedStep === 2
                        ? 'Verifying Amazon Chronos-3 Base FP16 weights on GPU...'
                        : revealedStep === 1
                            ? `Calibrating ${hw?.gpu_name || 'CUDA'} runtime...`
                            : 'Synchronizing live market streams & execution ledger...';

    return (
        <div
            className="min-h-screen w-full flex items-center justify-center p-6 relative overflow-hidden transition-opacity duration-300"
            style={{
                background: 'var(--bg-canvas)',
                opacity: exiting ? 0 : 1,
            }}
        >
            {/* Subtle Institutional Precision Grid Backdrop */}
            <div
                className="pointer-events-none absolute inset-0"
                style={{
                    backgroundImage:
                        'linear-gradient(to right, rgba(148,163,184,0.04) 1px, transparent 1px), linear-gradient(to bottom, rgba(148,163,184,0.04) 1px, transparent 1px)',
                    backgroundSize: '36px 36px',
                    maskImage: 'radial-gradient(ellipse 70% 70% at 50% 50%, black 20%, transparent 100%)',
                    WebkitMaskImage: 'radial-gradient(ellipse 70% 70% at 50% 50%, black 20%, transparent 100%)',
                }}
            />

            <div
                className="relative w-full max-w-[540px] rounded-xl overflow-hidden transition-transform duration-300"
                style={{
                    background: 'var(--bg-secondary)',
                    border: '1px solid var(--border-strong)',
                    boxShadow: 'var(--shadow-lg)',
                    transform: exiting ? 'scale(0.985)' : 'scale(1)',
                }}
            >
                {/* Precision 2px Top Accent Progress Rail */}
                <div className="w-full h-[2px]" style={{ background: 'var(--bg-tertiary)' }}>
                    <div
                        className="h-full transition-all duration-300 ease-out"
                        style={{
                            width: `${displayProgress}%`,
                            background:
                                revealedStep >= 4
                                    ? 'var(--accent-success)'
                                    : 'linear-gradient(90deg, var(--accent-primary), var(--accent-cyan))',
                        }}
                    />
                </div>

                <div className="p-6 space-y-5">
                    {/* Centered / Left-Aligned Institutional Brand Header */}
                    <div className="flex items-center justify-between gap-4">
                        <div className="flex items-center gap-3.5">
                            <QuantiVisionMark size={46} />
                            <div>
                                <div className="flex items-center gap-2">
                                    <h1
                                        className="text-base font-semibold tracking-tight"
                                        style={{ color: 'var(--text-primary)' }}
                                    >
                                        QuantiVision
                                    </h1>
                                    <span
                                        className="px-1.5 py-0.5 rounded text-[9px] font-mono font-semibold uppercase tracking-widest"
                                        style={{
                                            background: 'var(--bg-tertiary)',
                                            border: '1px solid var(--border-default)',
                                            color: 'var(--text-secondary)',
                                        }}
                                    >
                                        v3.0
                                    </span>
                                </div>
                                <p
                                    className="text-[11px] font-mono uppercase tracking-[0.14em] mt-0.5"
                                    style={{ color: 'var(--text-muted)' }}
                                >
                                    Quantitative Execution Terminal
                                </p>
                            </div>
                        </div>

                        <div className="text-right">
                            <div
                                className="font-mono text-lg font-bold leading-none"
                                style={{
                                    color: revealedStep >= 4 ? 'var(--accent-success)' : 'var(--text-primary)',
                                }}
                            >
                                {displayProgress}%
                            </div>
                            <div
                                className="text-[10px] font-mono uppercase tracking-wider mt-1"
                                style={{ color: 'var(--text-muted)' }}
                            >
                                {revealedStep >= 4 ? 'Nominal' : 'Booting'}
                            </div>
                        </div>
                    </div>

                    {/* Hardware & Engine Telemetry Strip */}
                    <div
                        className="grid grid-cols-3 gap-2 p-2.5 rounded-lg text-[11px]"
                        style={{
                            background: 'var(--bg-primary)',
                            border: '1px solid var(--border-subtle)',
                        }}
                    >
                        <div>
                            <div className="text-[9px] font-mono uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
                                Core Engine
                            </div>
                            <div className="font-mono font-semibold mt-0.5 truncate">Nautilus Rust</div>
                        </div>
                        <div>
                            <div className="text-[9px] font-mono uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
                                Accelerator
                            </div>
                            <div className="font-mono font-semibold mt-0.5 truncate" style={{ color: 'var(--accent-cyan)' }}>
                                {hw ? `${hw.device.toUpperCase()} · ${hw.vram_gb.toFixed(0)}GB` : 'Detecting...'}
                            </div>
                        </div>
                        <div>
                            <div className="text-[9px] font-mono uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
                                Feature Engine
                            </div>
                            <div className="font-mono font-semibold mt-0.5 truncate">50 O(1) Causal</div>
                        </div>
                    </div>

                    {pollError?.status === 401 && <ApiTokenForm />}

                    {/* Staged Subsystem Checklist */}
                    <div className="space-y-2">
                        {STAGES.map((st, idx) => (
                            <SubsystemRow
                                key={st.id}
                                index={idx}
                                label={st.label}
                                detail={stepDetails[idx]}
                                state={getStepState(idx)}
                            />
                        ))}
                    </div>

                    {/* Live GPU VRAM Allocation Meter */}
                    {vramTotal > 0 && (
                        <div
                            className="px-3.5 py-2.5 rounded-lg space-y-1.5"
                            style={{
                                background: 'var(--bg-primary)',
                                border: '1px solid var(--border-subtle)',
                            }}
                        >
                            <div className="flex items-center justify-between text-[11px]">
                                <span
                                    className="flex items-center gap-1.5 font-medium"
                                    style={{ color: 'var(--text-secondary)' }}
                                >
                                    <Cpu className="w-3.5 h-3.5" style={{ color: 'var(--accent-cyan)' }} />
                                    Resident GPU Memory
                                </span>
                                <span className="font-mono font-semibold" style={{ color: 'var(--text-primary)' }}>
                                    {vramUsed.toLocaleString(undefined, { maximumFractionDigits: 0 })} /{' '}
                                    {vramTotal.toLocaleString(undefined, { maximumFractionDigits: 0 })} MB
                                    <span className="ml-1.5" style={{ color: 'var(--text-muted)' }}>
                                        ({vramPct.toFixed(0)}%)
                                    </span>
                                </span>
                            </div>
                            <div
                                className="w-full h-1.5 rounded-full overflow-hidden"
                                style={{ background: 'var(--bg-tertiary)' }}
                            >
                                <div
                                    className="h-full transition-all duration-500 ease-out"
                                    style={{
                                        width: `${Math.max(2, vramPct)}%`,
                                        background:
                                            vramPct > 88
                                                ? 'var(--accent-warning)'
                                                : 'linear-gradient(90deg, var(--accent-primary), var(--accent-cyan))',
                                    }}
                                />
                            </div>
                        </div>
                    )}

                    {/* Status Line + Footer */}
                    <div
                        className="flex items-center justify-between gap-3 pt-3"
                        style={{ borderTop: '1px solid var(--border-subtle)' }}
                    >
                        <div className="flex items-center gap-2 min-w-0 text-[11px]" style={{ color: 'var(--text-muted)' }}>
                            {revealedStep >= 4 ? (
                                <ShieldCheck className="w-3.5 h-3.5 shrink-0" style={{ color: 'var(--accent-success)' }} />
                            ) : (
                                <Radio
                                    className="w-3.5 h-3.5 shrink-0 animate-pulse"
                                    style={{ color: wsConnected ? 'var(--accent-primary)' : 'var(--text-muted)' }}
                                />
                            )}
                            <span className="truncate font-mono">{statusLine}</span>
                        </div>

                        <button
                            onClick={() => {
                                completedRef.current = true;
                                onSkip?.();
                            }}
                            disabled={!wsConnected || !hasMarketData}
                            className="btn btn-ghost py-1 px-2.5 text-[11px] shrink-0"
                        >
                            <span>Skip</span>
                            <ArrowRight className="w-3 h-3" />
                        </button>
                    </div>

                    {/* Subtle QuantiVision Credit */}
                    <div className="flex items-center justify-between text-[10px] font-mono pt-1" style={{ color: 'var(--text-muted)' }}>
                        <span>© {new Date().getFullYear()} QuantiVision</span>
                        <a
                            href="https://www.quantivision.ca/"
                            target="_blank"
                            rel="noopener noreferrer"
                            className="hover:underline transition-colors"
                            style={{ color: 'var(--text-secondary)' }}
                        >
                            quantivision.ca ↗
                        </a>
                    </div>
                </div>
            </div>
        </div>
    );
};

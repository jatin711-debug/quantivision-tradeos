/**
 * ChartSection — TradingView Lightweight Charts Pro Canvas
 * - ResizeObserver-backed full-bleed responsive canvas
 * - True multi-timeframe + configurable X-days history via GET /api/candles/{market}/{symbol}
 *   seamlessly merged with live WebSocket candle ticks
 * - Unlimited Nautilus O(1) + Causal SMC / FVG / Volume Profile / Squeeze overlays
 * - AI Probabilistic Forecast Fan (Amazon Chronos-3 + Google TimesFM 2.5, 4 GB VRAM safe)
 *   with Chronos-3 Natural-Language Event Steering
 * - Seamless Dark/Light theme switching
 */

import { useEffect, useRef, useMemo, useState } from 'react';
import { useSelector, useDispatch } from 'react-redux';
import {
    createChart,
    ColorType,
    CrosshairMode,
    CandlestickSeries,
    HistogramSeries,
    LineSeries,
    AreaSeries,
} from 'lightweight-charts';
import {
    SlidersHorizontal,
    CandlestickChart,
    TrendingUp,
    Activity,
    Check,
    Calendar,
    Loader2,
    Sparkles,
    X,
} from 'lucide-react';
import { TimeframeSelector } from './TimeframeSelector';
import { Badge, formatPrice, formatPct, normalizeSignal } from './ui';
import { selectActiveCoinData, selectActiveSymbol, selectMarketType } from '../store/tradingSlice';
import {
    selectViewTimeframe,
    selectLookbackDays,
    selectChartType,
    selectSelectedIndicator,
    setLookbackDays,
    setChartType,
    setSelectedIndicator,
} from '../store/uiSlice';
import { selectTheme } from '../store/themeSlice';
import { DrawingToolbar } from './chart/DrawingToolbar';
import {
    DrawingOverlayPrimitive,
    TOOL_REQUIRED_POINTS,
    screenToPoint,
    hitTestDrawings,
    computeAutoFibDrawing,
} from './chart/drawingPrimitives';

const API_BASE = 'http://localhost:8000';

// Client-side LRU cache for historical candles (instant repeat timeframe/day/symbol switches)
const CANDLE_CACHE = new Map();
const CANDLE_CACHE_TTL_MS = 45_000;
const CANDLE_CACHE_MAX = 30;

const readCachedCandles = (key) => {
    const entry = CANDLE_CACHE.get(key);
    if (!entry) return null;
    if (Date.now() - entry.ts > CANDLE_CACHE_TTL_MS) {
        CANDLE_CACHE.delete(key);
        return null;
    }
    return entry.candles;
};

const writeCachedCandles = (key, candles) => {
    if (CANDLE_CACHE.size >= CANDLE_CACHE_MAX) {
        const oldestKey = CANDLE_CACHE.keys().next().value;
        CANDLE_CACHE.delete(oldestKey);
    }
    CANDLE_CACHE.set(key, { ts: Date.now(), candles });
};

const LOOKBACK_PRESETS = [
    { label: '1D', days: 1 },
    { label: '3D', days: 3 },
    { label: '7D', days: 7 },
    { label: '30D', days: 30 },
    { label: '90D', days: 90 },
    { label: '1Y', days: 365 },
];

const OVERLAY_CATALOG = [
    { id: 'ema_fast', label: 'EMA 9', color: '#22d3ee', keys: [['ema_fast', '#22d3ee', 1, 0]] },
    { id: 'ema_slow', label: 'EMA 21', color: '#f59e0b', keys: [['ema_slow', '#f59e0b', 1, 0]] },
    { id: 'ema_50', label: 'EMA 50', color: '#a855f7', keys: [['ema_50', '#a855f7', 2, 0]] },
    { id: 'ema_200', label: 'EMA 200', color: '#f43f5e', keys: [['ema_200', '#f43f5e', 2, 0]] },
    { id: 'vwap', label: 'VWAP', color: '#ec4899', keys: [['vwap', '#ec4899', 1, 2]] },
    { id: 'hma_20', label: 'HMA 20', color: '#10b981', keys: [['hma_20', '#10b981', 1, 0]] },
    {
        id: 'vp',
        label: 'Volume Profile (POC/VA)',
        color: '#f97316',
        keys: [
            ['vp_poc', '#f97316', 2, 0],
            ['vp_vah', '#fb923c', 1, 2],
            ['vp_val', '#fb923c', 1, 2],
        ],
    },
    {
        id: 'smc',
        label: 'Causal SMC Swings',
        color: '#06b6d4',
        keys: [
            ['smc_swing_high', '#ef4444', 1, 2],
            ['smc_swing_low', '#10b981', 1, 2],
        ],
    },
    {
        id: 'fvg',
        label: 'Fair Value Gaps (FVG)',
        color: '#8b5cf6',
        keys: [
            ['fvg_bull_level', '#10b981', 1, 1],
            ['fvg_bear_level', '#f43f5e', 1, 1],
        ],
    },
    {
        id: 'bb',
        label: 'Bollinger (20,2)',
        color: '#60a5fa',
        keys: [
            ['bb_upper', '#60a5fa', 1, 2],
            ['bb_middle', '#94a3b8', 1, 0],
            ['bb_lower', '#60a5fa', 1, 2],
        ],
    },
    {
        id: 'kc',
        label: 'Keltner (20,1.5)',
        color: '#fbbf24',
        keys: [
            ['kc_upper', '#fbbf24', 1, 2],
            ['kc_lower', '#fbbf24', 1, 2],
        ],
    },
    {
        id: 'dc',
        label: 'Donchian (20)',
        color: '#34d399',
        keys: [
            ['dc_upper', '#34d399', 1, 2],
            ['dc_lower', '#34d399', 1, 2],
        ],
    },
];

const TF_SECONDS = { '1m': 60, '5m': 300, '15m': 900, '1h': 3600, '4h': 14400, '1d': 86400 };

const INDICATOR_KEYS = [
    'ema_fast', 'ema_slow', 'ema_50', 'ema_200', 'hma_20', 'vwap',
    'rsi', 'macd', 'macd_signal', 'bb_upper', 'bb_middle', 'bb_lower',
    'kc_upper', 'kc_lower', 'dc_upper', 'dc_lower', 'atr',
    'vp_poc', 'vp_vah', 'vp_val', 'smc_swing_high', 'smc_swing_low',
    'fvg_bull_level', 'fvg_bear_level', 'squeeze_momentum', 'squeeze_on',
];

const aggregateCandles = (candles, targetTimeframe) => {
    if (!candles || candles.length === 0) return [];
    const interval = TF_SECONDS[targetTimeframe] || 60;

    const nowSec = Math.floor(Date.now() / 1000);
    const normalized = candles.map((c, idx) => ({
        ...c,
        ts: Number.isFinite(Number(c.timestamp)) && Number(c.timestamp) > 0
            ? Number(c.timestamp)
            : nowSec - (candles.length - idx) * 60,
    }));

    const buckets = new Map();
    for (const c of normalized) {
        const bucketTs = Math.floor(c.ts / interval) * interval;
        const existing = buckets.get(bucketTs);
        if (!existing) {
            buckets.set(bucketTs, {
                ...c,
                timestamp: bucketTs,
                open: Number(c.open) || 0,
                high: Number(c.high) || 0,
                low: Number(c.low) || 0,
                close: Number(c.close) || 0,
                volume: Number(c.volume) || 0,
            });
        } else {
            existing.high = Math.max(existing.high, Number(c.high) || existing.high);
            existing.low = Math.min(existing.low, Number(c.low) || existing.low);
            existing.close = Number(c.close) || existing.close;
            existing.volume += Number(c.volume) || 0;
            for (const key of INDICATOR_KEYS) {
                if (c[key] !== undefined) existing[key] = c[key];
            }
        }
    }

    return Array.from(buckets.values()).sort((a, b) => a.timestamp - b.timestamp);
};

export const ChartSection = () => {
    const dispatch = useDispatch();
    const chartContainerRef = useRef(null);
    const chartRef = useRef(null);
    const candleSeriesRef = useRef(null);
    const lineSeriesRef = useRef(null);
    const areaSeriesRef = useRef(null);
    const volumeSeriesRef = useRef(null);
    const indicatorSeriesRef = useRef({});
    const forecastSeriesRef = useRef({});
    const positionLinesRef = useRef([]);
    const drawingPrimitiveRef = useRef(null);
    const draftDrawingRef = useRef(null);
    const dragStateRef = useRef(null);
    const overlaysMenuRef = useRef(null);
    const forecastMenuRef = useRef(null);

    const activeSymbol = useSelector(selectActiveSymbol);
    const marketType = useSelector(selectMarketType);
    const activeCoinData = useSelector(selectActiveCoinData);
    const viewTimeframe = useSelector(selectViewTimeframe);
    const lookbackDays = useSelector(selectLookbackDays);
    const chartType = useSelector(selectChartType);
    const selectedIndicator = useSelector(selectSelectedIndicator);
    const theme = useSelector(selectTheme);

    const [activeOverlays, setActiveOverlays] = useState([]);
    const [overlaysOpen, setOverlaysOpen] = useState(false);
    const [hoverCandle, setHoverCandle] = useState(null);
    const [customDaysInput, setCustomDaysInput] = useState(String(lookbackDays));
    const [historyState, setHistoryState] = useState({ key: '', candles: [] });
    const [historyLoading, setHistoryLoading] = useState(false);
    const renderedSeriesMetaRef = useRef({ key: '', count: 0, lastTs: 0 });

    // AI Foundation Model Forecast State (Chronos-3 + TimesFM)
    const [forecastOpen, setForecastOpen] = useState(false);
    const [forecastModel, setForecastModel] = useState('chronos3');
    const [chronosSize, setChronosSize] = useState('auto');
    const [timesfmVersion, setTimesfmVersion] = useState('3.0');
    const [forecastHorizon, setForecastHorizon] = useState(24);
    const [contextNote, setContextNote] = useState('');
    const [forecastLoading, setForecastLoading] = useState(false);
    const [forecastError, setForecastError] = useState(null);
    const [forecastData, setForecastData] = useState(null);
    const [hwInfo, setHwInfo] = useState(null);

    // Interactive Chart Drawing Suite State
    const [activeTool, setActiveTool] = useState('cursor');
    const [drawings, setDrawings] = useState([]);
    const [selectedDrawingId, setSelectedDrawingId] = useState(null);
    const [autoFibEnabled, setAutoFibEnabled] = useState(false);
    const [magnetEnabled, setMagnetEnabled] = useState(false);
    const [stayInMode, setStayInMode] = useState(false);
    const [drawingsLocked, setDrawingsLocked] = useState(false);
    const [drawingsHidden, setDrawingsHidden] = useState(false);
    const [textPrompt, setTextPrompt] = useState(null); // { x, y, point, value }
    const [draftAnchorCount, setDraftAnchorCount] = useState(0);

    const drawingStorageKey = `qv_drawings_${marketType}_${activeSymbol}`;

    // Load per-symbol persisted drawings when switching symbol or market
    useEffect(() => {
        draftDrawingRef.current = null;
        dragStateRef.current = null;
        setDraftAnchorCount(0);
        setSelectedDrawingId(null);
        setTextPrompt(null);
        try {
            const raw = localStorage.getItem(drawingStorageKey);
            setDrawings(raw ? JSON.parse(raw) : []);
        } catch {
            setDrawings([]);
        }
    }, [drawingStorageKey]);

    // Persist drawings whenever modified
    useEffect(() => {
        if (!activeSymbol) return;
        try {
            localStorage.setItem(drawingStorageKey, JSON.stringify(drawings));
        } catch {
            // ignore storage quota errors
        }
    }, [drawings, drawingStorageKey, activeSymbol]);

    // Keyboard shortcuts: Escape cancels tool/draft; Delete removes selected drawing
    useEffect(() => {
        const onKeyDown = (e) => {
            const tag = document.activeElement?.tagName?.toLowerCase();
            if (tag === 'input' || tag === 'textarea' || tag === 'select') return;
            if (e.key === 'Escape') {
                draftDrawingRef.current = null;
                setDraftAnchorCount(0);
                setTextPrompt(null);
                setActiveTool('cursor');
                drawingPrimitiveRef.current?.updateState({ draft: null });
            } else if ((e.key === 'Delete' || e.key === 'Backspace') && selectedDrawingId && !drawingsLocked) {
                e.preventDefault();
                setDrawings((prev) => prev.filter((d) => d.id !== selectedDrawingId));
                setSelectedDrawingId(null);
            }
        };
        window.addEventListener('keydown', onKeyDown);
        return () => window.removeEventListener('keydown', onKeyDown);
    }, [selectedDrawingId, drawingsLocked]);

    useEffect(() => {
        setCustomDaysInput(String(lookbackDays));
    }, [lookbackDays]);

    // Clear stale forecast cone when switching symbol or timeframe
    useEffect(() => {
        setForecastData(null);
        setForecastError(null);
    }, [activeSymbol, marketType, viewTimeframe]);

    // Query local GPU/VRAM profile once when opening AI Forecast popover
    useEffect(() => {
        if (!forecastOpen || hwInfo) return;
        fetch(`${API_BASE}/api/forecast/status`)
            .then((r) => (r.ok ? r.json() : null))
            .then((d) => {
                if (d?.ok && d.hardware) setHwInfo(d.hardware);
            })
            .catch(() => {});
    }, [forecastOpen, hwInfo]);

    const toggleOverlay = (id) => {
        setActiveOverlays((prev) =>
            prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
        );
    };

    const historyKey = `${marketType}:${activeSymbol}:${viewTimeframe}:${lookbackDays}`;

    // Fetch configurable X-days historical bars with LRU caching & strict key isolation
    useEffect(() => {
        if (!activeSymbol) return;

        const cached = readCachedCandles(historyKey);
        if (cached && cached.length > 0) {
            setHistoryState({ key: historyKey, candles: cached });
            setHistoryLoading(false);
            return;
        }

        const controller = new AbortController();
        setHistoryLoading(true);
        fetch(
            `${API_BASE}/api/candles/${marketType}/${encodeURIComponent(activeSymbol)}?timeframe=${encodeURIComponent(viewTimeframe)}&days=${lookbackDays}`,
            { signal: controller.signal }
        )
            .then((r) => (r.ok ? r.json() : null))
            .then((data) => {
                if (controller.signal.aborted) return;
                if (data?.ok && Array.isArray(data.candles) && data.candles.length > 0) {
                    writeCachedCandles(historyKey, data.candles);
                    setHistoryState({ key: historyKey, candles: data.candles });
                } else {
                    setHistoryState({ key: historyKey, candles: [] });
                }
            })
            .catch(() => {})
            .finally(() => {
                if (!controller.signal.aborted) setHistoryLoading(false);
            });

        return () => controller.abort();
    }, [historyKey, marketType, activeSymbol, viewTimeframe, lookbackDays]);

    // Close popovers on outside click
    useEffect(() => {
        if (!overlaysOpen && !forecastOpen) return;
        const onClick = (e) => {
            if (overlaysOpen && overlaysMenuRef.current && !overlaysMenuRef.current.contains(e.target)) {
                setOverlaysOpen(false);
            }
            if (forecastOpen && forecastMenuRef.current && !forecastMenuRef.current.contains(e.target)) {
                setForecastOpen(false);
            }
        };
        document.addEventListener('mousedown', onClick);
        return () => document.removeEventListener('mousedown', onClick);
    }, [overlaysOpen, forecastOpen]);

    const runAiForecast = async () => {
        if (!activeSymbol) return;
        setForecastLoading(true);
        setForecastError(null);
        try {
            const payload = {
                market: marketType,
                symbol: activeSymbol,
                timeframe: viewTimeframe,
                days: lookbackDays,
                horizon: forecastHorizon,
                model: forecastModel,
                timesfm_version: timesfmVersion,
                context_note: contextNote.trim(),
            };
            if (chronosSize !== 'auto') {
                payload.chronos_size = chronosSize;
            }
            const resp = await fetch(`${API_BASE}/api/forecast`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload),
            });
            const data = await resp.json();
            if (!resp.ok || !data?.ok) {
                throw new Error(data?.detail || 'Forecast request failed');
            }
            setForecastData(data.forecast);
            if (data.hardware) setHwInfo(data.hardware);
            setForecastOpen(false);
        } catch (err) {
            setForecastError(err.message);
        } finally {
            setForecastLoading(false);
        }
    };

    // Merge matched historical bars with real-time WS tail updates (never mix stale keys!)
    const matchedHistory = historyState.key === historyKey ? historyState.candles : [];

    const chartCandles = useMemo(() => {
        const wsCandles = activeCoinData.candles || [];
        if (matchedHistory.length === 0) {
            return historyLoading ? [] : aggregateCandles(wsCandles, viewTimeframe);
        }
        const interval = TF_SECONDS[viewTimeframe] || 60;
        const merged = matchedHistory.slice();
        if (wsCandles.length > 0) {
            const lastHist = merged[merged.length - 1];
            const lastHistTs = lastHist.timestamp;
            const liveTail = wsCandles.filter((c) => Number(c.timestamp) >= lastHistTs);
            if (liveTail.length > 0) {
                const aggTail = aggregateCandles(liveTail, viewTimeframe);
                for (const bar of aggTail) {
                    const last = merged[merged.length - 1];
                    if (bar.timestamp === last.timestamp) {
                        merged[merged.length - 1] = {
                            ...last,
                            high: Math.max(last.high, bar.high),
                            low: Math.min(last.low, bar.low),
                            close: bar.close,
                            volume: Math.max(last.volume, bar.volume),
                        };
                    } else if (bar.timestamp > last.timestamp && bar.timestamp - last.timestamp <= interval * 4) {
                        merged.push(bar);
                    }
                }
            }
        }
        return merged;
    }, [matchedHistory, historyLoading, activeCoinData.candles, viewTimeframe]);

    const { direction, confidence, regime, changePct } = normalizeSignal(activeCoinData);
    const latestCandle = chartCandles.length > 0 ? chartCandles[chartCandles.length - 1] : null;
    const displayCandle = hoverCandle || latestCandle;

    // Initialize chart once + ResizeObserver
    useEffect(() => {
        const container = chartContainerRef.current;
        if (!container) return;

        const curTheme = document.documentElement.getAttribute('data-theme') || 'black';
        const isLight = curTheme === 'light';
        const isBlack = curTheme === 'black';
        const chart = createChart(container, {
            width: container.clientWidth || 600,
            height: container.clientHeight || 320,
            layout: {
                background: { type: ColorType.Solid, color: isLight ? '#ffffff' : isBlack ? '#050505' : '#0c1017' },
                textColor: isLight ? '#64748b' : isBlack ? '#71717a' : '#7b879e',
                fontFamily: "'JetBrains Mono', monospace",
                fontSize: 11,
            },
            grid: {
                vertLines: { color: isLight ? 'rgba(15,23,42,0.05)' : 'rgba(255,255,255,0.038)' },
                horzLines: { color: isLight ? 'rgba(15,23,42,0.05)' : 'rgba(255,255,255,0.038)' },
            },
            crosshair: {
                mode: CrosshairMode.Normal,
                vertLine: { color: isLight ? '#94a3b8' : isBlack ? '#71717a' : '#475569', width: 1, style: 2 },
                horzLine: { color: isLight ? '#94a3b8' : isBlack ? '#71717a' : '#475569', width: 1, style: 2 },
            },
            rightPriceScale: {
                borderColor: isLight ? 'rgba(15,23,42,0.10)' : isBlack ? 'rgba(255,255,255,0.10)' : 'rgba(255,255,255,0.08)',
                scaleMargins: { top: 0.12, bottom: 0.18 },
            },
            timeScale: {
                borderColor: isLight ? 'rgba(15,23,42,0.10)' : isBlack ? 'rgba(255,255,255,0.10)' : 'rgba(255,255,255,0.08)',
                timeVisible: true,
                secondsVisible: false,
                barSpacing: 7,
                minBarSpacing: 2,
                rightOffset: 10,
            },
        });

        const candleSeries = chart.addSeries(CandlestickSeries, {
            upColor: '#10b981',
            downColor: '#f43f5e',
            borderUpColor: '#10b981',
            borderDownColor: '#f43f5e',
            wickUpColor: '#10b981',
            wickDownColor: '#f43f5e',
        });

        const lineSeries = chart.addSeries(LineSeries, {
            color: '#3b82f6',
            lineWidth: 2,
            visible: false,
        });

        const areaSeries = chart.addSeries(AreaSeries, {
            lineColor: '#3b82f6',
            topColor: 'rgba(59, 130, 246, 0.28)',
            bottomColor: 'rgba(59, 130, 246, 0.0)',
            lineWidth: 2,
            visible: false,
        });

        const volumeSeries = chart.addSeries(HistogramSeries, {
            priceFormat: { type: 'volume' },
            priceScaleId: 'volume',
        });
        chart.priceScale('volume').applyOptions({
            scaleMargins: { top: 0.84, bottom: 0 },
        });

        chart.subscribeCrosshairMove((param) => {
            if (!param || !param.time) {
                setHoverCandle(null);
                return;
            }
            const cData = param.seriesData.get(candleSeries);
            const vData = param.seriesData.get(volumeSeries);
            if (cData && cData.open !== undefined) {
                setHoverCandle({
                    open: cData.open,
                    high: cData.high,
                    low: cData.low,
                    close: cData.close,
                    volume: vData?.value ?? 0,
                });
            }
        });

        chartRef.current = chart;
        candleSeriesRef.current = candleSeries;
        lineSeriesRef.current = lineSeries;
        areaSeriesRef.current = areaSeries;
        volumeSeriesRef.current = volumeSeries;

        const drawingPrim = new DrawingOverlayPrimitive();
        candleSeries.attachPrimitive(drawingPrim);
        drawingPrimitiveRef.current = drawingPrim;

        const ro = new ResizeObserver((entries) => {
            for (const entry of entries) {
                const { width, height } = entry.contentRect;
                if (width > 0 && height > 0) {
                    chart.applyOptions({ width: Math.floor(width), height: Math.floor(height) });
                }
            }
        });
        ro.observe(container);

        return () => {
            ro.disconnect();
            chart.remove();
            chartRef.current = null;
            candleSeriesRef.current = null;
            lineSeriesRef.current = null;
            areaSeriesRef.current = null;
            volumeSeriesRef.current = null;
            forecastSeriesRef.current = {};
            drawingPrimitiveRef.current = null;
        };
    }, []);

    // Live theme sync
    useEffect(() => {
        if (!chartRef.current) return;
        const isLight = theme === 'light';
        const isBlack = theme === 'black';
        chartRef.current.applyOptions({
            layout: {
                background: { type: ColorType.Solid, color: isLight ? '#ffffff' : isBlack ? '#050505' : '#0c1017' },
                textColor: isLight ? '#64748b' : isBlack ? '#71717a' : '#7b879e',
            },
            grid: {
                vertLines: { color: isLight ? 'rgba(15,23,42,0.05)' : 'rgba(255,255,255,0.038)' },
                horzLines: { color: isLight ? 'rgba(15,23,42,0.05)' : 'rgba(255,255,255,0.038)' },
            },
            crosshair: {
                vertLine: { color: isLight ? '#94a3b8' : isBlack ? '#71717a' : '#475569' },
                horzLine: { color: isLight ? '#94a3b8' : isBlack ? '#71717a' : '#475569' },
            },
            rightPriceScale: {
                borderColor: isLight ? 'rgba(15,23,42,0.10)' : isBlack ? 'rgba(255,255,255,0.10)' : 'rgba(255,255,255,0.08)',
            },
            timeScale: {
                borderColor: isLight ? 'rgba(15,23,42,0.10)' : isBlack ? 'rgba(255,255,255,0.10)' : 'rgba(255,255,255,0.08)',
            },
        });
    }, [theme]);

    // O(1) incremental bar updates on live 1s ticks; full setData() only on dataset/key change
    useEffect(() => {
        if (!candleSeriesRef.current || !volumeSeriesRef.current) return;

        if (chartCandles.length === 0) {
            if (renderedSeriesMetaRef.current.count > 0) {
                candleSeriesRef.current.setData([]);
                lineSeriesRef.current?.setData([]);
                areaSeriesRef.current?.setData([]);
                volumeSeriesRef.current.setData([]);
                renderedSeriesMetaRef.current = { key: '', count: 0, lastTs: 0 };
            }
            return;
        }

        const last = chartCandles[chartCandles.length - 1];
        const prev = renderedSeriesMetaRef.current;
        const isIncrementalTick =
            prev.key === historyKey &&
            prev.count > 0 &&
            (chartCandles.length === prev.count || chartCandles.length === prev.count + 1) &&
            last.timestamp >= prev.lastTs;

        if (isIncrementalTick) {
            const pushBar = (bar) => {
                candleSeriesRef.current.update({
                    time: bar.timestamp,
                    open: bar.open,
                    high: bar.high,
                    low: bar.low,
                    close: bar.close,
                });
                lineSeriesRef.current?.update({ time: bar.timestamp, value: bar.close });
                areaSeriesRef.current?.update({ time: bar.timestamp, value: bar.close });
                volumeSeriesRef.current.update({
                    time: bar.timestamp,
                    value: bar.volume || 0,
                    color: bar.close >= bar.open ? 'rgba(16, 185, 129, 0.25)' : 'rgba(244, 63, 94, 0.25)',
                });
            };
            // A delta frame can deliver both the final close of the prior forming
            // candle and the opening tick of the next one. Finalize the prior bar first.
            if (chartCandles.length === prev.count + 1) {
                const finalized = chartCandles[chartCandles.length - 2];
                if (finalized && finalized.timestamp === prev.lastTs) {
                    pushBar(finalized);
                }
            }
            pushBar(last);
            renderedSeriesMetaRef.current = {
                key: historyKey,
                count: chartCandles.length,
                lastTs: last.timestamp,
            };
            return;
        }

        const candleData = chartCandles.map((c) => ({
            time: c.timestamp,
            open: c.open,
            high: c.high,
            low: c.low,
            close: c.close,
        }));

        const closeLineData = chartCandles.map((c) => ({
            time: c.timestamp,
            value: c.close,
        }));

        const volumeData = chartCandles.map((c) => ({
            time: c.timestamp,
            value: c.volume || 0,
            color: c.close >= c.open ? 'rgba(16, 185, 129, 0.25)' : 'rgba(244, 63, 94, 0.25)',
        }));

        candleSeriesRef.current.setData(candleData);
        lineSeriesRef.current?.setData(closeLineData);
        areaSeriesRef.current?.setData(closeLineData);
        volumeSeriesRef.current.setData(volumeData);
        renderedSeriesMetaRef.current = {
            key: historyKey,
            count: chartCandles.length,
            lastTs: last.timestamp,
        };
        chartRef.current?.timeScale().fitContent();
    }, [chartCandles, historyKey]);

    const autoFibDrawing = useMemo(
        () => (autoFibEnabled ? computeAutoFibDrawing(chartCandles) : null),
        [autoFibEnabled, chartCandles]
    );

    // Sync drawing primitive state whenever drawings, theme, candles, or visibility change
    useEffect(() => {
        drawingPrimitiveRef.current?.updateState({
            drawings,
            autoFib: autoFibDrawing,
            selectedId: selectedDrawingId,
            hidden: drawingsHidden,
            theme,
            candles: chartCandles,
            intervalSec: TF_SECONDS[viewTimeframe] || 900,
        });
    }, [drawings, autoFibDrawing, selectedDrawingId, drawingsHidden, theme, chartCandles, viewTimeframe]);

    const finalizeDrawing = (newDrawing) => {
        setDrawings((prev) => [...prev, newDrawing]);
        draftDrawingRef.current = null;
        setDraftAnchorCount(0);
        drawingPrimitiveRef.current?.updateState({ draft: null });
        setSelectedDrawingId(newDrawing.id);
        if (!stayInMode && newDrawing.type !== 'measure') {
            setActiveTool('cursor');
        }
    };

    const getCanvasCoords = (e) => {
        const rect = chartContainerRef.current?.getBoundingClientRect();
        if (!rect) return null;
        return { x: e.clientX - rect.left, y: e.clientY - rect.top };
    };

    const handleCanvasMouseDown = (e) => {
        if (e.button !== 0 || !chartRef.current || !candleSeriesRef.current) return;
        const pos = getCanvasCoords(e);
        if (!pos) return;
        const intervalSec = TF_SECONDS[viewTimeframe] || 900;

        // 1. Cursor / Select & Drag Mode
        if (activeTool === 'cursor') {
            if (drawingsHidden) return;
            const hit = hitTestDrawings(
                pos.x,
                pos.y,
                drawings,
                chartRef.current,
                candleSeriesRef.current,
                chartCandles,
                intervalSec
            );
            if (!hit) {
                setSelectedDrawingId(null);
                return;
            }
            setSelectedDrawingId(hit.id);
            if (drawingsLocked) return;

            const startPt = screenToPoint(
                pos.x,
                pos.y,
                chartRef.current,
                candleSeriesRef.current,
                chartCandles,
                intervalSec,
                false
            );
            const target = drawings.find((d) => d.id === hit.id);
            if (target && startPt) {
                dragStateRef.current = {
                    id: hit.id,
                    handleIndex: hit.handleIndex,
                    startPt,
                    origPoints: target.points.map((p) => ({ ...p })),
                };
                chartRef.current.applyOptions({ handleScroll: false });
            }
            return;
        }

        // 2. Active Drawing Tool Mode
        const pt = screenToPoint(
            pos.x,
            pos.y,
            chartRef.current,
            candleSeriesRef.current,
            chartCandles,
            intervalSec,
            magnetEnabled
        );
        if (!pt) return;

        // Text Note -> open inline input at click coordinates
        if (activeTool === 'text') {
            setTextPrompt({ x: pos.x, y: pos.y, point: pt, value: '' });
            return;
        }

        // Freehand Brush -> drag to draw
        if (activeTool === 'brush') {
            const draft = {
                id: `d_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
                type: 'brush',
                points: [pt],
            };
            draftDrawingRef.current = draft;
            setDraftAnchorCount(1);
            chartRef.current.applyOptions({ handleScroll: false });
            drawingPrimitiveRef.current?.updateState({ draft });
            return;
        }

        const needed = TOOL_REQUIRED_POINTS[activeTool] || 2;

        // 1-point tools (hline, vline)
        if (needed === 1) {
            finalizeDrawing({
                id: `d_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
                type: activeTool,
                points: [pt],
            });
            return;
        }

        // Multi-point tools (2-point & 3-point: Fib Retracement, Fib Extension, Channel, Trendline, R:R, etc.)
        const current = draftDrawingRef.current;
        if (!current || current.type !== activeTool) {
            const draft = {
                id: `d_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
                type: activeTool,
                anchors: [pt],
                points: [pt, pt],
            };
            draftDrawingRef.current = draft;
            setDraftAnchorCount(1);
            drawingPrimitiveRef.current?.updateState({ draft });
        } else {
            const nextAnchors = [...current.anchors, pt];
            if (nextAnchors.length >= needed) {
                let finalPoints = nextAnchors;
                // Initialize 3rd SL handle on Long/Short Risk-Reward tools (2:1 default R:R, draggable)
                if (activeTool === 'long_pos' || activeTool === 'short_pos') {
                    const [entryPt, tpPt] = nextAnchors;
                    const isLong = activeTool === 'long_pos';
                    const dist = Math.max(Math.abs(tpPt.price - entryPt.price), entryPt.price * 0.005);
                    const normalizedTp = {
                        time: tpPt.time,
                        price: isLong ? entryPt.price + dist : entryPt.price - dist,
                    };
                    const slPt = {
                        time: tpPt.time,
                        price: isLong ? entryPt.price - dist * 0.5 : entryPt.price + dist * 0.5,
                    };
                    finalPoints = [entryPt, normalizedTp, slPt];
                }
                finalizeDrawing({
                    id: current.id,
                    type: activeTool,
                    points: finalPoints,
                });
            } else {
                const updated = {
                    ...current,
                    anchors: nextAnchors,
                    points: [...nextAnchors, pt],
                };
                draftDrawingRef.current = updated;
                setDraftAnchorCount(nextAnchors.length);
                drawingPrimitiveRef.current?.updateState({ draft: updated });
            }
        }
    };

    const handleCanvasMouseMove = (e) => {
        if (!chartRef.current || !candleSeriesRef.current) return;
        const pos = getCanvasCoords(e);
        if (!pos) return;
        const intervalSec = TF_SECONDS[viewTimeframe] || 900;

        // Dragging an existing drawing handle or body
        if (dragStateRef.current) {
            const drag = dragStateRef.current;
            const curPt = screenToPoint(
                pos.x,
                pos.y,
                chartRef.current,
                candleSeriesRef.current,
                chartCandles,
                intervalSec,
                drag.handleIndex >= 0 ? magnetEnabled : false
            );
            if (!curPt) return;

            setDrawings((prev) =>
                prev.map((d) => {
                    if (d.id !== drag.id) return d;
                    if (drag.handleIndex >= 0) {
                        const nextPts = d.points.map((p, idx) => (idx === drag.handleIndex ? curPt : p));
                        return { ...d, points: nextPts };
                    }
                    const dt = curPt.time - drag.startPt.time;
                    const dp = curPt.price - drag.startPt.price;
                    return {
                        ...d,
                        points: drag.origPoints.map((p) => ({ time: p.time + dt, price: p.price + dp })),
                    };
                })
            );
            return;
        }

        // Live preview while drawing
        const draft = draftDrawingRef.current;
        if (!draft) return;

        const curPt = screenToPoint(
            pos.x,
            pos.y,
            chartRef.current,
            candleSeriesRef.current,
            chartCandles,
            intervalSec,
            draft.type === 'brush' ? false : magnetEnabled
        );
        if (!curPt) return;

        if (draft.type === 'brush') {
            const lastPt = draft.points[draft.points.length - 1];
            if (lastPt.time !== curPt.time || Math.abs(lastPt.price - curPt.price) > curPt.price * 0.0002) {
                draft.points = [...draft.points, curPt];
                drawingPrimitiveRef.current?.updateState({ draft: { ...draft } });
            }
            return;
        }

        const preview = { ...draft, points: [...draft.anchors, curPt] };
        draftDrawingRef.current = preview;
        drawingPrimitiveRef.current?.updateState({ draft: preview });
    };

    const handleCanvasMouseUp = () => {
        if (dragStateRef.current) {
            dragStateRef.current = null;
            chartRef.current?.applyOptions({ handleScroll: true });
        }
        if (draftDrawingRef.current?.type === 'brush') {
            const finished = draftDrawingRef.current;
            chartRef.current?.applyOptions({ handleScroll: true });
            if (finished.points.length >= 2) {
                finalizeDrawing({ id: finished.id, type: 'brush', points: finished.points });
            } else {
                draftDrawingRef.current = null;
                setDraftAnchorCount(0);
                drawingPrimitiveRef.current?.updateState({ draft: null });
            }
        }
    };

    // Fit content cleanly when forecast cone appears
    useEffect(() => {
        if (!chartRef.current || !forecastData) return;
        chartRef.current.timeScale().fitContent();
    }, [forecastData]);

    // Toggle series visibility based on chartType
    useEffect(() => {
        if (!candleSeriesRef.current || !lineSeriesRef.current || !areaSeriesRef.current) return;
        candleSeriesRef.current.applyOptions({ visible: chartType === 'candlestick' });
        lineSeriesRef.current.applyOptions({ visible: chartType === 'line' });
        areaSeriesRef.current.applyOptions({ visible: chartType === 'area' });
    }, [chartType]);

    // Overlays & Lower Oscillator
    useEffect(() => {
        const chart = chartRef.current;
        if (!chart) return;

        Object.values(indicatorSeriesRef.current).forEach((s) => {
            try {
                chart.removeSeries(s);
            } catch {
                // ignore
            }
        });
        indicatorSeriesRef.current = {};

        if (chartCandles.length === 0) return;

        const makeSeriesData = (key) =>
            chartCandles
                .map((c) => ({ time: c.timestamp, value: Number(c?.[key]) }))
                .filter((d) => Number.isFinite(d.value) && d.value !== 0);

        const nextSeries = {};

        OVERLAY_CATALOG.forEach((overlay) => {
            if (!activeOverlays.includes(overlay.id)) return;
            overlay.keys.forEach(([key, color, lineWidth, lineStyle]) => {
                const lineData = makeSeriesData(key);
                if (lineData.length === 0) return;
                const s = chart.addSeries(LineSeries, {
                    color,
                    lineWidth,
                    lineStyle,
                    priceLineVisible: false,
                    lastValueVisible: false,
                });
                s.setData(lineData);
                nextSeries[`${overlay.id}_${key}`] = s;
            });
        });

        if (selectedIndicator === 'rsi') {
            const rsiData = makeSeriesData('rsi');
            if (rsiData.length > 0) {
                const s = chart.addSeries(LineSeries, {
                    color: '#f472b6',
                    lineWidth: 1.5,
                    priceScaleId: 'rsi',
                    priceLineVisible: false,
                    title: 'RSI',
                });
                chart.priceScale('rsi').applyOptions({
                    scaleMargins: { top: 0.78, bottom: 0.02 },
                });
                s.setData(rsiData);
                nextSeries.rsi = s;
            }
        } else if (selectedIndicator === 'macd') {
            const macdData = makeSeriesData('macd');
            const sigData = makeSeriesData('macd_signal');
            if (macdData.length > 0) {
                const s1 = chart.addSeries(LineSeries, {
                    color: '#3b82f6',
                    lineWidth: 1.5,
                    priceScaleId: 'macd',
                    priceLineVisible: false,
                    title: 'MACD',
                });
                const s2 = chart.addSeries(LineSeries, {
                    color: '#f59e0b',
                    lineWidth: 1.5,
                    priceScaleId: 'macd',
                    priceLineVisible: false,
                    title: 'Sig',
                });
                chart.priceScale('macd').applyOptions({
                    scaleMargins: { top: 0.78, bottom: 0.02 },
                });
                s1.setData(macdData);
                if (sigData.length > 0) s2.setData(sigData);
                nextSeries.macd = s1;
                nextSeries.macd_sig = s2;
            }
        } else if (selectedIndicator === 'squeeze') {
            const sqData = chartCandles
                .filter((c) => Number.isFinite(Number(c?.squeeze_momentum)))
                .map((c) => {
                    const val = Number(c.squeeze_momentum);
                    const sqOn = Boolean(c.squeeze_on);
                    const color = val >= 0
                        ? (sqOn ? 'rgba(16, 185, 129, 0.95)' : 'rgba(16, 185, 129, 0.45)')
                        : (sqOn ? 'rgba(244, 63, 94, 0.95)' : 'rgba(244, 63, 94, 0.45)');
                    return { time: c.timestamp, value: val, color };
                });
            if (sqData.length > 0) {
                const s = chart.addSeries(HistogramSeries, {
                    priceScaleId: 'squeeze',
                    priceLineVisible: false,
                    title: 'Squeeze',
                });
                chart.priceScale('squeeze').applyOptions({
                    scaleMargins: { top: 0.78, bottom: 0.02 },
                });
                s.setData(sqData);
                nextSeries.squeeze = s;
            }
        }

        indicatorSeriesRef.current = nextSeries;
    }, [activeOverlays, selectedIndicator, matchedHistory, historyKey]);

    // AI Probabilistic Forecast Cone (q10 / q50 / q90) anchored at latest candle
    useEffect(() => {
        const chart = chartRef.current;
        if (!chart) return;

        Object.values(forecastSeriesRef.current).forEach((s) => {
            try {
                chart.removeSeries(s);
            } catch {
                // ignore
            }
        });
        forecastSeriesRef.current = {};

        if (!forecastData || !Array.isArray(forecastData.timestamps) || forecastData.timestamps.length === 0) {
            return;
        }

        const anchorTs = latestCandle?.timestamp;
        const anchorClose = latestCandle?.close || forecastData.last_price;
        const stepSec = TF_SECONDS[viewTimeframe] || 900;

        // Re-anchor future timestamps strictly after the latest displayed candle
        const baseTs = anchorTs || (forecastData.timestamps[0] - stepSec);
        const buildCone = (arr) => {
            const pts = [];
            if (anchorTs && anchorClose > 0) {
                pts.push({ time: anchorTs, value: Number(anchorClose) });
            }
            arr.forEach((val, idx) => {
                pts.push({ time: baseTs + stepSec * (idx + 1), value: Number(val) });
            });
            return pts;
        };

        const sQ90 = chart.addSeries(LineSeries, {
            color: '#10b981',
            lineWidth: 1.5,
            lineStyle: 2,
            priceLineVisible: false,
            lastValueVisible: true,
            title: 'AI q90',
        });
        const sQ50 = chart.addSeries(LineSeries, {
            color: '#8b5cf6',
            lineWidth: 2,
            lineStyle: 0,
            priceLineVisible: false,
            lastValueVisible: true,
            title: 'AI q50',
        });
        const sQ10 = chart.addSeries(LineSeries, {
            color: '#f43f5e',
            lineWidth: 1.5,
            lineStyle: 2,
            priceLineVisible: false,
            lastValueVisible: true,
            title: 'AI q10',
        });

        sQ90.setData(buildCone(forecastData.q90 || []));
        sQ50.setData(buildCone(forecastData.q50 || []));
        sQ10.setData(buildCone(forecastData.q10 || []));

        forecastSeriesRef.current = { q90: sQ90, q50: sQ50, q10: sQ10 };
    }, [forecastData, latestCandle?.timestamp, viewTimeframe]);

    // Position Entry / SL / TP Price Lines
    useEffect(() => {
        const series = candleSeriesRef.current;
        if (!series) return;

        positionLinesRef.current.forEach((line) => {
            try {
                series.removePriceLine(line);
            } catch {
                // ignore
            }
        });
        positionLinesRef.current = [];

        const positions = activeCoinData?.positions || [];
        positions.forEach((pos) => {
            if (pos.entry_price > 0) {
                positionLinesRef.current.push(
                    series.createPriceLine({
                        price: pos.entry_price,
                        color: pos.side === 'LONG' ? '#10b981' : '#f43f5e',
                        lineWidth: 1.5,
                        lineStyle: 0,
                        axisLabelVisible: true,
                        title: `${pos.side} ENTRY`,
                    })
                );
            }
            if (pos.take_profit > 0) {
                positionLinesRef.current.push(
                    series.createPriceLine({
                        price: pos.take_profit,
                        color: '#10b981',
                        lineWidth: 1,
                        lineStyle: 2,
                        axisLabelVisible: true,
                        title: 'TP',
                    })
                );
            }
            if (pos.stop_loss > 0) {
                positionLinesRef.current.push(
                    series.createPriceLine({
                        price: pos.stop_loss,
                        color: '#f43f5e',
                        lineWidth: 1,
                        lineStyle: 2,
                        axisLabelVisible: true,
                        title: 'SL',
                    })
                );
            }
        });
    }, [activeCoinData?.positions]);

    const applyCustomDays = (e) => {
        e.preventDefault();
        const parsed = Number(customDaysInput);
        if (Number.isFinite(parsed) && parsed >= 1) {
            dispatch(setLookbackDays(parsed));
        }
    };

    return (
        <div className="surface-panel h-full flex flex-col overflow-hidden">
            {/* Compact Single-Row Chart Header */}
            <div
                className="flex items-center justify-between gap-2 px-3 py-2 flex-wrap"
                style={{ borderBottom: '1px solid var(--border-subtle)' }}
            >
                {/* Left: Instrument Price & Signal */}
                <div className="flex items-center gap-2.5 min-w-0 flex-wrap">
                    <div className="flex items-baseline gap-2">
                        <span className="text-sm font-bold tracking-tight" style={{ color: 'var(--text-primary)' }}>
                            {activeSymbol}
                        </span>
                        <span className="text-lg font-mono font-bold" style={{ color: 'var(--text-primary)' }}>
                            {formatPrice(activeCoinData?.price)}
                        </span>
                        <span
                            className={`text-xs font-mono font-semibold ${
                                changePct >= 0 ? 'price-up' : 'price-down'
                            }`}
                        >
                            {formatPct(changePct)}
                        </span>
                    </div>

                    <div className="flex items-center gap-1.5">
                        <Badge
                            type={
                                direction === 'BUY'
                                    ? 'success'
                                    : direction === 'SELL'
                                        ? 'danger'
                                        : 'neutral'
                            }
                        >
                            {direction} {(confidence * 100).toFixed(0)}%
                        </Badge>
                        {regime && regime !== 'warmup' && (
                            <span
                                className="hidden sm:inline-flex pill pill-neutral"
                                title="Detected market regime"
                            >
                                {String(regime).replace(/_/g, ' ')}
                            </span>
                        )}
                    </div>
                </div>

                {/* Right: Timeframe, Lookback Days, Chart Style, AI Forecast, Overlays, Oscillator */}
                <div className="flex items-center gap-2 flex-wrap">
                    <TimeframeSelector />

                    {/* Configurable Lookback Days Presets + Custom X Days */}
                    <div className="flex items-center gap-1">
                        <div className="segmented-control">
                            {LOOKBACK_PRESETS.map((p) => (
                                <button
                                    key={p.days}
                                    onClick={() => dispatch(setLookbackDays(p.days))}
                                    className={`segmented-btn font-mono text-[10px] px-1.5 py-0.5 ${
                                        lookbackDays === p.days ? 'active' : ''
                                    }`}
                                    title={`Load last ${p.days} day(s)`}
                                >
                                    {p.label}
                                </button>
                            ))}
                        </div>
                        <form onSubmit={applyCustomDays} className="hidden xl:flex items-center gap-1" title="Custom lookback days (1-365)">
                            <Calendar className="w-3 h-3" style={{ color: 'var(--text-muted)' }} />
                            <input
                                type="number"
                                min={1}
                                max={365}
                                value={customDaysInput}
                                onChange={(e) => setCustomDaysInput(e.target.value)}
                                onBlur={applyCustomDays}
                                className="terminal-input w-12 h-6 px-1.5 py-0 text-[11px] font-mono text-center"
                                aria-label="Custom lookback days"
                            />
                            <span className="text-[10px]" style={{ color: 'var(--text-muted)' }}>d</span>
                        </form>
                    </div>

                    <div className="segmented-control">
                        <button
                            onClick={() => dispatch(setChartType('candlestick'))}
                            className={`segmented-btn px-2 py-0.5 ${chartType === 'candlestick' ? 'active' : ''}`}
                            title="Candlestick"
                        >
                            <CandlestickChart className="w-3.5 h-3.5" />
                        </button>
                        <button
                            onClick={() => dispatch(setChartType('area'))}
                            className={`segmented-btn px-2 py-0.5 ${chartType === 'area' ? 'active' : ''}`}
                            title="Area"
                        >
                            <TrendingUp className="w-3.5 h-3.5" />
                        </button>
                        <button
                            onClick={() => dispatch(setChartType('line'))}
                            className={`segmented-btn px-2 py-0.5 ${chartType === 'line' ? 'active' : ''}`}
                            title="Line"
                        >
                            <Activity className="w-3.5 h-3.5" />
                        </button>
                    </div>

                    {/* AI Forecast Popover (Chronos-3 + TimesFM 2.5 — 4 GB VRAM Safe) */}
                    <div className="relative" ref={forecastMenuRef}>
                        <button
                            onClick={() => setForecastOpen((v) => !v)}
                            className="flex items-center gap-1.5 px-2.5 h-7 rounded-md text-xs font-medium transition-colors"
                            style={{
                                background: forecastData ? 'rgba(139, 92, 246, 0.16)' : (forecastOpen ? 'var(--bg-elevated)' : 'var(--bg-tertiary)'),
                                border: `1px solid ${forecastData ? '#8b5cf6' : 'var(--border-subtle)'}`,
                                color: forecastData ? '#8b5cf6' : 'var(--text-primary)',
                            }}
                            title="Run Chronos-3 / TimesFM probabilistic forecast cone"
                        >
                            {forecastLoading ? (
                                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                            ) : (
                                <Sparkles className="w-3.5 h-3.5" />
                            )}
                            <span>AI Forecast</span>
                        </button>

                        {forecastOpen && (
                            <div
                                className="absolute right-0 top-full mt-1.5 w-80 rounded-lg p-3 z-40 space-y-2.5"
                                style={{
                                    background: 'var(--bg-secondary)',
                                    border: '1px solid var(--border-strong)',
                                    boxShadow: 'var(--shadow-lg)',
                                }}
                            >
                                <div className="flex items-center justify-between">
                                    <span className="text-[11px] font-semibold uppercase tracking-wider" style={{ color: 'var(--text-primary)' }}>
                                        Foundation Forecast Cone
                                    </span>
                                    <span
                                        className="text-[10px] font-mono px-1.5 py-0.5 rounded"
                                        style={{ background: 'var(--bg-tertiary)', color: 'var(--text-muted)' }}
                                    >
                                        {hwInfo
                                            ? `${hwInfo.device.toUpperCase()}${hwInfo.vram_gb ? ` · ${hwInfo.vram_gb}GB` : ''}`
                                            : 'Auto GPU'}
                                    </span>
                                </div>

                                <div className="space-y-1.5 text-xs">
                                    <label className="block text-[10px] font-medium" style={{ color: 'var(--text-muted)' }}>
                                        Foundation Model Family
                                    </label>
                                    <select
                                        value={forecastModel}
                                        onChange={(e) => setForecastModel(e.target.value)}
                                        className="terminal-select w-full h-8 px-2 text-xs"
                                    >
                                        <option value="chronos3">Amazon Chronos-3 (Base 473M + Text)</option>
                                        <option value="timesfm">Google TimesFM 3.0 (330M PyTorch)</option>
                                        <option value="ensemble">Ensemble (Chronos-3 + TimesFM 3.0 · 4GB Safe)</option>
                                    </select>
                                </div>

                                <div className="grid grid-cols-2 gap-2">
                                    {forecastModel !== 'timesfm' ? (
                                        <div>
                                            <label className="block text-[10px] mb-1" style={{ color: 'var(--text-muted)' }}>
                                                Chronos-3 Size
                                            </label>
                                            <select
                                                value={chronosSize}
                                                onChange={(e) => setChronosSize(e.target.value)}
                                                className="terminal-select w-full h-7 px-1.5 text-[11px]"
                                            >
                                                <option value="auto">Auto ({hwInfo?.recommended_chronos_size || 'base'})</option>
                                                <option value="base">Base (473M · 947MB)</option>
                                                <option value="small">Small (156M · 311MB)</option>
                                                <option value="mini">Mini (46M · 93MB)</option>
                                                <option value="tiny">Tiny (25M · 50MB)</option>
                                            </select>
                                        </div>
                                    ) : (
                                        <div>
                                            <label className="block text-[10px] mb-1" style={{ color: 'var(--text-muted)' }}>
                                                TimesFM Model
                                            </label>
                                            <select
                                                value={timesfmVersion}
                                                onChange={(e) => setTimesfmVersion(e.target.value)}
                                                className="terminal-select w-full h-7 px-1.5 text-[11px]"
                                            >
                                                <option value="3.0">TimesFM 3.0 (330M)</option>
                                            </select>
                                        </div>
                                    )}

                                    <div>
                                        <label className="block text-[10px] mb-1" style={{ color: 'var(--text-muted)' }}>
                                            Horizon (Bars)
                                        </label>
                                        <select
                                            value={forecastHorizon}
                                            onChange={(e) => setForecastHorizon(Number(e.target.value))}
                                            className="terminal-select w-full h-7 px-1.5 text-[11px]"
                                        >
                                            <option value={12}>12 bars</option>
                                            <option value={24}>24 bars</option>
                                            <option value={48}>48 bars</option>
                                        </select>
                                    </div>
                                </div>

                                <div>
                                    <label className="block text-[10px] mb-1" style={{ color: 'var(--text-muted)' }}>
                                        Event / Macro Steering Note (Chronos-3)
                                    </label>
                                    <input
                                        type="text"
                                        value={contextNote}
                                        onChange={(e) => setContextNote(e.target.value)}
                                        placeholder="e.g. FOMC rate decision tomorrow, high volatility"
                                        className="terminal-input w-full py-1.5 px-2 text-[11px]"
                                    />
                                </div>

                                {forecastError && (
                                    <div className="text-[11px] price-down">{forecastError}</div>
                                )}

                                <div className="flex items-center gap-2 pt-1">
                                    <button
                                        onClick={runAiForecast}
                                        disabled={forecastLoading}
                                        className="btn btn-primary flex-1 py-1.5 text-xs"
                                    >
                                        {forecastLoading ? (
                                            <Loader2 className="w-3.5 h-3.5 animate-spin" />
                                        ) : (
                                            <Sparkles className="w-3.5 h-3.5" />
                                        )}
                                        Project {forecastHorizon} Bars
                                    </button>
                                    {forecastData && (
                                        <button
                                            onClick={() => {
                                                setForecastData(null);
                                                setForecastOpen(false);
                                            }}
                                            className="btn btn-ghost py-1.5 px-2.5 text-xs"
                                        >
                                            Clear
                                        </button>
                                    )}
                                </div>

                                {hwInfo && !hwInfo.chronos_installed && !hwInfo.timesfm_installed && (
                                    <div className="text-[10px] leading-snug" style={{ color: 'var(--text-muted)' }}>
                                        Runs statistical quantile fallback until GPU packages are installed locally via{' '}
                                        <span className="font-mono">pip install -r requirements-gpu.txt</span>.
                                    </div>
                                )}
                            </div>
                        )}
                    </div>

                    {/* Clean Indicators Popover */}
                    <div className="relative" ref={overlaysMenuRef}>
                        <button
                            onClick={() => setOverlaysOpen((v) => !v)}
                            className="flex items-center gap-1.5 px-2.5 h-7 rounded-md text-xs font-medium transition-colors"
                            style={{
                                background: overlaysOpen ? 'var(--bg-elevated)' : 'var(--bg-tertiary)',
                                border: '1px solid var(--border-subtle)',
                                color: activeOverlays.length > 0 ? 'var(--text-primary)' : 'var(--text-secondary)',
                            }}
                        >
                            <SlidersHorizontal className="w-3.5 h-3.5" />
                            <span>Overlays</span>
                            {activeOverlays.length > 0 && (
                                <span
                                    className="px-1 rounded text-[10px] font-mono font-bold"
                                    style={{ background: 'var(--bg-active)', color: 'var(--accent-primary)' }}
                                >
                                    {activeOverlays.length}
                                </span>
                            )}
                        </button>

                        {overlaysOpen && (
                            <div
                                className="absolute right-0 top-full mt-1.5 w-64 rounded-lg p-1.5 z-40 max-h-80 overflow-y-auto"
                                style={{
                                    background: 'var(--bg-secondary)',
                                    border: '1px solid var(--border-strong)',
                                    boxShadow: 'var(--shadow-lg)',
                                }}
                            >
                                <div className="flex items-center justify-between px-2 py-1 mb-1">
                                    <span className="text-[10px] font-semibold uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
                                        Nautilus + Causal SMC / VP
                                    </span>
                                    {activeOverlays.length > 0 && (
                                        <button
                                            onClick={() => setActiveOverlays([])}
                                            className="text-[10px] hover:underline"
                                            style={{ color: 'var(--accent-primary)' }}
                                        >
                                            Clear
                                        </button>
                                    )}
                                </div>
                                {OVERLAY_CATALOG.map((ov) => {
                                    const on = activeOverlays.includes(ov.id);
                                    return (
                                        <button
                                            key={ov.id}
                                            onClick={() => toggleOverlay(ov.id)}
                                            className="w-full flex items-center justify-between px-2 py-1.5 rounded text-xs hover:bg-white/5 transition-colors"
                                        >
                                            <span className="flex items-center gap-2">
                                                <span
                                                    className="w-2 h-2 rounded-full"
                                                    style={{ background: ov.color }}
                                                />
                                                <span style={{ color: on ? 'var(--text-primary)' : 'var(--text-secondary)' }}>
                                                    {ov.label}
                                                </span>
                                            </span>
                                            {on && <Check className="w-3.5 h-3.5" style={{ color: 'var(--accent-primary)' }} />}
                                        </button>
                                    );
                                })}
                            </div>
                        )}
                    </div>

                    {/* Lower Oscillator Selector */}
                    <select
                        value={selectedIndicator}
                        onChange={(e) => dispatch(setSelectedIndicator(e.target.value))}
                        className="terminal-select h-7 py-0 px-2 text-xs"
                        aria-label="Oscillator pane"
                    >
                        <option value="none">Oscillator: Off</option>
                        <option value="rsi">RSI (14)</option>
                        <option value="macd">MACD (12,26,9)</option>
                        <option value="squeeze">Squeeze Mom (BB/KC)</option>
                    </select>
                </div>
            </div>

            {/* Chart Workspace: Left Drawing Rail + Full-Bleed Canvas */}
            <div className="flex flex-1 min-h-0 w-full overflow-hidden">
                <DrawingToolbar
                    activeTool={activeTool}
                    onSelectTool={(t) => {
                        draftDrawingRef.current = null;
                        setDraftAnchorCount(0);
                        setTextPrompt(null);
                        drawingPrimitiveRef.current?.updateState({ draft: null });
                        setActiveTool(t);
                    }}
                    autoFibEnabled={autoFibEnabled}
                    onToggleAutoFib={() => setAutoFibEnabled((v) => !v)}
                    magnetEnabled={magnetEnabled}
                    onToggleMagnet={() => setMagnetEnabled((v) => !v)}
                    stayInMode={stayInMode}
                    onToggleStayInMode={() => setStayInMode((v) => !v)}
                    locked={drawingsLocked}
                    onToggleLocked={() => setDrawingsLocked((v) => !v)}
                    hidden={drawingsHidden}
                    onToggleHidden={() => setDrawingsHidden((v) => !v)}
                    hasSelection={Boolean(selectedDrawingId)}
                    drawingCount={drawings.length}
                    onDeleteSelected={() => {
                        if (!selectedDrawingId || drawingsLocked) return;
                        setDrawings((prev) => prev.filter((d) => d.id !== selectedDrawingId));
                        setSelectedDrawingId(null);
                    }}
                    onClearAll={() => {
                        if (drawingsLocked) return;
                        setDrawings([]);
                        setSelectedDrawingId(null);
                        setAutoFibEnabled(false);
                    }}
                />

                <div
                    className="relative flex-1 min-h-0 min-w-0 overflow-hidden"
                    style={{ cursor: activeTool === 'cursor' ? 'default' : 'crosshair' }}
                    onMouseDown={handleCanvasMouseDown}
                    onMouseMove={handleCanvasMouseMove}
                    onMouseUp={handleCanvasMouseUp}
                    onMouseLeave={handleCanvasMouseUp}
                >
                    {/* Active Tool Hint Pill */}
                    {activeTool !== 'cursor' && (
                        <div
                            className="absolute top-2 right-16 z-20 pointer-events-none flex items-center gap-1.5 text-[10px] font-mono px-2 py-1 rounded"
                            style={{
                                background: 'var(--bg-secondary)',
                                border: '1px solid var(--border-strong)',
                                color: 'var(--text-primary)',
                            }}
                        >
                            <span className="uppercase font-semibold">{activeTool.replace(/_/g, ' ')}</span>
                            <span style={{ color: 'var(--text-muted)' }}>
                                {activeTool === 'brush'
                                    ? '· Drag to draw'
                                    : activeTool === 'text'
                                        ? '· Click to place note'
                                        : `· Point ${draftAnchorCount + 1}/${TOOL_REQUIRED_POINTS[activeTool] || 2}`}
                            </span>
                            {magnetEnabled && <span style={{ color: '#f59e0b' }}>· MAGNET</span>}
                        </div>
                    )}

                    {/* Inline Text Annotation Input */}
                    {textPrompt && (
                        <div
                            className="absolute z-30 flex items-center gap-1 p-1.5 rounded-lg"
                            style={{
                                left: Math.max(8, Math.min(textPrompt.x, 380)),
                                top: Math.max(8, textPrompt.y - 36),
                                background: 'var(--bg-secondary)',
                                border: '1px solid var(--border-strong)',
                                boxShadow: 'var(--shadow-lg)',
                            }}
                            onMouseDown={(e) => e.stopPropagation()}
                        >
                            <input
                                type="text"
                                autoFocus
                                value={textPrompt.value}
                                onChange={(e) => setTextPrompt((p) => ({ ...p, value: e.target.value }))}
                                onKeyDown={(e) => {
                                    if (e.key === 'Enter' && textPrompt.value.trim()) {
                                        finalizeDrawing({
                                            id: `d_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
                                            type: 'text',
                                            points: [textPrompt.point],
                                            text: textPrompt.value.trim(),
                                        });
                                        setTextPrompt(null);
                                    } else if (e.key === 'Escape') {
                                        setTextPrompt(null);
                                    }
                                }}
                                placeholder="Type chart note & press Enter..."
                                className="terminal-input py-1 px-2 text-xs w-48"
                            />
                            <button
                                onClick={() => {
                                    if (textPrompt.value.trim()) {
                                        finalizeDrawing({
                                            id: `d_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
                                            type: 'text',
                                            points: [textPrompt.point],
                                            text: textPrompt.value.trim(),
                                        });
                                    }
                                    setTextPrompt(null);
                                }}
                                className="btn btn-primary py-1 px-2 text-[11px]"
                            >
                                Add
                            </button>
                        </div>
                    )}
                {displayCandle && (
                    <div
                        className="absolute top-2 left-3 z-10 pointer-events-none flex items-center gap-3 flex-wrap text-[11px] font-mono px-2 py-1 rounded"
                        style={{
                            background:
                                theme === 'light'
                                    ? 'rgba(255,255,255,0.86)'
                                    : theme === 'black'
                                        ? 'rgba(5,5,5,0.82)'
                                        : 'rgba(12,16,23,0.74)',
                            backdropFilter: 'blur(4px)',
                        }}
                    >
                        <span style={{ color: 'var(--text-muted)' }}>
                            O <span style={{ color: 'var(--text-primary)' }}>{Number(displayCandle.open).toFixed(2)}</span>
                        </span>
                        <span style={{ color: 'var(--text-muted)' }}>
                            H <span className="price-up">{Number(displayCandle.high).toFixed(2)}</span>
                        </span>
                        <span style={{ color: 'var(--text-muted)' }}>
                            L <span className="price-down">{Number(displayCandle.low).toFixed(2)}</span>
                        </span>
                        <span style={{ color: 'var(--text-muted)' }}>
                            C <span style={{ color: 'var(--text-primary)' }}>{Number(displayCandle.close).toFixed(2)}</span>
                        </span>
                        <span className="text-[10px] px-1.5 py-0.5 rounded" style={{ background: 'var(--bg-tertiary)', color: 'var(--text-muted)' }}>
                            {historyLoading ? (
                                <span className="inline-flex items-center gap-1">
                                    <Loader2 className="w-2.5 h-2.5 animate-spin" /> Loading {lookbackDays}d...
                                </span>
                            ) : (
                                `${chartCandles.length} bars · ${lookbackDays}d (${viewTimeframe})`
                            )}
                        </span>
                        {activeOverlays.length > 0 && (
                            <span className="hidden md:inline-flex items-center gap-2 ml-1">
                                {OVERLAY_CATALOG.filter((o) => activeOverlays.includes(o.id)).slice(0, 4).map((ov) => (
                                    <span key={ov.id} className="inline-flex items-center gap-1" style={{ color: ov.color }}>
                                        <span>{ov.label}</span>
                                    </span>
                                ))}
                            </span>
                        )}
                    </div>
                )}

                {/* Compact AI Forecast Risk Telemetry Banner */}
                {forecastData && (
                    <div
                        className="absolute bottom-3 left-3 z-10 flex items-center gap-2.5 flex-wrap text-[10px] font-mono px-2.5 py-1.5 rounded-md"
                        style={{
                            background: theme === 'light' ? 'rgba(255,255,255,0.92)' : 'rgba(15,23,42,0.88)',
                            border: '1px solid rgba(139, 92, 246, 0.45)',
                            backdropFilter: 'blur(6px)',
                        }}
                    >
                        <span className="font-semibold" style={{ color: '#8b5cf6' }}>
                            {forecastData.is_fallback ? 'Fallback Cone' : forecastData.model_used}
                            {' '}({forecastData.backend_device.toUpperCase()})
                        </span>
                        <span className={forecastData.expected_return_pct >= 0 ? 'price-up' : 'price-down'}>
                            E[Ret]: {forecastData.expected_return_pct >= 0 ? '+' : ''}{forecastData.expected_return_pct}%
                        </span>
                        <span style={{ color: 'var(--text-secondary)' }}>
                            Cone: ±{(forecastData.uncertainty_pct / 2).toFixed(2)}%
                        </span>
                        <span style={{ color: 'var(--text-secondary)' }}>
                            Size: {(forecastData.suggested_position_scale * 100).toFixed(0)}%
                        </span>
                        <span className="price-down">SL {formatPrice(forecastData.suggested_sl)}</span>
                        <span className="price-up">TP {formatPrice(forecastData.suggested_tp)}</span>
                        {forecastData.text_steering_applied && (
                            <span className="px-1 rounded" style={{ background: 'rgba(139,92,246,0.18)', color: '#8b5cf6' }}>
                                Steered
                            </span>
                        )}
                        <button
                            onClick={() => setForecastData(null)}
                            className="p-0.5 rounded hover:bg-white/10"
                            style={{ color: 'var(--text-muted)' }}
                            title="Dismiss AI forecast cone"
                        >
                            <X className="w-3 h-3" />
                        </button>
                    </div>
                )}

                <div ref={chartContainerRef} className="w-full h-full" />
                </div>
            </div>
        </div>
    );
};

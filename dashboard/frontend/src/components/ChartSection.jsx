/**
 * ChartSection — TradingView Lightweight Charts Pro Canvas
 * - ResizeObserver-backed full-bleed responsive canvas
 * - Real Unix timestamps with full indicator preservation across timeframes
 * - Compact single-row toolbar + popover Indicators menu + floating OHLCV HUD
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
import { SlidersHorizontal, CandlestickChart, TrendingUp, Activity, Check } from 'lucide-react';
import { TimeframeSelector } from './TimeframeSelector';
import { Badge, formatPrice, formatPct, normalizeSignal } from './ui';
import { selectActiveCoinData, selectActiveSymbol } from '../store/tradingSlice';
import {
    selectViewTimeframe,
    selectChartType,
    selectSelectedIndicator,
    setChartType,
    setSelectedIndicator,
} from '../store/uiSlice';
import { selectTheme } from '../store/themeSlice';

const OVERLAY_CATALOG = [
    { id: 'ema_fast', label: 'EMA 9', color: '#22d3ee', keys: [['ema_fast', '#22d3ee', 1, 0]] },
    { id: 'ema_slow', label: 'EMA 21', color: '#f59e0b', keys: [['ema_slow', '#f59e0b', 1, 0]] },
    { id: 'ema_50', label: 'EMA 50', color: '#a855f7', keys: [['ema_50', '#a855f7', 2, 0]] },
    { id: 'ema_200', label: 'EMA 200', color: '#f43f5e', keys: [['ema_200', '#f43f5e', 2, 0]] },
    { id: 'vwap', label: 'VWAP', color: '#ec4899', keys: [['vwap', '#ec4899', 1, 2]] },
    { id: 'hma_20', label: 'HMA 20', color: '#10b981', keys: [['hma_20', '#10b981', 1, 0]] },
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

const TF_SECONDS = { '1m': 60, '5m': 300, '15m': 900, '1h': 3600 };

const INDICATOR_KEYS = [
    'ema_fast', 'ema_slow', 'ema_50', 'ema_200', 'hma_20', 'vwap',
    'rsi', 'macd', 'macd_signal', 'bb_upper', 'bb_middle', 'bb_lower',
    'kc_upper', 'kc_lower', 'dc_upper', 'dc_lower', 'atr',
];

const aggregateCandles = (candles, targetTimeframe) => {
    if (!candles || candles.length === 0) return [];
    const interval = TF_SECONDS[targetTimeframe] || 60;

    // Ensure timestamps exist and are sorted ascending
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
    const positionLinesRef = useRef([]);
    const overlaysMenuRef = useRef(null);

    const activeSymbol = useSelector(selectActiveSymbol);
    const activeCoinData = useSelector(selectActiveCoinData);
    const viewTimeframe = useSelector(selectViewTimeframe);
    const chartType = useSelector(selectChartType);
    const selectedIndicator = useSelector(selectSelectedIndicator);
    const theme = useSelector(selectTheme);

    const [activeOverlays, setActiveOverlays] = useState(['ema_fast', 'ema_slow', 'vwap']);
    const [overlaysOpen, setOverlaysOpen] = useState(false);
    const [hoverCandle, setHoverCandle] = useState(null);

    const toggleOverlay = (id) => {
        setActiveOverlays((prev) =>
            prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
        );
    };

    // Close overlays popover on outside click
    useEffect(() => {
        if (!overlaysOpen) return;
        const onClick = (e) => {
            if (overlaysMenuRef.current && !overlaysMenuRef.current.contains(e.target)) {
                setOverlaysOpen(false);
            }
        };
        document.addEventListener('mousedown', onClick);
        return () => document.removeEventListener('mousedown', onClick);
    }, [overlaysOpen]);

    const chartCandles = useMemo(
        () => aggregateCandles(activeCoinData.candles || [], viewTimeframe),
        [activeCoinData.candles, viewTimeframe]
    );

    const { direction, confidence, regime, changePct } = normalizeSignal(activeCoinData);
    const latestCandle = chartCandles.length > 0 ? chartCandles[chartCandles.length - 1] : null;
    const displayCandle = hoverCandle || latestCandle;

    // Initialize chart once + ResizeObserver for rock-solid responsive sizing
    useEffect(() => {
        const container = chartContainerRef.current;
        if (!container) return;

        const isLight = document.documentElement.getAttribute('data-theme') === 'light';
        const chart = createChart(container, {
            width: container.clientWidth || 600,
            height: container.clientHeight || 320,
            layout: {
                background: { type: ColorType.Solid, color: isLight ? '#ffffff' : '#0c1017' },
                textColor: isLight ? '#64748b' : '#7b879e',
                fontFamily: "'JetBrains Mono', monospace",
                fontSize: 11,
            },
            grid: {
                vertLines: { color: isLight ? 'rgba(15,23,42,0.05)' : 'rgba(255,255,255,0.04)' },
                horzLines: { color: isLight ? 'rgba(15,23,42,0.05)' : 'rgba(255,255,255,0.04)' },
            },
            crosshair: {
                mode: CrosshairMode.Normal,
                vertLine: { color: isLight ? '#94a3b8' : '#475569', width: 1, style: 2 },
                horzLine: { color: isLight ? '#94a3b8' : '#475569', width: 1, style: 2 },
            },
            rightPriceScale: {
                borderColor: isLight ? 'rgba(15,23,42,0.10)' : 'rgba(255,255,255,0.08)',
                scaleMargins: { top: 0.12, bottom: 0.18 },
            },
            timeScale: {
                borderColor: isLight ? 'rgba(15,23,42,0.10)' : 'rgba(255,255,255,0.08)',
                timeVisible: true,
                secondsVisible: false,
                barSpacing: 9,
                minBarSpacing: 3,
                rightOffset: 6,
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
        };
    }, []);

    // Live theme sync
    useEffect(() => {
        if (!chartRef.current) return;
        const isLight = theme === 'light';
        chartRef.current.applyOptions({
            layout: {
                background: { type: ColorType.Solid, color: isLight ? '#ffffff' : '#0c1017' },
                textColor: isLight ? '#64748b' : '#7b879e',
            },
            grid: {
                vertLines: { color: isLight ? 'rgba(15,23,42,0.05)' : 'rgba(255,255,255,0.04)' },
                horzLines: { color: isLight ? 'rgba(15,23,42,0.05)' : 'rgba(255,255,255,0.04)' },
            },
            rightPriceScale: {
                borderColor: isLight ? 'rgba(15,23,42,0.10)' : 'rgba(255,255,255,0.08)',
            },
            timeScale: {
                borderColor: isLight ? 'rgba(15,23,42,0.10)' : 'rgba(255,255,255,0.08)',
            },
        });
    }, [theme]);

    // Update candle, line, area & volume data
    useEffect(() => {
        if (!candleSeriesRef.current || !volumeSeriesRef.current) return;

        if (chartCandles.length === 0) {
            candleSeriesRef.current.setData([]);
            lineSeriesRef.current?.setData([]);
            areaSeriesRef.current?.setData([]);
            volumeSeriesRef.current.setData([]);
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
    }, [chartCandles]);

    // Fit/scroll cleanly when switching symbol or timeframe
    useEffect(() => {
        if (!chartRef.current || chartCandles.length === 0) return;
        chartRef.current.timeScale().scrollToRealTime();
    }, [activeSymbol, viewTimeframe]);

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
        }

        indicatorSeriesRef.current = nextSeries;
    }, [activeOverlays, selectedIndicator, chartCandles]);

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

    return (
        <div className="surface-panel h-full flex flex-col overflow-hidden">
            {/* Compact Single-Row Chart Header */}
            <div
                className="flex items-center justify-between gap-3 px-3 py-2 flex-wrap"
                style={{ borderBottom: '1px solid var(--border-subtle)' }}
            >
                {/* Left: Instrument Price & Signal */}
                <div className="flex items-center gap-3 min-w-0 flex-wrap">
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

                {/* Right: Timeframe, Chart Style, Overlays Popover, Oscillator */}
                <div className="flex items-center gap-2 flex-wrap">
                    <TimeframeSelector />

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

                    {/* Clean Indicators Popover (replaces cluttered multi-row chip wall) */}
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
                                className="absolute right-0 top-full mt-1.5 w-56 rounded-lg p-1.5 z-40"
                                style={{
                                    background: 'var(--bg-secondary)',
                                    border: '1px solid var(--border-strong)',
                                    boxShadow: 'var(--shadow-lg)',
                                }}
                            >
                                <div className="flex items-center justify-between px-2 py-1 mb-1">
                                    <span className="text-[10px] font-semibold uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
                                        Nautilus O(1) Overlays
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
                    </select>
                </div>
            </div>

            {/* Full-Bleed Chart Canvas with TradingView-style Floating OHLCV Legend */}
            <div className="relative flex-1 min-h-0 w-full overflow-hidden">
                {displayCandle && (
                    <div
                        className="absolute top-2 left-3 z-10 pointer-events-none flex items-center gap-3 flex-wrap text-[11px] font-mono px-2 py-1 rounded"
                        style={{
                            background: theme === 'light' ? 'rgba(255,255,255,0.82)' : 'rgba(12,16,23,0.72)',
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

                <div ref={chartContainerRef} className="w-full h-full" />
            </div>
        </div>
    );
};

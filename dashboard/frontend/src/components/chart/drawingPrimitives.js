/**
 * QuantiVision Native Lightweight Charts v5 Drawing Engine (ISeriesPrimitive)
 *
 * Renders all interactive technical analysis drawings directly inside the
 * chart's Retina Canvas2D pane so every anchor stays 100% synced with
 * pan, zoom, resize, and live ticks:
 * - Fibonacci Suite: Retracement (with Golden Pocket), Trend-Based Extension,
 *   Fib Time Zones, and 1-click Auto-Fib
 * - Lines: Trendline, Ray, Extended Line, Horizontal S/R Line, Vertical Line
 * - Shapes & Zones: Parallel Channel, Supply/Demand Zone Rectangle
 * - Trade Planning: Long / Short Risk-Reward Position boxes (draggable Entry/SL/TP)
 * - Utilities: Measure Ruler ($Δ, %, bars, duration), Text Note, Freehand Brush
 */

export const FIB_RETRACEMENT_LEVELS = [
    { ratio: 0, color: '#a1a1aa', label: '0' },
    { ratio: 0.236, color: '#f43f5e', label: '0.236' },
    { ratio: 0.382, color: '#f59e0b', label: '0.382' },
    { ratio: 0.5, color: '#10b981', label: '0.5' },
    { ratio: 0.618, color: '#eab308', label: '0.618' },
    { ratio: 0.65, color: '#facc15', label: '0.65' },
    { ratio: 0.786, color: '#38bdf8', label: '0.786' },
    { ratio: 1, color: '#a1a1aa', label: '1' },
];

export const FIB_EXTENSION_LEVELS = [
    { ratio: 0, color: '#a1a1aa', label: '0' },
    { ratio: 0.382, color: '#f59e0b', label: '0.382' },
    { ratio: 0.618, color: '#eab308', label: '0.618' },
    { ratio: 1.0, color: '#10b981', label: '1.0' },
    { ratio: 1.272, color: '#38bdf8', label: '1.272' },
    { ratio: 1.618, color: '#8b5cf6', label: '1.618' },
    { ratio: 2.618, color: '#ec4899', label: '2.618' },
];

export const FIB_TIME_NUMBERS = [0, 1, 2, 3, 5, 8, 13, 21, 34, 55];

export const TOOL_REQUIRED_POINTS = {
    hline: 1,
    vline: 1,
    text: 1,
    trendline: 2,
    ray: 2,
    extended: 2,
    rect: 2,
    fib_retracement: 2,
    fib_time: 2,
    measure: 2,
    long_pos: 2,
    short_pos: 2,
    fib_extension: 3,
    channel: 3,
    brush: 2, // stream of points via drag
};

const fmtPx = (p) => {
    const n = Number(p);
    if (!Number.isFinite(n)) return '0.00';
    if (Math.abs(n) >= 1000) return n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    if (Math.abs(n) >= 1) return n.toFixed(2);
    return n.toFixed(5);
};

const fmtDuration = (sec) => {
    const abs = Math.abs(Math.round(sec));
    if (abs < 3600) return `${Math.max(1, Math.round(abs / 60))}m`;
    if (abs < 86400) {
        const h = Math.floor(abs / 3600);
        const m = Math.round((abs % 3600) / 60);
        return m > 0 ? `${h}h ${m}m` : `${h}h`;
    }
    const d = Math.floor(abs / 86400);
    const h = Math.round((abs % 86400) / 3600);
    return h > 0 ? `${d}d ${h}h` : `${d}d`;
};

const hexToRgba = (hex, alpha) => {
    const clean = hex.replace('#', '');
    if (clean.length !== 6) return `rgba(228,228,231,${alpha})`;
    const r = parseInt(clean.slice(0, 2), 16);
    const g = parseInt(clean.slice(2, 4), 16);
    const b = parseInt(clean.slice(4, 6), 16);
    return `rgba(${r}, ${g}, ${b}, ${alpha})`;
};

/**
 * Convert a logical/timestamp point to screen CSS pixel coordinates.
 * Falls back gracefully via linear bar-spacing extrapolation when a point
 * sits off-range (e.g., future Fib Time Zones or future projections).
 */
export function pointToScreen(point, chart, series, candles, intervalSec = 900) {
    if (!point || !chart || !series) return null;
    const ts = chart.timeScale();
    let x = ts.timeToCoordinate(point.time);
    if (x === null && candles && candles.length >= 2) {
        const last = candles[candles.length - 1];
        const prev = candles[candles.length - 2];
        const xLast = ts.timeToCoordinate(last.timestamp);
        const xPrev = ts.timeToCoordinate(prev.timestamp);
        if (xLast !== null && xPrev !== null) {
            const dt = Math.max(1, last.timestamp - prev.timestamp);
            const pxPerSec = (xLast - xPrev) / dt;
            x = xLast + (point.time - last.timestamp) * pxPerSec;
        } else {
            const first = candles[0];
            const xFirst = ts.timeToCoordinate(first.timestamp);
            if (xFirst !== null && candles.length > 1) {
                const second = candles[1];
                const xSecond = ts.timeToCoordinate(second.timestamp);
                if (xSecond !== null) {
                    const dt = Math.max(1, second.timestamp - first.timestamp);
                    const pxPerSec = (xSecond - xFirst) / dt;
                    x = xFirst + (point.time - first.timestamp) * pxPerSec;
                }
            }
        }
    }
    const y = series.priceToCoordinate(point.price);
    if (x === null || y === null || !Number.isFinite(x) || !Number.isFinite(y)) return null;
    return { x, y };
}

/**
 * Convert CSS pixel coordinates inside the chart container to { time, price }.
 * Optionally snaps to nearest candle OHLC when magnet mode is enabled.
 */
export function screenToPoint(x, y, chart, series, candles, intervalSec = 900, magnet = false) {
    if (!chart || !series) return null;
    const ts = chart.timeScale();
    const price = series.coordinateToPrice(y);
    if (price === null || !Number.isFinite(price)) return null;

    let time = ts.coordinateToTime(x);
    if (time === null && candles && candles.length >= 2) {
        const last = candles[candles.length - 1];
        const prev = candles[candles.length - 2];
        const xLast = ts.timeToCoordinate(last.timestamp);
        const xPrev = ts.timeToCoordinate(prev.timestamp);
        if (xLast !== null && xPrev !== null && xLast !== xPrev) {
            const dt = Math.max(1, last.timestamp - prev.timestamp);
            const secPerPx = dt / (xLast - xPrev);
            const raw = last.timestamp + (x - xLast) * secPerPx;
            time = Math.round(raw / intervalSec) * intervalSec;
        }
    }
    if (time === null || !Number.isFinite(Number(time))) return null;

    let finalTime = Number(time);
    let finalPrice = Number(price);

    if (magnet && candles && candles.length > 0) {
        // Find closest candle by timestamp
        let best = candles[0];
        let bestDist = Math.abs(best.timestamp - finalTime);
        for (let i = 1; i < candles.length; i++) {
            const d = Math.abs(candles[i].timestamp - finalTime);
            if (d < bestDist) {
                bestDist = d;
                best = candles[i];
            }
        }
        if (bestDist <= intervalSec * 3) {
            finalTime = best.timestamp;
            const candidates = [best.high, best.low, best.open, best.close].filter(Number.isFinite);
            let bestPx = finalPrice;
            let bestPxDist = Infinity;
            for (const cpx of candidates) {
                const cy = series.priceToCoordinate(cpx);
                if (cy !== null) {
                    const dy = Math.abs(cy - y);
                    if (dy < bestPxDist) {
                        bestPxDist = dy;
                        bestPx = cpx;
                    }
                }
            }
            // Snap if within 36px vertically of an OHLC level
            if (bestPxDist <= 36) {
                finalPrice = bestPx;
            }
        }
    }

    return { time: finalTime, price: finalPrice };
}

/**
 * Compute causal Auto-Fib retracement from recent visible/loaded candles
 */
export function computeAutoFibDrawing(candles) {
    if (!candles || candles.length < 15) return null;
    const window = candles.slice(-Math.min(180, candles.length));
    let hiBar = window[0];
    let loBar = window[0];
    for (const c of window) {
        if (c.high > hiBar.high) hiBar = c;
        if (c.low < loBar.low) loBar = c;
    }
    if (hiBar.high <= loBar.low) return null;
    // Order anchors chronologically: if low came first -> uptrend swing (low -> high), else downtrend (high -> low)
    const p1 = loBar.timestamp <= hiBar.timestamp
        ? { time: loBar.timestamp, price: loBar.low }
        : { time: hiBar.timestamp, price: hiBar.high };
    const p2 = loBar.timestamp <= hiBar.timestamp
        ? { time: hiBar.timestamp, price: hiBar.high }
        : { time: loBar.timestamp, price: loBar.low };

    return {
        id: '__auto_fib__',
        type: 'fib_retracement',
        points: [p1, p2],
        isAuto: true,
    };
}

function distToSegment(px, py, x1, y1, x2, y2) {
    const dx = x2 - x1;
    const dy = y2 - y1;
    if (dx === 0 && dy === 0) return Math.hypot(px - x1, py - y1);
    const t = Math.max(0, Math.min(1, ((px - x1) * dx + (py - y1) * dy) / (dx * dx + dy * dy)));
    return Math.hypot(px - (x1 + t * dx), py - (y1 + t * dy));
}

/**
 * Hit-test drawings in screen CSS coordinates for selecting or dragging anchors
 * Returns { id, handleIndex } (handleIndex === -1 means body drag) or null
 */
export function hitTestDrawings(x, y, drawings, chart, series, candles, intervalSec = 900) {
    const HANDLE_RADIUS = 10;
    const LINE_TOLERANCE = 8;

    for (let i = drawings.length - 1; i >= 0; i--) {
        const d = drawings[i];
        if (d.isAuto || !d.points || d.points.length === 0) continue;

        const pts = d.points.map((p) => pointToScreen(p, chart, series, candles, intervalSec));
        if (pts.some((p) => p === null)) continue;

        // 1. Anchor handles take priority (skip for brush)
        if (d.type !== 'brush') {
            for (let h = 0; h < pts.length; h++) {
                if (Math.hypot(x - pts[h].x, y - pts[h].y) <= HANDLE_RADIUS) {
                    return { id: d.id, handleIndex: h };
                }
            }
        }

        // 2. Body hit-test by tool type
        if (d.type === 'hline') {
            if (Math.abs(y - pts[0].y) <= LINE_TOLERANCE) return { id: d.id, handleIndex: 0 };
        } else if (d.type === 'vline') {
            if (Math.abs(x - pts[0].x) <= LINE_TOLERANCE) return { id: d.id, handleIndex: 0 };
        } else if (d.type === 'text') {
            if (x >= pts[0].x - 6 && x <= pts[0].x + 150 && y >= pts[0].y - 24 && y <= pts[0].y + 8) {
                return { id: d.id, handleIndex: 0 };
            }
        } else if (d.type === 'trendline' || d.type === 'ray' || d.type === 'extended') {
            if (pts.length >= 2) {
                if (distToSegment(x, y, pts[0].x, pts[0].y, pts[1].x, pts[1].y) <= LINE_TOLERANCE) {
                    return { id: d.id, handleIndex: -1 };
                }
            }
        } else if (d.type === 'rect' || d.type === 'measure' || d.type === 'fib_retracement') {
            if (pts.length >= 2) {
                const minX = Math.min(pts[0].x, pts[1].x) - 4;
                const maxX = Math.max(pts[0].x, pts[1].x) + 4;
                const minY = Math.min(pts[0].y, pts[1].y) - 4;
                const maxY = Math.max(pts[0].y, pts[1].y) + 4;
                if (x >= minX && x <= maxX && y >= minY && y <= maxY) {
                    return { id: d.id, handleIndex: -1 };
                }
            }
        } else if (d.type === 'long_pos' || d.type === 'short_pos') {
            if (pts.length >= 3) {
                const minX = Math.min(pts[0].x, pts[1].x) - 4;
                const maxX = Math.max(pts[0].x, pts[1].x) + 4;
                const ys = pts.map((p) => p.y);
                const minY = Math.min(...ys) - 4;
                const maxY = Math.max(...ys) + 4;
                if (x >= minX && x <= maxX && y >= minY && y <= maxY) {
                    return { id: d.id, handleIndex: -1 };
                }
            }
        } else if (d.type === 'fib_extension' || d.type === 'channel') {
            if (pts.length >= 3) {
                if (
                    distToSegment(x, y, pts[0].x, pts[0].y, pts[1].x, pts[1].y) <= LINE_TOLERANCE ||
                    distToSegment(x, y, pts[1].x, pts[1].y, pts[2].x, pts[2].y) <= LINE_TOLERANCE
                ) {
                    return { id: d.id, handleIndex: -1 };
                }
            }
        } else if (d.type === 'fib_time') {
            if (pts.length >= 2 && Math.abs(x - pts[0].x) <= 14) {
                return { id: d.id, handleIndex: -1 };
            }
        } else if (d.type === 'brush') {
            for (let k = 1; k < pts.length; k++) {
                if (distToSegment(x, y, pts[k - 1].x, pts[k - 1].y, pts[k].x, pts[k].y) <= LINE_TOLERANCE) {
                    return { id: d.id, handleIndex: -1 };
                }
            }
        }
    }
    return null;
}

class DrawingPaneRenderer {
    constructor(primitive) {
        this._primitive = primitive;
    }

    draw(target) {
        const prim = this._primitive;
        const { drawings, draft, autoFib, selectedId, hidden, theme, candles, intervalSec } = prim.state;
        const chart = prim._chart;
        const series = prim._series;
        if (!chart || !series) return;

        const items = [];
        if (autoFib) items.push(autoFib);
        if (!hidden && drawings.length > 0) items.push(...drawings);
        if (draft) items.push({ ...draft, isDraft: true });
        if (items.length === 0) return;

        const isLight = theme === 'light';
        const isBlack = theme === 'black';
        const defaultStroke = isLight ? '#0f172a' : isBlack ? '#e4e4e7' : '#60a5fa';
        const labelBg = isLight ? 'rgba(255,255,255,0.92)' : isBlack ? 'rgba(10,10,10,0.88)' : 'rgba(15,23,42,0.88)';
        const labelFg = isLight ? '#0f172a' : '#f4f4f5';

        target.useBitmapCoordinateSpace(({ context: ctx, bitmapSize, horizontalPixelRatio: hpr, verticalPixelRatio: vpr }) => {
            ctx.save();
            const width = bitmapSize.width / hpr;
            const height = bitmapSize.height / vpr;
            ctx.scale(hpr, vpr);

            const drawHandle = (x, y, active = false) => {
                ctx.save();
                ctx.beginPath();
                ctx.arc(x, y, active ? 5 : 4, 0, Math.PI * 2);
                ctx.fillStyle = isLight ? '#ffffff' : '#09090b';
                ctx.fill();
                ctx.lineWidth = 2;
                ctx.strokeStyle = active ? '#38bdf8' : defaultStroke;
                ctx.stroke();
                ctx.restore();
            };

            const drawPill = (text, x, y, bg, fg, align = 'left') => {
                ctx.save();
                ctx.font = "600 10px 'JetBrains Mono', monospace";
                const m = ctx.measureText(text);
                const padX = 5;
                const boxW = m.width + padX * 2;
                const boxH = 16;
                const bx = align === 'right' ? x - boxW : align === 'center' ? x - boxW / 2 : x;
                const by = y - boxH / 2;
                ctx.fillStyle = bg;
                ctx.beginPath();
                ctx.roundRect(bx, by, boxW, boxH, 3);
                ctx.fill();
                ctx.fillStyle = fg;
                ctx.textBaseline = 'middle';
                ctx.textAlign = 'left';
                ctx.fillText(text, bx + padX, y + 0.5);
                ctx.restore();
            };

            for (const d of items) {
                const isSelected = d.id === selectedId;
                const pts = (d.points || []).map((p) => pointToScreen(p, chart, series, candles, intervalSec));
                if (pts.length === 0 || pts.some((p) => p === null)) continue;

                const stroke = d.color || defaultStroke;

                // ------------------------------------------------------------
                // 1. FIBONACCI RETRACEMENT (with Golden Pocket 0.618–0.65 fill)
                // ------------------------------------------------------------
                if (d.type === 'fib_retracement' && pts.length >= 2) {
                    const [p1, p2] = d.points;
                    const [s1, s2] = pts;
                    const xLeft = Math.min(s1.x, s2.x);
                    const xRight = d.isAuto ? width - 4 : Math.max(s1.x, s2.x, xLeft + 120);
                    const diff = p2.price - p1.price;

                    // Compute y coords for each ratio (0 = P2 end, 1 = P1 start — TradingView convention)
                    const levelCoords = FIB_RETRACEMENT_LEVELS.map((lvl) => {
                        const px = p2.price - diff * lvl.ratio;
                        const y = series.priceToCoordinate(px);
                        return { ...lvl, px, y };
                    }).filter((l) => l.y !== null && Number.isFinite(l.y));

                    // Shaded bands between adjacent levels (highlight 0.618–0.65 Golden Pocket)
                    for (let k = 0; k < levelCoords.length - 1; k++) {
                        const a = levelCoords[k];
                        const b = levelCoords[k + 1];
                        const isGolden = a.ratio === 0.618 && b.ratio === 0.65;
                        ctx.fillStyle = hexToRgba(a.color, isGolden ? 0.24 : 0.06);
                        ctx.fillRect(xLeft, Math.min(a.y, b.y), xRight - xLeft, Math.abs(b.y - a.y));
                    }

                    // Dashed anchor diagonal
                    ctx.save();
                    ctx.setLineDash([4, 4]);
                    ctx.strokeStyle = hexToRgba(defaultStroke, 0.45);
                    ctx.lineWidth = 1;
                    ctx.beginPath();
                    ctx.moveTo(s1.x, s1.y);
                    ctx.lineTo(s2.x, s2.y);
                    ctx.stroke();
                    ctx.restore();

                    // Horizontal Fibonacci level lines & labels (collision-free placement)
                    for (const l of levelCoords) {
                        const isGP = l.ratio === 0.618 || l.ratio === 0.65;
                        ctx.strokeStyle = hexToRgba(l.color, isGP ? 0.95 : 0.72);
                        ctx.lineWidth = isGP ? 1.5 : 1;
                        ctx.beginPath();
                        ctx.moveTo(xLeft, l.y);
                        ctx.lineTo(xRight, l.y);
                        ctx.stroke();

                        const tag = `${d.isAuto ? 'AUTO ' : ''}${l.label} (${fmtPx(l.px)})`;
                        ctx.font = `${isGP ? '600' : '500'} 10px 'JetBrains Mono', monospace`;
                        ctx.fillStyle = l.color;
                        // Place 0.65 on the right edge (avoids colliding with 0.618 Golden Pocket),
                        // and place top-edge labels (near OHLC HUD) below the line on the right so `0` is never obscured.
                        if ((l.ratio === 0.65 || l.y < 32) && xRight - xLeft > 150) {
                            ctx.textAlign = 'right';
                            ctx.textBaseline = 'top';
                            ctx.fillText(tag, xRight - 10, l.y + 3);
                        } else {
                            const placeBelow = l.y < 22;
                            ctx.textAlign = 'left';
                            ctx.textBaseline = placeBelow ? 'top' : 'bottom';
                            ctx.fillText(tag, xLeft + 10, placeBelow ? l.y + 3 : l.y - 2);
                        }
                    }

                    if (!d.isAuto && (isSelected || d.isDraft)) {
                        drawHandle(s1.x, s1.y, isSelected);
                        drawHandle(s2.x, s2.y, isSelected);
                    }
                }

                // ------------------------------------------------------------
                // 2. TREND-BASED FIBONACCI EXTENSION (3 clicks: A -> B -> C)
                // ------------------------------------------------------------
                else if (d.type === 'fib_extension') {
                    const [s1, s2, s3] = pts;
                    // Draw A -> B (and B -> C if 3 points)
                    ctx.save();
                    ctx.setLineDash([4, 3]);
                    ctx.strokeStyle = hexToRgba(defaultStroke, 0.65);
                    ctx.lineWidth = 1.2;
                    ctx.beginPath();
                    ctx.moveTo(s1.x, s1.y);
                    if (s2) ctx.lineTo(s2.x, s2.y);
                    if (s3) ctx.lineTo(s3.x, s3.y);
                    ctx.stroke();
                    ctx.restore();

                    if (pts.length >= 3) {
                        const [p1, p2, p3] = d.points;
                        const leg = p2.price - p1.price;
                        const xLeft = s3.x;
                        const xRight = Math.max(s3.x + 180, width - 10);

                        const levels = FIB_EXTENSION_LEVELS.map((lvl) => {
                            const px = p3.price + leg * lvl.ratio;
                            const y = series.priceToCoordinate(px);
                            return { ...lvl, px, y };
                        }).filter((l) => l.y !== null && Number.isFinite(l.y));

                        for (let k = 0; k < levels.length - 1; k++) {
                            const a = levels[k];
                            const b = levels[k + 1];
                            ctx.fillStyle = hexToRgba(a.color, 0.055);
                            ctx.fillRect(xLeft, Math.min(a.y, b.y), xRight - xLeft, Math.abs(b.y - a.y));
                        }

                        for (const l of levels) {
                            ctx.strokeStyle = hexToRgba(l.color, 0.85);
                            ctx.lineWidth = l.ratio === 1.618 || l.ratio === 1.0 ? 1.5 : 1;
                            ctx.beginPath();
                            ctx.moveTo(xLeft, l.y);
                            ctx.lineTo(xRight, l.y);
                            ctx.stroke();

                            ctx.font = "500 10px 'JetBrains Mono', monospace";
                            ctx.fillStyle = l.color;
                            ctx.textBaseline = 'bottom';
                            ctx.textAlign = 'left';
                            ctx.fillText(`EXT ${l.label} (${fmtPx(l.px)})`, xLeft + 5, l.y - 2);
                        }
                    }

                    if (isSelected || d.isDraft) {
                        pts.forEach((p) => drawHandle(p.x, p.y, isSelected));
                    }
                }

                // ------------------------------------------------------------
                // 3. FIBONACCI TIME ZONES (vertical Fib intervals)
                // ------------------------------------------------------------
                else if (d.type === 'fib_time' && pts.length >= 2) {
                    const [s1, s2] = pts;
                    const unitDx = s2.x - s1.x;
                    if (Math.abs(unitDx) > 2) {
                        for (const fib of FIB_TIME_NUMBERS) {
                            const fx = s1.x + unitDx * fib;
                            if (fx < -20 || fx > width + 20) continue;
                            ctx.save();
                            ctx.strokeStyle = fib === 0 || fib === 1 ? '#38bdf8' : 'rgba(234, 179, 8, 0.55)';
                            ctx.lineWidth = fib === 0 || fib === 1 ? 1.4 : 1;
                            if (fib > 1) ctx.setLineDash([3, 3]);
                            ctx.beginPath();
                            ctx.moveTo(fx, 0);
                            ctx.lineTo(fx, height);
                            ctx.stroke();
                            ctx.restore();

                            drawPill(String(fib), fx, 14, labelBg, fib <= 1 ? '#38bdf8' : '#eab308', 'center');
                        }
                    }
                    if (isSelected || d.isDraft) {
                        drawHandle(s1.x, s1.y, isSelected);
                        drawHandle(s2.x, s2.y, isSelected);
                    }
                }

                // ------------------------------------------------------------
                // 4. TRENDLINE / RAY / EXTENDED LINE
                // ------------------------------------------------------------
                else if ((d.type === 'trendline' || d.type === 'ray' || d.type === 'extended') && pts.length >= 2) {
                    const [s1, s2] = pts;
                    let x1 = s1.x, y1 = s1.y, x2 = s2.x, y2 = s2.y;
                    const dx = s2.x - s1.x;
                    const dy = s2.y - s1.y;
                    if (Math.hypot(dx, dy) > 1) {
                        const scale = (width + height) * 2 / Math.hypot(dx, dy);
                        if (d.type === 'ray') {
                            x2 = s1.x + dx * scale;
                            y2 = s1.y + dy * scale;
                        } else if (d.type === 'extended') {
                            x1 = s1.x - dx * scale;
                            y1 = s1.y - dy * scale;
                            x2 = s1.x + dx * scale;
                            y2 = s1.y + dy * scale;
                        }
                    }
                    ctx.strokeStyle = isSelected ? '#38bdf8' : stroke;
                    ctx.lineWidth = isSelected ? 2 : 1.5;
                    ctx.beginPath();
                    ctx.moveTo(x1, y1);
                    ctx.lineTo(x2, y2);
                    ctx.stroke();

                    if (isSelected || d.isDraft) {
                        drawHandle(s1.x, s1.y, isSelected);
                        drawHandle(s2.x, s2.y, isSelected);
                    }
                }

                // ------------------------------------------------------------
                // 5. HORIZONTAL S/R LINE & VERTICAL LINE
                // ------------------------------------------------------------
                else if (d.type === 'hline') {
                    const y = pts[0].y;
                    ctx.save();
                    ctx.strokeStyle = isSelected ? '#38bdf8' : '#f59e0b';
                    ctx.lineWidth = isSelected ? 1.8 : 1.3;
                    ctx.beginPath();
                    ctx.moveTo(0, y);
                    ctx.lineTo(width, y);
                    ctx.stroke();
                    ctx.restore();
                    drawPill(fmtPx(d.points[0].price), width - 6, y, '#f59e0b', '#09090b', 'right');
                } else if (d.type === 'vline') {
                    const x = pts[0].x;
                    ctx.save();
                    ctx.strokeStyle = isSelected ? '#38bdf8' : hexToRgba(defaultStroke, 0.7);
                    ctx.lineWidth = isSelected ? 1.8 : 1.2;
                    ctx.setLineDash([4, 4]);
                    ctx.beginPath();
                    ctx.moveTo(x, 0);
                    ctx.lineTo(x, height);
                    ctx.stroke();
                    ctx.restore();
                }

                // ------------------------------------------------------------
                // 6. PARALLEL CHANNEL (3 clicks)
                // ------------------------------------------------------------
                else if (d.type === 'channel') {
                    const [s1, s2, s3] = pts;
                    ctx.strokeStyle = isSelected ? '#38bdf8' : stroke;
                    ctx.lineWidth = 1.5;
                    if (s2) {
                        ctx.beginPath();
                        ctx.moveTo(s1.x, s1.y);
                        ctx.lineTo(s2.x, s2.y);
                        ctx.stroke();
                    }
                    if (s2 && s3) {
                        const offY = s3.y - s2.y;
                        const p1b = { x: s1.x, y: s1.y + offY };
                        const p2b = { x: s2.x, y: s2.y + offY };

                        ctx.fillStyle = hexToRgba('#38bdf8', 0.10);
                        ctx.beginPath();
                        ctx.moveTo(s1.x, s1.y);
                        ctx.lineTo(s2.x, s2.y);
                        ctx.lineTo(p2b.x, p2b.y);
                        ctx.lineTo(p1b.x, p1b.y);
                        ctx.closePath();
                        ctx.fill();

                        ctx.beginPath();
                        ctx.moveTo(p1b.x, p1b.y);
                        ctx.lineTo(p2b.x, p2b.y);
                        ctx.stroke();

                        // Dashed midline
                        ctx.save();
                        ctx.setLineDash([4, 4]);
                        ctx.strokeStyle = hexToRgba('#38bdf8', 0.45);
                        ctx.lineWidth = 1;
                        ctx.beginPath();
                        ctx.moveTo(s1.x, s1.y + offY / 2);
                        ctx.lineTo(s2.x, s2.y + offY / 2);
                        ctx.stroke();
                        ctx.restore();
                    }
                    if (isSelected || d.isDraft) {
                        pts.forEach((p) => drawHandle(p.x, p.y, isSelected));
                    }
                }

                // ------------------------------------------------------------
                // 7. RECTANGLE / SUPPLY-DEMAND ZONE BOX
                // ------------------------------------------------------------
                else if (d.type === 'rect' && pts.length >= 2) {
                    const [s1, s2] = pts;
                    const x = Math.min(s1.x, s2.x);
                    const y = Math.min(s1.y, s2.y);
                    const w = Math.abs(s2.x - s1.x);
                    const h = Math.abs(s2.y - s1.y);
                    ctx.fillStyle = hexToRgba('#38bdf8', 0.12);
                    ctx.fillRect(x, y, w, h);
                    ctx.strokeStyle = isSelected ? '#38bdf8' : hexToRgba('#38bdf8', 0.75);
                    ctx.lineWidth = isSelected ? 1.8 : 1.2;
                    ctx.strokeRect(x, y, w, h);
                    if (isSelected || d.isDraft) {
                        drawHandle(s1.x, s1.y, isSelected);
                        drawHandle(s2.x, s2.y, isSelected);
                    }
                }

                // ------------------------------------------------------------
                // 8. LONG / SHORT RISK-REWARD POSITION TOOL (3 handles: Entry, TP, SL)
                // ------------------------------------------------------------
                else if ((d.type === 'long_pos' || d.type === 'short_pos') && pts.length >= 2) {
                    const isLong = d.type === 'long_pos';
                    const entryPt = d.points[0];
                    const tpPt = d.points[1];
                    const slPt = d.points[2] || {
                        time: tpPt.time,
                        price: isLong
                            ? entryPt.price - Math.abs(tpPt.price - entryPt.price) * 0.5
                            : entryPt.price + Math.abs(tpPt.price - entryPt.price) * 0.5,
                    };
                    const sEntry = pts[0];
                    const sTp = pts[1];
                    const sSl = pts[2] || pointToScreen(slPt, chart, series, candles, intervalSec);
                    if (!sSl) continue;

                    const xLeft = Math.min(sEntry.x, sTp.x);
                    const xRight = Math.max(sEntry.x, sTp.x, xLeft + 110);
                    const boxW = xRight - xLeft;

                    // Green Target Zone (Entry -> TP)
                    ctx.fillStyle = 'rgba(16, 185, 129, 0.18)';
                    ctx.fillRect(xLeft, Math.min(sEntry.y, sTp.y), boxW, Math.abs(sTp.y - sEntry.y));
                    ctx.strokeStyle = 'rgba(16, 185, 129, 0.85)';
                    ctx.lineWidth = 1.2;
                    ctx.strokeRect(xLeft, Math.min(sEntry.y, sTp.y), boxW, Math.abs(sTp.y - sEntry.y));

                    // Red Stop Zone (Entry -> SL)
                    ctx.fillStyle = 'rgba(244, 63, 94, 0.18)';
                    ctx.fillRect(xLeft, Math.min(sEntry.y, sSl.y), boxW, Math.abs(sSl.y - sEntry.y));
                    ctx.strokeStyle = 'rgba(244, 63, 94, 0.85)';
                    ctx.strokeRect(xLeft, Math.min(sEntry.y, sSl.y), boxW, Math.abs(sSl.y - sEntry.y));

                    // Entry line
                    ctx.strokeStyle = labelFg;
                    ctx.lineWidth = 1.4;
                    ctx.beginPath();
                    ctx.moveTo(xLeft, sEntry.y);
                    ctx.lineTo(xRight, sEntry.y);
                    ctx.stroke();

                    const reward = Math.abs(tpPt.price - entryPt.price);
                    const risk = Math.max(Math.abs(entryPt.price - slPt.price), 1e-9);
                    const rr = reward / risk;
                    const tpPct = (reward / Math.max(entryPt.price, 1e-9)) * 100;
                    const slPct = (risk / Math.max(entryPt.price, 1e-9)) * 100;

                    drawPill(
                        `${isLong ? 'LONG' : 'SHORT'} · R:R ${rr.toFixed(2)}`,
                        xLeft + boxW / 2,
                        sEntry.y,
                        labelBg,
                        labelFg,
                        'center'
                    );
                    drawPill(`TP ${fmtPx(tpPt.price)} (+${tpPct.toFixed(2)}%)`, xLeft + 4, sTp.y, 'rgba(16,185,129,0.9)', '#042f2e');
                    drawPill(`SL ${fmtPx(slPt.price)} (-${slPct.toFixed(2)}%)`, xLeft + 4, sSl.y, 'rgba(244,63,94,0.9)', '#fff1f2');

                    if (isSelected || d.isDraft) {
                        drawHandle(sEntry.x, sEntry.y, isSelected);
                        drawHandle(sTp.x, sTp.y, isSelected);
                        drawHandle(sSl.x, sSl.y, isSelected);
                    }
                }

                // ------------------------------------------------------------
                // 9. MEASURE RULER ($Δ, %, bars, duration)
                // ------------------------------------------------------------
                else if (d.type === 'measure' && pts.length >= 2) {
                    const [p1, p2] = d.points;
                    const [s1, s2] = pts;
                    const isUp = p2.price >= p1.price;
                    const accent = isUp ? '#10b981' : '#f43f5e';
                    const x = Math.min(s1.x, s2.x);
                    const y = Math.min(s1.y, s2.y);
                    const w = Math.abs(s2.x - s1.x);
                    const h = Math.abs(s2.y - s1.y);

                    ctx.fillStyle = hexToRgba(accent, 0.14);
                    ctx.fillRect(x, y, w, h);
                    ctx.strokeStyle = hexToRgba(accent, 0.8);
                    ctx.lineWidth = 1.2;
                    ctx.strokeRect(x, y, w, h);

                    const dp = p2.price - p1.price;
                    const pct = (dp / Math.max(p1.price, 1e-9)) * 100;
                    const dtSec = Math.abs(p2.time - p1.time);
                    const bars = Math.max(0, Math.round(dtSec / Math.max(intervalSec, 60)));
                    const label = `${dp >= 0 ? '+' : ''}${fmtPx(dp)} (${pct >= 0 ? '+' : ''}${pct.toFixed(2)}%) · ${bars} bars · ${fmtDuration(dtSec)}`;
                    drawPill(label, x + w / 2, isUp ? y - 12 : y + h + 12, accent, '#09090b', 'center');
                }

                // ------------------------------------------------------------
                // 10. TEXT ANNOTATION
                // ------------------------------------------------------------
                else if (d.type === 'text') {
                    const s = pts[0];
                    const txt = d.text || 'Note';
                    ctx.save();
                    ctx.font = "600 11px 'Inter', sans-serif";
                    const m = ctx.measureText(txt);
                    const padX = 8;
                    const boxW = m.width + padX * 2;
                    const boxH = 22;
                    ctx.fillStyle = labelBg;
                    ctx.strokeStyle = isSelected ? '#38bdf8' : 'rgba(255,255,255,0.22)';
                    ctx.lineWidth = 1;
                    ctx.beginPath();
                    ctx.roundRect(s.x, s.y - boxH, boxW, boxH, 5);
                    ctx.fill();
                    ctx.stroke();
                    ctx.fillStyle = labelFg;
                    ctx.textBaseline = 'middle';
                    ctx.textAlign = 'left';
                    ctx.fillText(txt, s.x + padX, s.y - boxH / 2 + 0.5);
                    ctx.restore();
                }

                // ------------------------------------------------------------
                // 11. FREEHAND BRUSH
                // ------------------------------------------------------------
                else if (d.type === 'brush' && pts.length >= 2) {
                    ctx.save();
                    ctx.strokeStyle = isSelected ? '#38bdf8' : '#facc15';
                    ctx.lineWidth = 2;
                    ctx.lineCap = 'round';
                    ctx.lineJoin = 'round';
                    ctx.beginPath();
                    ctx.moveTo(pts[0].x, pts[0].y);
                    for (let k = 1; k < pts.length; k++) {
                        ctx.lineTo(pts[k].x, pts[k].y);
                    }
                    ctx.stroke();
                    ctx.restore();
                }
            }

            ctx.restore();
        });
    }
}

class DrawingPaneView {
    constructor(primitive) {
        this._renderer = new DrawingPaneRenderer(primitive);
    }
    renderer() {
        return this._renderer;
    }
    zOrder() {
        return 'top';
    }
}

export class DrawingOverlayPrimitive {
    constructor() {
        this._chart = null;
        this._series = null;
        this._requestUpdate = null;
        this._paneView = new DrawingPaneView(this);
        this.state = {
            drawings: [],
            draft: null,
            autoFib: null,
            selectedId: null,
            hidden: false,
            theme: 'black',
            candles: [],
            intervalSec: 900,
        };
    }

    attached({ chart, series, requestUpdate }) {
        this._chart = chart;
        this._series = series;
        this._requestUpdate = requestUpdate;
    }

    detached() {
        this._chart = null;
        this._series = null;
        this._requestUpdate = null;
    }

    paneViews() {
        return [this._paneView];
    }

    updateState(patch) {
        this.state = { ...this.state, ...patch };
        this._requestUpdate?.();
    }
}

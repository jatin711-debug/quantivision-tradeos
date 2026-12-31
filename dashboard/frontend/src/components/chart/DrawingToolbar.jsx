/**
 * DrawingToolbar — Sleek 38px Left Chart Drawing Rail with Grouped Flyouts
 * Styled to match QuantiVision's Black & Silver / Slate / Light themes.
 */

import { useState, useEffect, useRef } from 'react';
import {
    MousePointer2,
    TrendingUp,
    SlidersHorizontal,
    Square,
    ArrowUpDown,
    Ruler,
    Type,
    Brush,
    Magnet,
    Repeat,
    Lock,
    Unlock,
    Eye,
    EyeOff,
    Trash2,
    Sparkles,
    ChevronRight,
    Minus,
    SeparatorVertical,
    MoveUpRight,
    GitBranch,
    Columns3,
    TrendingDown,
} from 'lucide-react';

const TOOL_GROUPS = [
    {
        id: 'lines',
        label: 'Trendlines & Rays',
        items: [
            { id: 'trendline', label: 'Trendline', hint: '2 pts', icon: TrendingUp },
            { id: 'ray', label: 'Ray', hint: '2 pts', icon: MoveUpRight },
            { id: 'extended', label: 'Extended Line', hint: '2 pts', icon: TrendingUp },
            { id: 'hline', label: 'Horizontal S/R Line', hint: '1 pt', icon: Minus },
            { id: 'vline', label: 'Vertical Line', hint: '1 pt', icon: SeparatorVertical },
        ],
    },
    {
        id: 'fib',
        label: 'Fibonacci Suite',
        items: [
            { id: 'fib_retracement', label: 'Fib Retracement', hint: '2 pts', icon: SlidersHorizontal },
            { id: 'fib_extension', label: 'Trend-Based Fib Extension', hint: '3 pts', icon: GitBranch },
            { id: 'fib_time', label: 'Fib Time Zones', hint: '2 pts', icon: Columns3 },
        ],
    },
    {
        id: 'shapes',
        label: 'Zones & Channels',
        items: [
            { id: 'rect', label: 'Zone / Order Block Box', hint: '2 pts', icon: Square },
            { id: 'channel', label: 'Parallel Channel', hint: '3 pts', icon: TrendingUp },
        ],
    },
    {
        id: 'positions',
        label: 'Risk / Reward Position',
        items: [
            { id: 'long_pos', label: 'Long Position (R:R)', hint: 'Entry → TP (drag SL)', icon: ArrowUpDown },
            { id: 'short_pos', label: 'Short Position (R:R)', hint: 'Entry → TP (drag SL)', icon: TrendingDown },
        ],
    },
    {
        id: 'annotate',
        label: 'Annotations',
        items: [
            { id: 'text', label: 'Text Note', hint: '1 pt', icon: Type },
            { id: 'brush', label: 'Freehand Brush', hint: 'Drag', icon: Brush },
        ],
    },
];

export const DrawingToolbar = ({
    activeTool,
    onSelectTool,
    autoFibEnabled,
    onToggleAutoFib,
    magnetEnabled,
    onToggleMagnet,
    stayInMode,
    onToggleStayInMode,
    locked,
    onToggleLocked,
    hidden,
    onToggleHidden,
    hasSelection,
    drawingCount,
    onDeleteSelected,
    onClearAll,
}) => {
    const [openGroup, setOpenGroup] = useState(null);
    const [lastUsedByGroup, setLastUsedByGroup] = useState({
        lines: 'trendline',
        fib: 'fib_retracement',
        shapes: 'rect',
        positions: 'long_pos',
        annotate: 'text',
    });
    const railRef = useRef(null);

    useEffect(() => {
        if (!openGroup) return;
        const onClick = (e) => {
            if (railRef.current && !railRef.current.contains(e.target)) {
                setOpenGroup(null);
            }
        };
        document.addEventListener('mousedown', onClick);
        return () => document.removeEventListener('mousedown', onClick);
    }, [openGroup]);

    const chooseTool = (groupId, toolId) => {
        if (groupId) {
            setLastUsedByGroup((prev) => ({ ...prev, [groupId]: toolId }));
        }
        onSelectTool(toolId);
        setOpenGroup(null);
    };

    const btnStyle = (active, accent) => ({
        background: active ? 'var(--bg-active)' : 'transparent',
        color: active ? (accent || 'var(--accent-primary)') : 'var(--text-muted)',
        borderColor: active ? 'var(--accent-primary-border)' : 'transparent',
    });

    return (
        <div
            ref={railRef}
            className="flex flex-col items-center py-1 gap-0.5 shrink-0 select-none relative z-20"
            style={{
                width: '38px',
                background: 'var(--bg-secondary)',
                borderRight: '1px solid var(--border-subtle)',
            }}
        >
            {/* Cursor / Select */}
            <button
                onClick={() => {
                    onSelectTool('cursor');
                    setOpenGroup(null);
                }}
                className="w-7 h-7 rounded-md flex items-center justify-center border transition-colors hover:text-[var(--text-primary)]"
                style={btnStyle(activeTool === 'cursor')}
                title="Cursor / Select & Drag (Esc)"
            >
                <MousePointer2 className="w-3.5 h-3.5" />
            </button>

            {/* Grouped Tool Flyouts */}
            {TOOL_GROUPS.map((group) => {
                const activeInGroup = group.items.find((it) => it.id === activeTool);
                const currentItem = activeInGroup || group.items.find((it) => it.id === lastUsedByGroup[group.id]) || group.items[0];
                const Icon = currentItem.icon;
                const isGroupActive = Boolean(activeInGroup) || (group.id === 'fib' && autoFibEnabled);

                return (
                    <div key={group.id} className="relative flex items-center">
                        <button
                            onClick={() => {
                                if (openGroup === group.id) {
                                    setOpenGroup(null);
                                } else if (activeInGroup) {
                                    setOpenGroup(group.id);
                                } else {
                                    chooseTool(group.id, currentItem.id);
                                }
                            }}
                            onContextMenu={(e) => {
                                e.preventDefault();
                                setOpenGroup(openGroup === group.id ? null : group.id);
                            }}
                            className="w-7 h-7 rounded-md flex items-center justify-center border transition-colors hover:text-[var(--text-primary)] relative"
                            style={btnStyle(isGroupActive)}
                            title={`${currentItem.label} (click arrow for more ${group.label})`}
                        >
                            <Icon className="w-3.5 h-3.5" />
                            <span
                                onClick={(e) => {
                                    e.stopPropagation();
                                    setOpenGroup(openGroup === group.id ? null : group.id);
                                }}
                                className="absolute -right-0.5 bottom-0.5 opacity-60 hover:opacity-100"
                            >
                                <ChevronRight className="w-2.5 h-2.5" />
                            </span>
                        </button>

                        {/* Flyout Menu */}
                        {openGroup === group.id && (
                            <div
                                className="absolute left-full top-0 ml-1.5 w-64 rounded-lg p-1.5 z-50"
                                style={{
                                    background: 'var(--bg-secondary)',
                                    border: '1px solid var(--border-strong)',
                                    boxShadow: 'var(--shadow-lg)',
                                }}
                            >
                                <div
                                    className="px-2 py-1 text-[10px] font-semibold uppercase tracking-wider"
                                    style={{ color: 'var(--text-muted)' }}
                                >
                                    {group.label}
                                </div>
                                {group.items.map((item) => {
                                    const ItemIcon = item.icon;
                                    const selected = activeTool === item.id;
                                    return (
                                        <button
                                            key={item.id}
                                            onClick={() => chooseTool(group.id, item.id)}
                                            className="w-full flex items-center justify-between gap-2 px-2 py-1.5 rounded text-xs transition-colors hover:bg-white/5"
                                            style={{
                                                background: selected ? 'var(--bg-active)' : undefined,
                                                color: selected ? 'var(--accent-primary)' : 'var(--text-primary)',
                                            }}
                                        >
                                            <span className="flex items-center gap-2 min-w-0">
                                                <ItemIcon className="w-3.5 h-3.5 shrink-0" />
                                                <span className="truncate">{item.label}</span>
                                            </span>
                                            <span className="text-[10px] font-mono shrink-0" style={{ color: 'var(--text-muted)' }}>
                                                {item.hint}
                                            </span>
                                        </button>
                                    );
                                })}

                                {/* Extra 1-Click Auto-Fib inside Fibonacci Flyout */}
                                {group.id === 'fib' && (
                                    <div className="mt-1 pt-1" style={{ borderTop: '1px solid var(--border-subtle)' }}>
                                        <button
                                            onClick={() => {
                                                onToggleAutoFib();
                                                setOpenGroup(null);
                                            }}
                                            className="w-full flex items-center justify-between gap-2 px-2 py-1.5 rounded text-xs transition-colors hover:bg-white/5"
                                            style={{
                                                background: autoFibEnabled ? 'var(--accent-warning-soft)' : undefined,
                                                color: autoFibEnabled ? 'var(--accent-warning)' : 'var(--text-primary)',
                                            }}
                                        >
                                            <span className="flex items-center gap-2">
                                                <Sparkles className="w-3.5 h-3.5 shrink-0" />
                                                <span>Auto-Fib (Live Swings)</span>
                                            </span>
                                            <span className="text-[10px] font-mono">
                                                {autoFibEnabled ? 'ON' : 'OFF'}
                                            </span>
                                        </button>
                                    </div>
                                )}
                            </div>
                        )}
                    </div>
                );
            })}

            {/* Measure Ruler */}
            <button
                onClick={() => {
                    onSelectTool('measure');
                    setOpenGroup(null);
                }}
                className="w-7 h-7 rounded-md flex items-center justify-center border transition-colors hover:text-[var(--text-primary)]"
                style={btnStyle(activeTool === 'measure')}
                title="Measure Ruler ($Δ, %, bars, time)"
            >
                <Ruler className="w-3.5 h-3.5" />
            </button>

            <div className="w-5 h-px my-1" style={{ background: 'var(--border-default)' }} />

            {/* Magnet Mode (OHLC Snap) */}
            <button
                onClick={onToggleMagnet}
                className="w-7 h-7 rounded-md flex items-center justify-center border transition-colors hover:text-[var(--text-primary)]"
                style={btnStyle(magnetEnabled, '#f59e0b')}
                title={`Magnet Mode: ${magnetEnabled ? 'ON (Snaps to Candle OHLC)' : 'OFF'}`}
            >
                <Magnet className="w-3.5 h-3.5" />
            </button>

            {/* Stay in Drawing Mode */}
            <button
                onClick={onToggleStayInMode}
                className="w-7 h-7 rounded-md flex items-center justify-center border transition-colors hover:text-[var(--text-primary)]"
                style={btnStyle(stayInMode)}
                title={`Stay in Drawing Mode: ${stayInMode ? 'ON' : 'OFF'}`}
            >
                <Repeat className="w-3.5 h-3.5" />
            </button>

            {/* Lock All */}
            <button
                onClick={onToggleLocked}
                className="w-7 h-7 rounded-md flex items-center justify-center border transition-colors hover:text-[var(--text-primary)]"
                style={btnStyle(locked, '#f59e0b')}
                title={locked ? 'Unlock Drawings' : 'Lock All Drawings'}
            >
                {locked ? <Lock className="w-3.5 h-3.5" /> : <Unlock className="w-3.5 h-3.5" />}
            </button>

            {/* Hide / Show All */}
            <button
                onClick={onToggleHidden}
                className="w-7 h-7 rounded-md flex items-center justify-center border transition-colors hover:text-[var(--text-primary)]"
                style={btnStyle(hidden)}
                title={hidden ? 'Show All Drawings' : 'Hide All Drawings'}
            >
                {hidden ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
            </button>

            {/* Delete Selected or Clear All */}
            <button
                onClick={() => {
                    if (hasSelection) onDeleteSelected();
                    else if (drawingCount > 0) onClearAll();
                }}
                disabled={!hasSelection && drawingCount === 0}
                className="w-7 h-7 rounded-md flex items-center justify-center border border-transparent transition-colors disabled:opacity-30 hover:text-[var(--accent-danger)]"
                style={{ color: hasSelection ? 'var(--accent-danger)' : 'var(--text-muted)' }}
                title={
                    hasSelection
                        ? 'Delete Selected Drawing (Del)'
                        : drawingCount > 0
                            ? `Clear All Drawings (${drawingCount})`
                            : 'No Drawings'
                }
            >
                <Trash2 className="w-3.5 h-3.5" />
            </button>
        </div>
    );
};

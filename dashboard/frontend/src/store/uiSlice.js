/**
 * UI Slice - Workspace layout & chart preferences
 */

import { createSlice } from '@reduxjs/toolkit';

const TIMEFRAMES = ['1m', '5m', '15m', '1h', '4h', '1d'];

const getInitialDrawerState = () => {
    if (typeof window !== 'undefined') {
        return window.innerWidth >= 1180;
    }
    return true;
};

const initialState = {
    viewTimeframe: '15m',
    lookbackDays: 7, // Configurable 1..365 days historical window
    chartType: 'candlestick', // 'candlestick' | 'line' | 'area'
    selectedIndicator: 'none', // 'none' | 'rsi' | 'macd' | 'squeeze'
    timeframes: TIMEFRAMES,
    chartVisibleRange: null,
    executionMode: 'local', // 'local' | 'alpaca_paper'

    // Flexible workspace controls
    rightDrawerOpen: getInitialDrawerState(),
    bottomPanelCollapsed: false,
    bottomTab: 'split', // 'split' | 'positions' | 'history' | 'indicators'
    commandPaletteOpen: false,
};

const uiSlice = createSlice({
    name: 'ui',
    initialState,
    reducers: {
        setViewTimeframe: (state, action) => {
            if (TIMEFRAMES.includes(action.payload)) {
                state.viewTimeframe = action.payload;
            }
        },
        setLookbackDays: (state, action) => {
            const val = Number(action.payload);
            if (Number.isFinite(val)) {
                state.lookbackDays = Math.max(1, Math.min(365, Math.round(val)));
            }
        },
        setExecutionMode: (state, action) => {
            if (['local', 'alpaca_paper'].includes(action.payload)) {
                state.executionMode = action.payload;
            }
        },
        setChartType: (state, action) => {
            if (['candlestick', 'line', 'area'].includes(action.payload)) {
                state.chartType = action.payload;
            }
        },
        setSelectedIndicator: (state, action) => {
            state.selectedIndicator = action.payload;
        },
        setChartVisibleRange: (state, action) => {
            state.chartVisibleRange = action.payload;
        },
        toggleRightDrawer: (state) => {
            state.rightDrawerOpen = !state.rightDrawerOpen;
        },
        setRightDrawerOpen: (state, action) => {
            state.rightDrawerOpen = Boolean(action.payload);
        },
        toggleBottomPanel: (state) => {
            state.bottomPanelCollapsed = !state.bottomPanelCollapsed;
        },
        setBottomTab: (state, action) => {
            state.bottomTab = action.payload;
            if (state.bottomPanelCollapsed) {
                state.bottomPanelCollapsed = false;
            }
        },
        setCommandPaletteOpen: (state, action) => {
            state.commandPaletteOpen = Boolean(action.payload);
        },
    },
});

export const {
    setViewTimeframe,
    setLookbackDays,
    setExecutionMode,
    setChartType,
    setSelectedIndicator,
    setChartVisibleRange,
    toggleRightDrawer,
    setRightDrawerOpen,
    toggleBottomPanel,
    setBottomTab,
    setCommandPaletteOpen,
} = uiSlice.actions;

export const selectViewTimeframe = (state) => state.ui.viewTimeframe;
export const selectLookbackDays = (state) => state.ui.lookbackDays;
export const selectExecutionMode = (state) => state.ui.executionMode;
export const selectChartType = (state) => state.ui.chartType;
export const selectSelectedIndicator = (state) => state.ui.selectedIndicator;
export const selectTimeframes = (state) => state.ui.timeframes;
export const selectRightDrawerOpen = (state) => state.ui.rightDrawerOpen;
export const selectBottomPanelCollapsed = (state) => state.ui.bottomPanelCollapsed;
export const selectBottomTab = (state) => state.ui.bottomTab;
export const selectCommandPaletteOpen = (state) => state.ui.commandPaletteOpen;

export default uiSlice.reducer;

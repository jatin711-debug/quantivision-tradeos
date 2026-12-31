/**
 * Trading Slice - WebSocket data and trading state
 * 
 * Supports both Crypto and Stocks markets via marketType toggle.
 */

import { createSlice, createSelector } from '@reduxjs/toolkit';

const initialState = {
    // Connection
    connected: false,
    lastUpdate: null,

    // Market type: 'crypto' or 'stocks'
    marketType: 'crypto',
    marketOpen: true,  // For stocks market hours

    // Global stats
    capital: 0,
    initialCapital: 0,
    totalPnl: 0,
    totalFees: 0,
    netPnl: 0,
    winRate: 0,
    profitFactor: 0,
    totalTrades: 0,
    openPositions: 0,

    // Institutional risk & kill-switch telemetry
    grossExposure: 0,
    drawdownPct: 0,
    dailyPnlPct: 0,
    maxDrawdownLimitPct: 10,
    maxDailyLossLimitPct: 3,
    killSwitchActive: false,
    killSwitchReason: '',
    equityCurve: [],

    // Rate limiting
    tradesInWindow: 0,
    canTrade: true,
    nextTradeIn: 0,

    // Active symbol
    activeSymbol: 'BTCUSDT',

    // Coins/Stocks data - keyed by symbol
    coins: {},

    // Recent trades (all coins/stocks)
    trades: [],
};

const tradingSlice = createSlice({
    name: 'trading',
    initialState,
    reducers: {
        setConnected: (state, action) => {
            state.connected = action.payload;
        },

        // Main update from WebSocket
        updateFromWebSocket: (state, action) => {
            const data = action.payload;

            state.lastUpdate = data.timestamp;
            state.connected = data.connected;
            state.activeSymbol = data.active_symbol;

            // Global stats
            state.capital = data.capital ?? state.capital;
            state.initialCapital = data.initial_capital ?? state.initialCapital;
            state.totalPnl = data.total_pnl;
            state.totalFees = data.total_fees;
            state.netPnl = data.net_pnl;
            state.winRate = data.win_rate;
            state.profitFactor = data.profit_factor ?? 0;
            state.totalTrades = data.total_trades;
            state.openPositions = data.open_positions;

            // Institutional risk telemetry
            state.grossExposure = data.gross_exposure ?? 0;
            state.drawdownPct = data.drawdown_pct ?? 0;
            state.dailyPnlPct = data.daily_pnl_pct ?? 0;
            state.maxDrawdownLimitPct = data.max_drawdown_limit_pct ?? 10;
            state.maxDailyLossLimitPct = data.max_daily_loss_limit_pct ?? 3;
            state.killSwitchActive = Boolean(data.kill_switch_active);
            state.killSwitchReason = data.kill_switch_reason || '';
            state.equityCurve = data.equity_curve || [];

            // Rate limiting
            state.tradesInWindow = data.trades_in_window;
            state.canTrade = data.can_trade;
            state.nextTradeIn = data.next_trade_in;

            // Market status (for stocks)
            state.marketOpen = data.market_open ?? true;

            // Coins/Stocks - handle both 'coins' and 'stocks' keys from server
            state.coins = data.coins || data.stocks || {};

            // Trades
            state.trades = data.trades;
        },

        setActiveSymbol: (state, action) => {
            state.activeSymbol = action.payload;
        },

        setMarketType: (state, action) => {
            state.marketType = action.payload;
            // Reset state when switching markets
            state.connected = false;
            state.coins = {};
            state.trades = [];
            state.activeSymbol = action.payload === 'stocks' ? 'AAPL' : 'BTCUSDT';
        },
    },
});

export const {
    setConnected,
    updateFromWebSocket,
    setActiveSymbol,
    setMarketType,
} = tradingSlice.actions;

// Base selectors (simple property access - no memoization needed)
export const selectConnected = (state) => state.trading.connected;
export const selectActiveSymbol = (state) => state.trading.activeSymbol;
export const selectCoins = (state) => state.trading.coins;
export const selectTrades = (state) => state.trading.trades;
export const selectMarketType = (state) => state.trading.marketType;
export const selectMarketOpen = (state) => state.trading.marketOpen;

// Memoized selectors (return derived/computed values)
export const selectActiveCoinData = createSelector(
    [selectActiveSymbol, selectCoins],
    (symbol, coins) => coins[symbol] || {}
);

export const selectGlobalStats = createSelector(
    [(state) => state.trading],
    (trading) => ({
        capital: trading.capital,
        initialCapital: trading.initialCapital,
        totalPnl: trading.totalPnl,
        totalFees: trading.totalFees,
        netPnl: trading.netPnl,
        winRate: trading.winRate,
        profitFactor: trading.profitFactor,
        totalTrades: trading.totalTrades,
        openPositions: trading.openPositions,
        grossExposure: trading.grossExposure,
        drawdownPct: trading.drawdownPct,
        dailyPnlPct: trading.dailyPnlPct,
        maxDrawdownLimitPct: trading.maxDrawdownLimitPct,
        maxDailyLossLimitPct: trading.maxDailyLossLimitPct,
        killSwitchActive: trading.killSwitchActive,
        killSwitchReason: trading.killSwitchReason,
        equityCurve: trading.equityCurve,
        tradesInWindow: trading.tradesInWindow,
        canTrade: trading.canTrade,
        nextTradeIn: trading.nextTradeIn,
    })
);

export default tradingSlice.reducer;


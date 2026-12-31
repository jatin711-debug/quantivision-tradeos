/**
 * Trading Slice - WebSocket data and trading state
 * Supports both Crypto and US Equities with jitter-free client symbol selection.
 */

import { createSlice, createSelector } from '@reduxjs/toolkit';

const initialState = {
    connected: false,
    lastUpdate: null,
    engineName: 'NautilusTrader-Hybrid',

    marketType: 'crypto',
    marketOpen: true,

    capital: 0,
    initialCapital: 0,
    totalPnl: 0,
    realizedPnl: 0,
    unrealizedPnl: 0,
    totalFees: 0,
    netPnl: 0,
    winRate: 0,
    profitFactor: 0,
    totalTrades: 0,
    openPositions: 0,

    grossExposure: 0,
    drawdownPct: 0,
    dailyPnlPct: 0,
    maxDrawdownLimitPct: 10,
    maxDailyLossLimitPct: 3,
    killSwitchActive: false,
    killSwitchReason: '',
    autoTradeEnabled: null,
    automation: null,
    decisions: [],
    serverTime: null,
    equityCurve: [],

    tradesInWindow: 0,
    canTrade: false,

    activeSymbol: 'BTCUSDT',
    coins: {},
    trades: [],
};

const tradingSlice = createSlice({
    name: 'trading',
    initialState,
    reducers: {
        setConnected: (state, action) => {
            state.connected = action.payload;
            if (!action.payload) {
                state.autoTradeEnabled = null;
                state.automation = null;
                state.canTrade = false;
                state.lastUpdate = null;
            }
        },

        updateFromWebSocket: (state, action) => {
            const data = action.payload;
            if (!data || (data.market_type && data.market_type !== state.marketType)) return;
            if (data.delta && !state.lastUpdate) return;

            state.lastUpdate = data.timestamp;
            state.connected = Boolean(data.connected);
            state.engineName = data.engine || state.engineName;

            const incoming = data.coins || data.stocks || {};
            if (data.delta) {
                for (const symbol of data.removed_symbols || []) delete state.coins[symbol];
                for (const [symbol, quote] of Object.entries(incoming)) {
                    if (quote.candles_delta && state.coins[symbol]) {
                        const existing = state.coins[symbol].candles;
                        // Deltas include the final replacement of a forming
                        // candle, even if the next one is already underway.
                        if (quote.candles.length) {
                            const first = quote.candles[0].timestamp;
                            while (existing.length && existing.at(-1).timestamp >= first) existing.pop();
                            existing.push(...quote.candles);
                            if (existing.length > 1500) existing.splice(0, existing.length - 1500);
                        }
                        state.coins[symbol] = { ...quote, candles: existing };
                    } else {
                        state.coins[symbol] = quote;
                    }
                }
            } else {
                state.coins = incoming;
            }
            const nextCoins = state.coins;

            // Preserve the user's chosen symbol if it exists in this market's feed
            // so in-flight 1s broadcasts never snap the chart back to an older symbol.
            const coinKeys = Object.keys(nextCoins);
            if (!state.activeSymbol || !nextCoins[state.activeSymbol]) {
                if (data.active_symbol && nextCoins[data.active_symbol]) {
                    state.activeSymbol = data.active_symbol;
                } else if (coinKeys.length > 0) {
                    state.activeSymbol = coinKeys[0];
                }
            }

            state.capital = data.capital ?? state.capital;
            state.initialCapital = data.initial_capital ?? state.initialCapital;
            state.totalPnl = data.total_pnl ?? 0;
            state.realizedPnl = data.realized_pnl ?? 0;
            state.unrealizedPnl = data.unrealized_pnl ?? 0;
            state.totalFees = data.total_fees ?? 0;
            state.netPnl = data.net_pnl ?? data.total_pnl ?? 0;
            state.winRate = data.win_rate ?? 0;
            state.profitFactor = data.profit_factor ?? 0;
            state.totalTrades = data.total_trades ?? 0;
            state.openPositions = data.open_positions ?? 0;

            state.grossExposure = data.gross_exposure ?? 0;
            state.drawdownPct = data.drawdown_pct ?? 0;
            state.dailyPnlPct = data.daily_pnl_pct ?? 0;
            state.maxDrawdownLimitPct = data.max_drawdown_limit_pct ?? 10;
            state.maxDailyLossLimitPct = data.max_daily_loss_limit_pct ?? 3;
            state.killSwitchActive = Boolean(data.kill_switch_active);
            state.killSwitchReason = data.kill_switch_reason || '';
            state.autoTradeEnabled = state.connected && typeof data.auto_trade_enabled === 'boolean'
                ? data.auto_trade_enabled : null;
            state.automation = data.automation ?? null;
            state.serverTime = data.server_time ?? null;
            if (!data.keep_decisions) state.decisions = data.decisions || [];
            if (!data.keep_equity_curve) state.equityCurve = data.equity_curve || [];

            state.tradesInWindow = data.trades_in_window ?? 0;
            state.canTrade = state.connected && (data.can_trade ?? false);
            state.marketOpen = data.market_open ?? true;

            if (!data.keep_trades) state.trades = data.trades || [];
        },

        setActiveSymbol: (state, action) => {
            state.activeSymbol = action.payload;
        },

        setMarketType: (state, action) => {
            if (state.marketType === action.payload) return;
            Object.assign(state, initialState, { marketType: action.payload });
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

export const selectConnected = (state) => state.trading.connected;
export const selectActiveSymbol = (state) => state.trading.activeSymbol;
export const selectCoins = (state) => state.trading.coins;
export const selectTrades = (state) => state.trading.trades;
export const selectMarketType = (state) => state.trading.marketType;
export const selectMarketOpen = (state) => state.trading.marketOpen;

export const selectActiveCoinData = createSelector(
    [selectActiveSymbol, selectCoins],
    (symbol, coins) => coins[symbol] || {}
);

export const selectAllPositions = createSelector([selectCoins], (coins) => {
    const list = [];
    for (const [sym, data] of Object.entries(coins || {})) {
        const positions = data?.positions || [];
        for (const p of positions) {
            list.push({ ...p, symbol: p.symbol || sym, current_price: data.price || 0 });
        }
    }
    return list;
});

export const selectGlobalStats = createSelector(
    [(state) => state.trading],
    (trading) => ({
        capital: trading.capital,
        initialCapital: trading.initialCapital,
        totalPnl: trading.totalPnl,
        realizedPnl: trading.realizedPnl,
        unrealizedPnl: trading.unrealizedPnl,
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
        autoTradeEnabled: trading.autoTradeEnabled,
        equityCurve: trading.equityCurve,
        tradesInWindow: trading.tradesInWindow,
        canTrade: trading.canTrade,
        automation: trading.automation,
        lastUpdate: trading.lastUpdate,
        engineName: trading.engineName,
    })
);

export default tradingSlice.reducer;

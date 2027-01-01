/**
 * WebSocket Hook with Redux Integration
 * 
 * Connects to a market's live feed and dispatches updates to the Redux store.
 * Switching market closes the old feed and opens the new one.
 */

import { useEffect, useRef, useCallback } from 'react';
import { useDispatch } from 'react-redux';
import { feedConnection } from '../api/client';
import { setConnected, updateFromWebSocket } from '../store/tradingSlice';

export const useWebSocket = (market) => {
    const dispatch = useDispatch();
    const wsRef = useRef(null);
    const reconnectTimeoutRef = useRef(null);
    const reconnectAttempts = useRef(0);
    const marketRef = useRef(market);

    const disconnect = useCallback(() => {
        if (reconnectTimeoutRef.current) {
            clearTimeout(reconnectTimeoutRef.current);
            reconnectTimeoutRef.current = null;
        }
        if (wsRef.current) {
            wsRef.current.close();
            wsRef.current = null;
        }
        dispatch(setConnected(false));
    }, [dispatch]);

    const connect = useCallback(() => {
        // Clear any existing connection
        if (wsRef.current) {
            wsRef.current.close();
        }

        const { url, protocols } = feedConnection(marketRef.current);
        const ws = new WebSocket(url, protocols);
        wsRef.current = ws;
        let initialized = false;
        let watchdog;
        const expectFrame = () => {
            clearTimeout(watchdog);
            watchdog = setTimeout(() => {
                if (wsRef.current !== ws) return;
                dispatch(setConnected(false));
                ws.close();
            }, 10000);
        };
        expectFrame();

        ws.onclose = () => {
            clearTimeout(watchdog);

            // Only reconnect if we're still supposed to be connected to this feed
            if (wsRef.current === ws) {
                dispatch(setConnected(false));
                const delay = Math.min(1000 * Math.pow(2, reconnectAttempts.current), 30000);
                reconnectAttempts.current += 1;
                console.log(`🔄 WebSocket disconnected. Reconnecting in ${delay / 1000}s...`);
                reconnectTimeoutRef.current = setTimeout(connect, delay);
            }
        };

        ws.onerror = (error) => {
            console.error('❌ WebSocket error:', error);
        };

        ws.onmessage = (event) => {
            if (wsRef.current !== ws || ws.readyState !== WebSocket.OPEN) return;
            try {
                const payload = JSON.parse(event.data);
                if (!initialized && payload.delta) throw new Error('Missing full dashboard snapshot');
                dispatch(updateFromWebSocket(payload));
                initialized = true;
                reconnectAttempts.current = 0;
                expectFrame();
            } catch (e) {
                console.error('Failed to parse WebSocket message:', e);
                // A dropped delta invalidates the local history. Reconnect for a new baseline.
                dispatch(setConnected(false));
                ws.close();
            }
        };
    }, [dispatch]);

    // Handle market changes
    useEffect(() => {
        if (market !== marketRef.current) {
            disconnect();
            marketRef.current = market;
            reconnectAttempts.current = 0;
        }
        connect();

        return () => {
            disconnect();
        };
    }, [market, connect, disconnect]);

    const sendMessage = useCallback((msg) => {
        if (wsRef.current?.readyState === WebSocket.OPEN) {
            wsRef.current.send(JSON.stringify(msg));
        }
    }, []);

    return { sendMessage, disconnect };
};


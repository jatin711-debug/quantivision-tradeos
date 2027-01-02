import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
    plugins: [react()],
    server: {
        port: 5173,
        // The API listens on 127.0.0.1. "localhost" can resolve to ::1 first.
        proxy: {
            '/ws': {
                target: 'ws://127.0.0.1:8000',
                ws: true,
            },
            '/api': {
                target: 'http://127.0.0.1:8000',
            },
        },
    },
    build: {
        rollupOptions: {
            output: {
                manualChunks: {
                    'vendor-react': ['react', 'react-dom', 'react-redux', '@reduxjs/toolkit'],
                    'vendor-charts': ['lightweight-charts'],
                    'vendor-recharts': ['recharts'],
                    'vendor-icons': ['lucide-react'],
                },
            },
        },
    },
})

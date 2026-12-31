/**
 * Theme Store — Supports 'black' (Noir/Silver), 'dark' (Slate), and 'light'
 */

import { createSlice } from '@reduxjs/toolkit';

const THEMES = ['black', 'dark', 'light'];

const getInitialTheme = () => {
    if (typeof window !== 'undefined') {
        const saved = localStorage.getItem('theme');
        if (saved && THEMES.includes(saved)) return saved;
    }
    return 'black';
};

const initialState = {
    theme: getInitialTheme(),
};

const themeSlice = createSlice({
    name: 'theme',
    initialState,
    reducers: {
        toggleTheme: (state) => {
            const idx = THEMES.indexOf(state.theme);
            state.theme = THEMES[(idx + 1) % THEMES.length];
            if (typeof window !== 'undefined') {
                localStorage.setItem('theme', state.theme);
                document.documentElement.setAttribute('data-theme', state.theme);
            }
        },
        setTheme: (state, action) => {
            if (!THEMES.includes(action.payload)) return;
            state.theme = action.payload;
            if (typeof window !== 'undefined') {
                localStorage.setItem('theme', state.theme);
                document.documentElement.setAttribute('data-theme', state.theme);
            }
        },
    },
});

export const { toggleTheme, setTheme } = themeSlice.actions;
export const selectTheme = (state) => state.theme.theme;
export default themeSlice.reducer;

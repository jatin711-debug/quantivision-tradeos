use crossterm::event::{KeyCode, KeyEvent, KeyModifiers};
use std::collections::VecDeque;

const COMMANDS: &[&str] = &[
    "desk",
    "markets",
    "depth",
    "backtest",
    "portfolio",
    "alpaca",
    "gpu",
    "auto",
    "automation",
    "crypto",
    "stocks",
    "symbol",
    "tf",
    "days",
    "fc",
    "forecast",
    "risk",
    "ledger",
    "refresh",
    "candles",
    "line",
    "ema",
    "fib",
    "vwap",
    "bb",
    "vp",
    "overlay",
    "osc",
    "grid",
    "theme",
    "sort",
    "alert",
    "alerts",
    "exec",
    "buy",
    "short",
    "close",
    "kill",
    "reset-kill",
    "help",
    "quit",
];

#[derive(Default)]
pub struct Prompt {
    pub active: bool,
    pub text: String,
    pub cursor: usize, // UTF-8 byte boundary
    history: VecDeque<String>,
    recall: Option<usize>,
    draft: String,
}

impl Prompt {
    pub fn open(&mut self, text: &str) {
        self.active = true;
        self.recall = None;
        self.replace(text.to_string());
    }

    fn replace(&mut self, text: String) {
        self.cursor = text.len();
        self.text = text;
    }

    pub fn suggestion<'a>(&self, symbols: impl Iterator<Item = &'a String>) -> Option<&'a str> {
        if self.text.is_empty() || self.text.contains(' ') {
            return None;
        }
        let needle = self.text.to_ascii_lowercase();
        symbols
            .map(String::as_str)
            .chain(COMMANDS.iter().copied())
            .filter_map(|word| {
                let lower = word.to_ascii_lowercase();
                let mut chars = lower.chars();
                if !needle.chars().all(|wanted| chars.any(|c| c == wanted)) {
                    return None;
                }
                Some((!lower.starts_with(&needle), word.len(), word))
            })
            .min()
            .map(|(_, _, word)| word)
    }

    pub fn complete(&mut self, word: &str) {
        self.replace(format!("{word} "));
        self.recall = None;
    }

    pub fn handle(&mut self, key: KeyEvent) -> Option<String> {
        match key.code {
            KeyCode::Esc => self.active = false,
            KeyCode::Enter => {
                self.active = false;
                let input = self.text.trim().to_owned();
                if !input.is_empty() && self.history.front() != Some(&input) {
                    self.history.push_front(input.clone());
                    self.history.truncate(50);
                }
                return Some(input);
            }
            KeyCode::Up if !self.history.is_empty() => {
                if self.recall.is_none() {
                    self.draft.clone_from(&self.text);
                }
                let i = self
                    .recall
                    .map_or(0, |i| (i + 1).min(self.history.len() - 1));
                self.recall = Some(i);
                self.replace(self.history[i].clone());
            }
            KeyCode::Down => {
                if let Some(i) = self.recall {
                    self.recall = i.checked_sub(1);
                    self.replace(
                        self.recall
                            .map_or_else(|| self.draft.clone(), |i| self.history[i].clone()),
                    );
                }
            }
            KeyCode::Home => self.cursor = 0,
            KeyCode::End => self.cursor = self.text.len(),
            KeyCode::Left | KeyCode::Backspace if self.cursor > 0 => {
                let i = self.text[..self.cursor]
                    .char_indices()
                    .next_back()
                    .unwrap()
                    .0;
                if key.code == KeyCode::Backspace {
                    self.text.remove(i);
                }
                self.cursor = i;
            }
            KeyCode::Right if self.cursor < self.text.len() => {
                self.cursor += self.text[self.cursor..].chars().next().unwrap().len_utf8();
            }
            KeyCode::Delete if self.cursor < self.text.len() => {
                self.text.remove(self.cursor);
            }
            KeyCode::Char('u') if key.modifiers.contains(KeyModifiers::CONTROL) => {
                self.replace(String::new())
            }
            KeyCode::Char(c)
                if !c.is_control()
                    && self.text.len() < 512
                    && !key
                        .modifiers
                        .intersects(KeyModifiers::CONTROL | KeyModifiers::ALT) =>
            {
                self.text.insert(self.cursor, c);
                self.cursor += c.len_utf8();
                self.recall = None;
            }
            _ => {}
        }
        None
    }
}

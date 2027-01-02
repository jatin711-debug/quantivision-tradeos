"""
A diversified daily portfolio of index funds, bitcoin and ether.

- `rules`       published trading rules, prices in and weights out
- `definition`  the sleeves, their capital and the combined target weights
- `data`        daily prices aligned to one calendar
- `simulator`   backtest net of costs, next to the same assets held untimed

`live.book_executor` trades the same target weights on Alpaca. The evidence
behind it, including what failed, is in docs/strategy_validation.md.
"""

from nautilus_engine.book.data import BookDataError, BookPrices, load_book_prices
from nautilus_engine.book.definition import BookMode, target_weights
from nautilus_engine.book.simulator import BookRun, backtest_book

__all__ = [
    "BookDataError",
    "BookMode",
    "BookPrices",
    "BookRun",
    "backtest_book",
    "load_book_prices",
    "target_weights",
]

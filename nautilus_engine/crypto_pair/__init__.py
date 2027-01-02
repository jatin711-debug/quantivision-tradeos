"""
Two long-short strategies on the 50 most traded perpetual futures, held together.

- `rules`  taker flow and funding, market data in and weights out
- `data`   daily candles and funding for every eligible market

`live.pair_executor` trades the weights in a local paper account. There is no
way to trade them with real money: the evidence in docs/strategy_validation.md
is promising but not proven, and the paper account exists to settle it.
"""

from nautilus_engine.crypto_pair.data import load_pair_market
from nautilus_engine.crypto_pair.rules import PairMarket, pair_weights

__all__ = ["PairMarket", "load_pair_market", "pair_weights"]

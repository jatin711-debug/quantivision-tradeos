"""
Trading rules with no venue or I/O dependencies.

Backtests, the live Nautilus node, the paper ledger and the broker rebalancers
all import their rules from here:

- `signals`     the decision contract every strategy emits
- `sizing`      ATR brackets and risk-based quantities
- `exits`       stop, target, trailing and time-stop management
- `costs`       round-trip cost estimates and the fee-edge gate
- `risk`        drawdown and daily-loss breakers, loss cooldowns
- `allocation`  cross-sectional ranking and portfolio weights
"""

from nautilus_engine.trading.costs import clears_costs, reward_bps, round_trip_cost_bps
from nautilus_engine.trading.exits import BracketState, ExitPolicy, ExitReason
from nautilus_engine.trading.risk import Breach, BreachKind, EquityMonitor, loss_cooldown_bars
from nautilus_engine.trading.signals import SignalDecision
from nautilus_engine.trading.sizing import EntryBracket, effective_atr, entry_bracket, risk_sized_quantity

__all__ = [
    "Breach",
    "BreachKind",
    "BracketState",
    "EntryBracket",
    "EquityMonitor",
    "ExitPolicy",
    "ExitReason",
    "SignalDecision",
    "clears_costs",
    "effective_atr",
    "entry_bracket",
    "loss_cooldown_bars",
    "reward_bps",
    "risk_sized_quantity",
    "round_trip_cost_bps",
]

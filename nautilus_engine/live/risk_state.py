"""
Equity peaks and daily baselines of live broker accounts, kept across restarts.

Rebalances run as separate processes, often once a day. Without a record on
disk each run would take its own starting equity as the peak and no drawdown
would ever be seen.
"""

from __future__ import annotations

import json
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from nautilus_engine.config import RiskGuardrailConfig
from nautilus_engine.trading.risk import EquityMonitor


class LiveRiskState:
    """JSON file with one record per broker account."""

    def __init__(self, path: Path, risk: RiskGuardrailConfig):
        self.path = Path(path)
        self.risk = risk

    def observe(
        self,
        account: str,
        equity: float,
        *,
        day_start_equity: Optional[float] = None,
        today: Optional[date] = None,
    ) -> EquityMonitor:
        """
        Record the account's equity and return its monitor.

        Pass `day_start_equity` when the broker reports yesterday's close.
        Otherwise the last equity seen yesterday is the day's baseline, so that
        a loss overnight still counts.
        """
        day = today or datetime.now(timezone.utc).date()
        records = self.load()
        record = records.get(account, {})

        baseline = day_start_equity or _daily_baseline(record, equity, day)
        monitor = EquityMonitor(self.risk.max_drawdown_pct, self.risk.max_daily_loss_pct, equity=equity)
        monitor.peak_equity = max(record.get("peak_equity", 0.0), equity)
        monitor.day = day.isoformat()
        monitor.day_start_equity = baseline

        records[account] = {
            "peak_equity": monitor.peak_equity,
            "day": monitor.day,
            "day_start_equity": baseline,
            "last_equity": equity,
        }
        self._save(records)
        return monitor

    def reset(self, account: str) -> bool:
        """Forget an account. The next rebalance starts a new baseline."""
        records = self.load()
        if records.pop(account, None) is None:
            return False
        self._save(records)
        return True

    def load(self) -> Dict[str, Dict[str, Any]]:
        """
        All records. A damaged file raises: starting over silently would
        switch the drawdown limit off.
        """
        if not self.path.exists():
            return {}
        try:
            records = json.loads(self.path.read_text())
        except ValueError as exc:
            raise RuntimeError(f"Cannot read live risk state {self.path}: {exc}") from exc
        if not isinstance(records, dict):
            raise RuntimeError(f"Cannot read live risk state {self.path}: not a JSON object")
        return records

    def _save(self, records: Dict[str, Dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name(f"{self.path.name}.{os.getpid()}.tmp")
        temporary.write_text(json.dumps(records, indent=2))
        os.replace(temporary, self.path)


def _daily_baseline(record: Dict[str, Any], equity: float, day: date) -> float:
    if not record:
        return equity
    recorded = date.fromisoformat(record["day"])
    if recorded == day:
        return record["day_start_equity"]
    return record["last_equity"] if day - recorded <= timedelta(days=1) else equity

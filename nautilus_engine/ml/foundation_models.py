"""
Probabilistic price forecasts from pretrained time-series models.

Runs Amazon Chronos-3 and Google TimesFM 3.0 on whatever hardware is present and
falls back to a causal statistical cone when they are not installed, so callers
always get a result. The fallback is marked with `is_fallback=True`.

- `detect_hardware_profile` picks the checkpoint size and context length from the
  available GPU memory. Below 3.5 GB the two models take turns on the GPU.
- Chronos-3 is Apache-2.0. TimesFM 3.0 is licensed for non-commercial use only.
  Every result names the licences of the models that produced it in `license`, and
  `commercial_use` is False as soon as one of them forbids commercial use.
"""

from __future__ import annotations

import gc
import importlib.util
import logging
import math
import time
from dataclasses import asdict, dataclass, replace
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from nautilus_engine.timeframes import timeframe_seconds

logger = logging.getLogger(__name__)

CHRONOS3_MODELS: Dict[str, Dict[str, Any]] = {
    "tiny": {"hf_id": "amazon/chronos-3-tiny", "params_m": 25, "vram_gb_fp16": 0.15, "license": "Apache-2.0"},
    "mini": {"hf_id": "amazon/chronos-3-mini", "params_m": 46, "vram_gb_fp16": 0.25, "license": "Apache-2.0"},
    "small": {"hf_id": "amazon/chronos-3-small", "params_m": 156, "vram_gb_fp16": 0.55, "license": "Apache-2.0"},
    "base": {"hf_id": "amazon/chronos-3-base", "params_m": 473, "vram_gb_fp16": 1.35, "license": "Apache-2.0"},
    "large": {"hf_id": "amazon/chronos-3-large", "params_m": 1500, "vram_gb_fp16": 3.50, "license": "Apache-2.0"},
}

TIMESFM_MODELS: Dict[str, Dict[str, Any]] = {
    "3.0": {"hf_id": "google/timesfm-3.0-pytorch", "params_m": 330, "vram_gb_fp16": 1.35, "license": "TimesFM Non-Commercial v1.0"},
}

COMMERCIAL_LICENSES = frozenset({"Apache-2.0", "Built-in"})
QUANTILES = (0.1, 0.25, 0.5, 0.75, 0.9)
GPU_INSTALL_HINT = "run pip install -r requirements-gpu.txt"

Bands = Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]


@dataclass(frozen=True)
class ModelForecast:
    """Price quantiles from one model, or the average of several."""

    bands: Bands                        # q10, q25, q50, q75, q90 per future bar
    model: str
    licenses: Tuple[str, ...]
    horizon_max: Optional[float] = None  # Chronos-3 forecasts the extremes directly
    horizon_min: Optional[float] = None

    @property
    def commercial_use(self) -> bool:
        return COMMERCIAL_LICENSES.issuperset(self.licenses)


def _average(parts: Sequence[ModelForecast]) -> ModelForecast:
    first = parts[0]
    if len(parts) == 1:
        return first
    return ModelForecast(
        bands=tuple(np.mean([part.bands for part in parts], axis=0)),
        model=" + ".join(part.model for part in parts),
        licenses=tuple(dict.fromkeys(name for part in parts for name in part.licenses)),
        horizon_max=next((p.horizon_max for p in parts if p.horizon_max is not None), None),
        horizon_min=next((p.horizon_min for p in parts if p.horizon_min is not None), None),
    )


@dataclass
class HardwareProfile:
    device: str                         # "cuda" | "mps" | "cpu"
    gpu_name: str
    vram_gb: float
    low_vram_mode: bool                 # True when the two models must take turns in memory
    torch_installed: bool
    chronos_installed: bool
    timesfm_installed: bool
    recommended_chronos_size: str       # "tiny" | "mini" | "small" | "base" | "large"
    recommended_timesfm_version: str    # "3.0"
    recommended_max_context: int

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class FoundationForecastResult:
    """Unified probabilistic forecast & institutional risk/alpha output."""

    symbol: str
    timeframe: str
    horizon: int
    model_requested: str                # "chronos3" | "timesfm" | "ensemble"
    model_used: str                     # Actual checkpoint or fallback name
    license: str
    commercial_use: bool                # False when any contributing model forbids it
    backend_device: str
    is_fallback: bool
    fallback_reason: str
    latency_ms: float
    last_price: float
    timestamps: List[int]               # Projected future Unix seconds
    q10: List[float]
    q25: List[float]
    q50: List[float]
    q75: List[float]
    q90: List[float]
    horizon_max_q90: float
    horizon_min_q10: float
    expected_return_pct: float          # (q50[-1] - last) / last * 100
    uncertainty_pct: float              # (q90[-1] - q10[-1]) / last * 100
    risk_adjusted_score: float          # (q50[-1] - last) / (q90[-1] - q10[-1])
    tail_skew: float                    # ((q90 - q50) - (q50 - q10)) / (q90 - q10)
    suggested_position_scale: float     # [0.25, 1.0] inverse-uncertainty sizing factor
    suggested_sl: float                 # Probabilistic downside bound (min q10)
    suggested_tp: float                 # Probabilistic upside bound (max q90)
    context_note: str = ""
    text_steering_applied: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _has_module(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except Exception:
        return False


def detect_hardware_profile() -> HardwareProfile:
    """Detect local NVIDIA CUDA / Apple MPS / CPU & VRAM and select safe model defaults."""
    torch_ok = _has_module("torch")
    chronos_ok = _has_module("chronos")
    timesfm_ok = _has_module("timesfm") or _has_module("timesfm3")

    device = "cpu"
    gpu_name = "CPU"
    vram_gb = 0.0

    if torch_ok:
        try:
            import torch

            if torch.cuda.is_available():
                device = "cuda"
                props = torch.cuda.get_device_properties(0)
                gpu_name = str(props.name)
                vram_gb = round(float(props.total_memory) / (1024 ** 3), 2)
            elif hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
                device = "mps"
                gpu_name = "Apple Silicon (MPS)"
                vram_gb = 8.0
        except Exception as exc:
            logger.debug("PyTorch hardware detection warning: %s", exc)

    if device == "cuda":
        if vram_gb <= 5.5:
            # 4 GB NVIDIA sweet spot: keep Chronos-3 Base (473M, ~950 MB fp16) +
            # TimesFM 3.0 (330M, ~1.3 GB) both hot in VRAM (~2.3 GB total < 4 GB)
            rec_chronos = "base"
            rec_ctx = 512
            low_vram = vram_gb < 3.5
        elif vram_gb <= 10.5:
            rec_chronos = "base"
            rec_ctx = 1024
            low_vram = False
        else:
            rec_chronos = "large"
            rec_ctx = 2048
            low_vram = False
    elif device == "mps":
        rec_chronos = "base"
        rec_ctx = 1024
        low_vram = False
    else:
        rec_chronos = "mini"
        rec_ctx = 512
        low_vram = True

    return HardwareProfile(
        device=device,
        gpu_name=gpu_name,
        vram_gb=vram_gb,
        low_vram_mode=low_vram,
        torch_installed=torch_ok,
        chronos_installed=chronos_ok,
        timesfm_installed=timesfm_ok,
        recommended_chronos_size=rec_chronos,
        recommended_timesfm_version="3.0",
        recommended_max_context=rec_ctx,
    )


def _enforce_non_crossing(
    q10: np.ndarray,
    q25: np.ndarray,
    q50: np.ndarray,
    q75: np.ndarray,
    q90: np.ndarray,
) -> Bands:
    """Guarantee non-crossing, positive quantiles: 0 < q10 <= q25 <= q50 <= q75 <= q90."""
    stacked = np.sort(np.vstack([q10, q25, q50, q75, q90]), axis=0)
    return tuple(np.maximum(stacked, 1e-8))


def _steer_with_keywords(last_price: float, bands: Bands, context_note: str) -> Bands:
    """
    Adjust a forecast for an event note by keyword matching, not by a language model.

    Any note widens the cone, event words widen it more, and bullish or bearish
    words shift its median.
    """
    q10, q25, q50, q75, q90 = bands
    note = context_note.lower()

    vol_keywords = ("fomc", "cpi", "fed", "earnings", "volatility", "volatile", "spike", "rate decision", "nfp", "halving", "event")
    bull_keywords = ("bullish", "rally", "rate cut", "beat", "upgrade", "breakout", "inflow", "surge", "positive")
    bear_keywords = ("bearish", "crash", "rate hike", "miss", "downgrade", "outflow", "selloff", "recession", "negative")

    vol_mult = 1.35 if any(k in note for k in vol_keywords) else 1.12
    bull_hits = sum(1 for k in bull_keywords if k in note)
    bear_hits = sum(1 for k in bear_keywords if k in note)
    dir_bias = max(-1.0, min(1.0, 0.35 * (bull_hits - bear_hits)))

    h = len(q50)
    ramp = np.linspace(0.25, 1.0, h)
    half_width = np.maximum(0.5 * (q90 - q10), last_price * 0.001)
    shift = dir_bias * 0.35 * half_width * ramp

    q50_new = q50 + shift
    q10_new = q50_new - (q50 - q10) * vol_mult
    q25_new = q50_new - (q50 - q25) * (0.5 + 0.5 * vol_mult)
    q75_new = q50_new + (q75 - q50) * (0.5 + 0.5 * vol_mult)
    q90_new = q50_new + (q90 - q50) * vol_mult
    return _enforce_non_crossing(q10_new, q25_new, q50_new, q75_new, q90_new)


def _statistical_quantile_forecast(
    closes: np.ndarray,
    horizon: int,
) -> Bands:
    """
    Strictly causal EWMA drift + EWMA volatility quantile cone fallback.
    Used only when PyTorch/Chronos-3/TimesFM weights are not installed locally.
    """
    arr = np.asarray(closes, dtype=np.float64)
    arr = arr[np.isfinite(arr) & (arr > 0)]
    if len(arr) < 10:
        last = float(arr[-1]) if len(arr) else 100.0
        base = np.full(horizon, last, dtype=np.float64)
        return base * 0.98, base * 0.99, base, base * 1.01, base * 1.02

    last = float(arr[-1])
    log_rets = np.diff(np.log(arr[-min(len(arr), 256):]))
    # EWMA volatility (lambda = 0.94, RiskMetrics style) & damped drift
    n = len(log_rets)
    weights = 0.94 ** np.arange(n - 1, -1, -1)
    weights /= weights.sum()
    ewma_mean = float(np.sum(weights * log_rets))
    # Strongly shrink drift toward 0 (financial markets are near-martingales)
    damped_drift = float(np.clip(ewma_mean * 0.25, -0.004, 0.004))
    ewma_var = float(np.sum(weights * ((log_rets - ewma_mean) ** 2)))
    sigma = max(math.sqrt(max(ewma_var, 1e-10)), 1e-4)

    # Empirical residual kurtosis adjustment for fat-tailed crypto/equity returns
    z_q10, z_q25, z_q75, z_q90 = -1.32, -0.68, 0.68, 1.32
    steps = np.arange(1, horizon + 1, dtype=np.float64)
    sqrt_t = np.sqrt(steps)
    drift_path = damped_drift * (1.0 - np.exp(-steps / 12.0)) * 12.0

    q50 = last * np.exp(drift_path)
    q10 = last * np.exp(drift_path + z_q10 * sigma * sqrt_t)
    q25 = last * np.exp(drift_path + z_q25 * sigma * sqrt_t)
    q75 = last * np.exp(drift_path + z_q75 * sigma * sqrt_t)
    q90 = last * np.exp(drift_path + z_q90 * sigma * sqrt_t)

    return _enforce_non_crossing(q10, q25, q50, q75, q90)


def _build_result(
    forecast: ModelForecast,
    *,
    symbol: str,
    timeframe: str,
    horizon: int,
    model_requested: str,
    backend_device: str,
    fallback_reason: str,
    latency_ms: float,
    last_price: float,
    last_ts: int,
    context_note: str,
) -> FoundationForecastResult:
    q10, q25, q50, q75, q90 = _enforce_non_crossing(*forecast.bands)
    step_sec = timeframe_seconds(timeframe)
    future_ts = [int(last_ts + step_sec * (i + 1)) for i in range(horizon)]

    end_q10 = float(q10[-1])
    end_q50 = float(q50[-1])
    end_q90 = float(q90[-1])
    band_width = max(end_q90 - end_q10, last_price * 1e-4)

    exp_ret_pct = ((end_q50 - last_price) / max(last_price, 1e-9)) * 100.0
    unc_pct = (band_width / max(last_price, 1e-9)) * 100.0
    risk_adj = (end_q50 - last_price) / band_width
    skew = ((end_q90 - end_q50) - (end_q50 - end_q10)) / band_width

    # Inverse-uncertainty position sizing multiplier in [0.25, 1.0]:
    # tighter cone -> full size (1.0); wide >8% cone -> de-risk toward 0.25
    ref_unc = 4.0 if timeframe in ("1d", "4h") else 1.8
    pos_scale = float(max(0.25, min(1.0, ref_unc / max(unc_pct, ref_unc))))

    h_max = forecast.horizon_max if forecast.horizon_max is not None else float(np.max(q90))
    h_min = forecast.horizon_min if forecast.horizon_min is not None else float(np.min(q10))

    return FoundationForecastResult(
        symbol=symbol.upper(),
        timeframe=timeframe.lower(),
        horizon=horizon,
        model_requested=model_requested,
        model_used=forecast.model,
        license=" + ".join(forecast.licenses),
        commercial_use=forecast.commercial_use,
        backend_device=backend_device,
        is_fallback=bool(fallback_reason),
        fallback_reason=fallback_reason,
        latency_ms=round(latency_ms, 1),
        last_price=round(last_price, 6),
        timestamps=future_ts,
        q10=[round(float(x), 6) for x in q10],
        q25=[round(float(x), 6) for x in q25],
        q50=[round(float(x), 6) for x in q50],
        q75=[round(float(x), 6) for x in q75],
        q90=[round(float(x), 6) for x in q90],
        horizon_max_q90=round(h_max, 6),
        horizon_min_q10=round(h_min, 6),
        expected_return_pct=round(exp_ret_pct, 3),
        uncertainty_pct=round(unc_pct, 3),
        risk_adjusted_score=round(float(risk_adj), 4),
        tail_skew=round(float(skew), 4),
        suggested_position_scale=round(pos_scale, 3),
        suggested_sl=round(h_min, 6),
        suggested_tp=round(h_max, 6),
        context_note=context_note,
        text_steering_applied=bool(context_note),
    )


class FoundationModelManager:
    """
    Loads the forecasting models on first use and keeps them within GPU memory:
    half precision, capped context, and one model at a time on very small GPUs.
    """

    def __init__(self):
        self.hw: HardwareProfile = detect_hardware_profile()
        self._chronos_pipeline: Optional[Any] = None
        self._chronos_loaded_id: str = ""
        self._timesfm_model: Optional[Any] = None
        self._timesfm_loaded_id: str = ""

    def _free_cuda(self) -> None:
        if self.hw.torch_installed and self.hw.device == "cuda":
            try:
                import torch

                gc.collect()
                torch.cuda.empty_cache()
            except Exception:
                pass

    def unload_chronos(self) -> None:
        self._chronos_pipeline = None
        self._chronos_loaded_id = ""
        self._free_cuda()

    def unload_timesfm(self) -> None:
        self._timesfm_model = None
        self._timesfm_loaded_id = ""
        self._free_cuda()

    def load_chronos3(self, size: str) -> Any:
        meta = CHRONOS3_MODELS.get(size, CHRONOS3_MODELS[self.hw.recommended_chronos_size])
        hf_id = meta["hf_id"]
        if self._chronos_pipeline is not None and self._chronos_loaded_id == hf_id:
            return self._chronos_pipeline

        if self.hw.low_vram_mode:
            self.unload_timesfm()
            self.unload_chronos()

        import torch
        from chronos import Chronos3Pipeline

        device_map = self.hw.device if self.hw.device in ("cuda", "mps") else "cpu"
        dtype = torch.float16 if device_map == "cuda" else torch.float32
        logger.info("Loading %s on %s (dtype=%s)", hf_id, device_map, dtype)
        try:
            self._chronos_pipeline = Chronos3Pipeline.from_pretrained(
                hf_id,
                device_map=device_map,
                dtype=dtype,
            )
        except TypeError:
            self._chronos_pipeline = Chronos3Pipeline.from_pretrained(
                hf_id,
                device_map=device_map,
                torch_dtype=dtype,
            )
        self._chronos_loaded_id = hf_id
        return self._chronos_pipeline

    def load_timesfm(self, version: str) -> Any:
        hf_id = TIMESFM_MODELS[version]["hf_id"]
        if self._timesfm_model is not None and self._timesfm_loaded_id == hf_id:
            return self._timesfm_model

        if self.hw.low_vram_mode:
            self.unload_chronos()
            self.unload_timesfm()

        import torch
        import timesfm

        device = self.hw.device if self.hw.device == "cuda" else "cpu"
        if device == "cuda":
            torch.set_float32_matmul_precision("high")
        logger.info("Loading %s on %s", hf_id, device)
        self._timesfm_model = timesfm.TimesFM3Forecaster.from_pretrained(
            hf_id,
            device=device,
            per_core_batch_size=8 if self.hw.low_vram_mode else 16,
        )
        self._timesfm_loaded_id = hf_id
        return self._timesfm_model

    def _run_chronos3(
        self, symbol: str, df: pd.DataFrame, timeframe: str, horizon: int, size: Optional[str]
    ) -> ModelForecast:
        size = size or self.hw.recommended_chronos_size
        # The 1.5B checkpoint needs 3 GB for its weights alone.
        if self.hw.device == "cuda" and self.hw.vram_gb <= 5.5 and size == "large":
            logger.warning("chronos-3-large does not fit in %.1f GB, using chronos-3-base", self.hw.vram_gb)
            size = "base"

        pipeline = self.load_chronos3(size)
        context = df.tail(self.hw.recommended_max_context)
        end = pd.Timestamp(context.index[-1])
        if end.tzinfo is not None:
            end = end.tz_convert("UTC").tz_localize(None)
        # Chronos rejects gaps, and equities have one every night and weekend, so the
        # bars are laid out back to back. The spacing has to match the timeframe:
        # the model treats daily data differently from intraday data.
        spacing = pd.Timedelta(seconds=timeframe_seconds(timeframe))
        context_df = pd.DataFrame(
            {
                "item_id": symbol.upper(),
                "timestamp": pd.date_range(end=end, periods=len(context), freq=spacing),
                "target": context["close"].to_numpy(dtype=np.float32),
            }
        )

        import torch

        def predict(**options: Any) -> pd.DataFrame:
            return pipeline.predict_df(context_df, prediction_length=horizon, **options)

        horizon_max: Optional[float] = None
        horizon_min: Optional[float] = None
        with torch.inference_mode():
            path = predict(quantile_levels=list(QUANTILES))
            try:
                horizon_max = float(predict(quantile_levels=[0.9], aggregation="max")["0.9"].iloc[0])
                horizon_min = float(predict(quantile_levels=[0.1], aggregation="min")["0.1"].iloc[0])
            except Exception as exc:
                logger.info("Chronos-3 horizon extremes unavailable, using the cone's own: %s", exc)
                horizon_max = horizon_min = None

        meta = CHRONOS3_MODELS[size]
        return ModelForecast(
            bands=tuple(path[str(q)].to_numpy(dtype=np.float64)[:horizon] for q in QUANTILES),
            model=meta["hf_id"],
            licenses=(meta["license"],),
            horizon_max=horizon_max,
            horizon_min=horizon_min,
        )

    def _run_timesfm(self, df: pd.DataFrame, horizon: int, version: str) -> ModelForecast:
        model = self.load_timesfm(version)
        context = df["close"].to_numpy(dtype=np.float32)[-self.hw.recommended_max_context:]

        import torch

        with torch.inference_mode():
            output = model.predict(
                context=context,
                horizon=horizon,
                return_quantiles=True,
                make_positive=True,
                sort_quantiles=True,
            )
        # One column per decile, q10 to q90. Quartiles are the midpoints around them.
        deciles = np.asarray(output.quantiles, dtype=np.float64)[:horizon]
        if deciles.shape != (horizon, 9):
            raise ValueError(f"Expected 9 deciles for {horizon} bars, got shape {deciles.shape}")
        meta = TIMESFM_MODELS[version]
        return ModelForecast(
            bands=(
                deciles[:, 0],
                0.5 * (deciles[:, 1] + deciles[:, 2]),
                deciles[:, 4],
                0.5 * (deciles[:, 6] + deciles[:, 7]),
                deciles[:, 8],
            ),
            model=meta["hf_id"],
            licenses=(meta["license"],),
        )

    def _run_models(
        self,
        symbol: str,
        df: pd.DataFrame,
        timeframe: str,
        horizon: int,
        model: str,
        chronos_size: Optional[str],
        timesfm_version: str,
    ) -> Tuple[List[ModelForecast], List[str]]:
        """Run every requested model. Returns the forecasts and why any is missing."""
        runs = {
            "chronos3": (
                "Chronos-3",
                self.hw.chronos_installed,
                lambda: self._run_chronos3(symbol, df, timeframe, horizon, chronos_size),
            ),
            "timesfm": (
                "TimesFM",
                self.hw.timesfm_installed,
                lambda: self._run_timesfm(df, horizon, timesfm_version),
            ),
        }
        if model != "ensemble" and model not in runs:
            raise ValueError(f"Unknown forecast model '{model}'. Choose chronos3, timesfm or ensemble")

        forecasts: List[ModelForecast] = []
        problems: List[str] = []
        for name in runs if model == "ensemble" else (model,):
            label, installed, run = runs[name]
            if not (installed and self.hw.torch_installed):
                problems.append(f"{label} is not installed ({GPU_INSTALL_HINT})")
                continue
            try:
                forecasts.append(run())
            except Exception as exc:
                logger.warning("%s forecast failed: %s", label, exc)
                problems.append(f"{label} failed: {exc}")
        return forecasts, problems

    def forecast(
        self,
        symbol: str,
        df: pd.DataFrame,
        timeframe: str = "15m",
        horizon: int = 24,
        model: str = "chronos3",            # "chronos3" | "timesfm" | "ensemble"
        chronos_size: Optional[str] = None,
        timesfm_version: str = "3.0",
        context_note: str = "",
    ) -> FoundationForecastResult:
        """
        Forecast quantiles of the close for the next `horizon` bars, with risk metrics.

        An ensemble averages the models that ran. If none could run, the result comes
        from a statistical cone and carries the reason in `fallback_reason`.
        """
        started = time.perf_counter()
        horizon = max(4, min(64, int(horizon)))
        model = model.lower()
        context_note = (context_note or "").strip()
        closes = df["close"].to_numpy(dtype=np.float64)
        last_price = float(closes[-1])

        forecasts, problems = self._run_models(
            symbol, df, timeframe, horizon, model, chronos_size, timesfm_version
        )
        if forecasts:
            result, device, fallback_reason = _average(forecasts), self.hw.device, ""
        else:
            result = ModelForecast(
                bands=_statistical_quantile_forecast(closes, horizon),
                model="ewma-quantile-fallback",
                licenses=("Built-in",),
            )
            device, fallback_reason = "cpu", "; ".join(problems)
        if context_note:
            result = replace(result, bands=_steer_with_keywords(last_price, result.bands, context_note))

        return _build_result(
            result,
            symbol=symbol,
            timeframe=timeframe,
            horizon=horizon,
            model_requested=model,
            backend_device=device,
            fallback_reason=fallback_reason,
            latency_ms=(time.perf_counter() - started) * 1000,
            last_price=last_price,
            last_ts=int(pd.Timestamp(df.index[-1]).timestamp()),
            context_note=context_note,
        )

    def score_basket_alpha(
        self,
        data_by_symbol: Dict[str, pd.DataFrame],
        timeframe: str = "1d",
        horizon: int = 10,
        model: str = "chronos3",
        context_note: str = "",
    ) -> Dict[str, Dict[str, float]]:
        """
        Compute cross-sectional foundation-model alpha & uncertainty sizing scores
        across a multi-asset basket for blending with our Purged ML Ranker.
        """
        out: Dict[str, Dict[str, float]] = {}
        for sym, df in data_by_symbol.items():
            if df is None or len(df) < 30:
                continue
            res = self.forecast(
                symbol=sym,
                df=df,
                timeframe=timeframe,
                horizon=horizon,
                model=model,
                context_note=context_note,
            )
            out[sym.upper()] = {
                "expected_return_pct": res.expected_return_pct,
                "risk_adjusted_score": res.risk_adjusted_score,
                "uncertainty_pct": res.uncertainty_pct,
                "tail_skew": res.tail_skew,
                "suggested_position_scale": res.suggested_position_scale,
                "is_fallback": float(res.is_fallback),
                "commercial_use": float(res.commercial_use),
            }
        return out


_MANAGER: Optional[FoundationModelManager] = None


def get_foundation_manager() -> FoundationModelManager:
    global _MANAGER
    if _MANAGER is None:
        _MANAGER = FoundationModelManager()
    return _MANAGER

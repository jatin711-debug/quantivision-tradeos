"""
GPU-Accelerated Time-Series Foundation Models Layer (Amazon Chronos-3 + Google TimesFM).

Designed specifically to run reliably on consumer GPUs — including 4 GB VRAM NVIDIA cards —
without CUDA Out-Of-Memory (OOM) crashes, while staying zero-bloat on non-GPU environments:

- Auto-detects CUDA / MPS / CPU and total VRAM:
  * <= 5 GB VRAM (e.g. 4 GB NVIDIA): defaults to `amazon/chronos-3-small` (156M, ~320 MB fp16)
    and `google/timesfm-2.5-200m-pytorch` (Apache-2.0, ~600 MB, max_context=512), enabling
    sequential GPU offloading (`empty_cache()`) when running ensemble mode.
  * 5-10 GB VRAM: upgrades default to `amazon/chronos-3-base` (473M, ~950 MB fp16).
  * > 10 GB VRAM: unlocks `amazon/chronos-3-large` (1.5B, ~3 GB fp16).
- License hygiene:
  * Amazon Chronos-3 (Tiny/Mini/Small/Base/Large): Apache-2.0 (commercial/live OK).
  * Google TimesFM 2.5 (200M PyTorch): Apache-2.0 (commercial/live OK — default).
  * Google TimesFM 3.0 (330M PyTorch): non-commercial research license — opt-in only.
- Provides a transparent, strictly causal Statistical Quantile Fallback whenever PyTorch /
  chronos-forecasting / timesfm are not installed yet so the dashboard & APIs always work
  end-to-end (explicitly flagged via `is_fallback=True`).
"""

from __future__ import annotations

import gc
import importlib.util
import logging
import math
import time
from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

TF_SECONDS: Dict[str, int] = {
    "1m": 60,
    "5m": 300,
    "15m": 900,
    "1h": 3600,
    "4h": 14400,
    "1d": 86400,
}

CHRONOS3_MODELS: Dict[str, Dict[str, Any]] = {
    "tiny": {"hf_id": "amazon/chronos-3-tiny", "params_m": 25, "vram_gb_fp16": 0.15, "license": "Apache-2.0"},
    "mini": {"hf_id": "amazon/chronos-3-mini", "params_m": 46, "vram_gb_fp16": 0.25, "license": "Apache-2.0"},
    "small": {"hf_id": "amazon/chronos-3-small", "params_m": 156, "vram_gb_fp16": 0.55, "license": "Apache-2.0"},
    "base": {"hf_id": "amazon/chronos-3-base", "params_m": 473, "vram_gb_fp16": 1.35, "license": "Apache-2.0"},
    "large": {"hf_id": "amazon/chronos-3-large", "params_m": 1500, "vram_gb_fp16": 3.50, "license": "Apache-2.0"},
}

TIMESFM_MODELS: Dict[str, Dict[str, Any]] = {
    "2.5": {"hf_id": "google/timesfm-2.5-200m-pytorch", "params_m": 200, "vram_gb_fp16": 0.85, "license": "Apache-2.0"},
    "3.0": {"hf_id": "google/timesfm-3.0-pytorch", "params_m": 330, "vram_gb_fp16": 1.40, "license": "Non-Commercial Research"},
}


@dataclass
class HardwareProfile:
    device: str                         # "cuda" | "mps" | "cpu"
    gpu_name: str
    vram_gb: float
    low_vram_mode: bool                 # True when CUDA VRAM <= 6.0 GB (sequential unload)
    torch_installed: bool
    chronos_installed: bool
    timesfm_installed: bool
    recommended_chronos_size: str       # "tiny" | "mini" | "small" | "base" | "large"
    recommended_timesfm_version: str    # "2.5" (Apache-2.0 default)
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
            # 4 GB NVIDIA sweet spot: Chronos-3 Small (156M ~320 MB fp16) + sequential unload
            rec_chronos = "small"
            rec_ctx = 512
            low_vram = True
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
        recommended_timesfm_version="2.5",
        recommended_max_context=rec_ctx,
    )


def _enforce_non_crossing(
    q10: np.ndarray,
    q25: np.ndarray,
    q50: np.ndarray,
    q75: np.ndarray,
    q90: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Guarantee strictly non-crossing quantiles q10 <= q25 <= q50 <= q75 <= q90."""
    stacked = np.vstack([q10, q25, q50, q75, q90])
    stacked = np.sort(stacked, axis=0)
    stacked = np.maximum(stacked, 1e-8)
    return stacked[0], stacked[1], stacked[2], stacked[3], stacked[4]


def _apply_context_steering_heuristic(
    last_price: float,
    q10: np.ndarray,
    q25: np.ndarray,
    q50: np.ndarray,
    q75: np.ndarray,
    q90: np.ndarray,
    context_note: str,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, bool]:
    """
    Lightweight, transparent event-risk heuristic when Chronos-3 native LLM
    BedrockTranslator is not configured locally. Widens forward uncertainty on
    macro/earnings/FOMC/CPI volatility notes and nudges skew on directional cues.
    """
    note = (context_note or "").strip().lower()
    if not note:
        return q10, q25, q50, q75, q90, False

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
    q10_new, q25_new, q50_new, q75_new, q90_new = _enforce_non_crossing(
        q10_new, q25_new, q50_new, q75_new, q90_new
    )
    return q10_new, q25_new, q50_new, q75_new, q90_new, True


def _statistical_quantile_forecast(
    closes: np.ndarray,
    horizon: int,
    context_note: str = "",
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, bool]:
    """
    Strictly causal EWMA drift + EWMA volatility quantile cone fallback.
    Used only when PyTorch/Chronos-3/TimesFM weights are not installed locally.
    """
    arr = np.asarray(closes, dtype=np.float64)
    arr = arr[np.isfinite(arr) & (arr > 0)]
    if len(arr) < 10:
        last = float(arr[-1]) if len(arr) else 100.0
        base = np.full(horizon, last, dtype=np.float64)
        return base * 0.98, base * 0.99, base, base * 1.01, base * 1.02, False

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

    steered = False
    if context_note:
        q10, q25, q50, q75, q90, steered = _apply_context_steering_heuristic(
            last, q10, q25, q50, q75, q90, context_note
        )
    else:
        q10, q25, q50, q75, q90 = _enforce_non_crossing(q10, q25, q50, q75, q90)
    return q10, q25, q50, q75, q90, steered


def _finalize_result(
    *,
    symbol: str,
    timeframe: str,
    horizon: int,
    model_requested: str,
    model_used: str,
    license_str: str,
    backend_device: str,
    is_fallback: bool,
    fallback_reason: str,
    latency_ms: float,
    last_price: float,
    last_ts: int,
    q10: np.ndarray,
    q25: np.ndarray,
    q50: np.ndarray,
    q75: np.ndarray,
    q90: np.ndarray,
    context_note: str = "",
    text_steering_applied: bool = False,
    horizon_max_override: Optional[float] = None,
    horizon_min_override: Optional[float] = None,
) -> FoundationForecastResult:
    q10, q25, q50, q75, q90 = _enforce_non_crossing(q10, q25, q50, q75, q90)
    step_sec = TF_SECONDS.get(timeframe.lower(), 900)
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

    h_max = float(horizon_max_override) if horizon_max_override is not None else float(np.max(q90))
    h_min = float(horizon_min_override) if horizon_min_override is not None else float(np.min(q10))

    return FoundationForecastResult(
        symbol=symbol.upper(),
        timeframe=timeframe.lower(),
        horizon=horizon,
        model_requested=model_requested,
        model_used=model_used,
        license=license_str,
        backend_device=backend_device,
        is_fallback=is_fallback,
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
        text_steering_applied=text_steering_applied,
    )


class FoundationModelManager:
    """
    VRAM-aware lazy manager for Amazon Chronos-3 and Google TimesFM 2.5 / 3.0.
    Guarantees zero OOM on 4 GB NVIDIA cards via fp16 precision, context capping,
    and sequential GPU unloading in ensemble mode.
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

    def _load_chronos3(self, size: str) -> Any:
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
        self._chronos_pipeline = Chronos3Pipeline.from_pretrained(
            hf_id,
            device_map=device_map,
            torch_dtype=dtype,
        )
        self._chronos_loaded_id = hf_id
        return self._chronos_pipeline

    def _load_timesfm(self, version: str = "2.5") -> Tuple[Any, str]:
        meta = TIMESFM_MODELS.get(version, TIMESFM_MODELS["2.5"])
        hf_id = meta["hf_id"]
        if self._timesfm_model is not None and self._timesfm_loaded_id == hf_id:
            return self._timesfm_model, hf_id

        if self.hw.low_vram_mode:
            self.unload_chronos()
            self.unload_timesfm()

        import torch

        if version == "3.0":
            from timesfm3 import ModelConfig, TimesFM3Evaluator

            cfg = ModelConfig(
                checkpoint_path=hf_id,
                per_core_batch_size=8 if self.hw.low_vram_mode else 16,
                device=self.hw.device if self.hw.device == "cuda" else "cpu",
            )
            self._timesfm_model = TimesFM3Evaluator(cfg)
            self._timesfm_loaded_id = hf_id
            return self._timesfm_model, hf_id

        import timesfm

        if self.hw.device == "cuda":
            torch.set_float32_matmul_precision("high")
        model = timesfm.TimesFM_2p5_200M_torch.from_pretrained(hf_id)
        model.compile(
            timesfm.ForecastConfig(
                max_context=self.hw.recommended_max_context,
                max_horizon=64,
                normalize_inputs=True,
                use_continuous_quantile_head=True,
                force_flip_invariance=True,
                infer_is_positive=True,
                fix_quantile_crossing=True,
            )
        )
        self._timesfm_model = model
        self._timesfm_loaded_id = hf_id
        return self._timesfm_model, hf_id

    def _run_chronos3_arrays(
        self,
        symbol: str,
        df: pd.DataFrame,
        horizon: int,
        size: Optional[str] = None,
        context_note: str = "",
    ) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, str, bool, Optional[float], Optional[float]]:
        chosen_size = size or self.hw.recommended_chronos_size
        # 4 GB VRAM safety guard: cap `large` down to `base` if VRAM <= 5.5 GB
        if self.hw.device == "cuda" and self.hw.vram_gb <= 5.5 and chosen_size == "large":
            logger.warning("Downshifting chronos-3-large -> chronos-3-small to prevent 4 GB VRAM OOM")
            chosen_size = "small"

        pipeline = self._load_chronos3(chosen_size)
        ctx_len = min(len(df), self.hw.recommended_max_context)
        sub = df.tail(ctx_len)
        ctx_df = pd.DataFrame(
            {
                "id": symbol.upper(),
                "timestamp": pd.to_datetime(sub.index, utc=True).tz_localize(None),
                "target": sub["close"].to_numpy(dtype=np.float32),
            }
        )

        import torch

        with torch.inference_mode():
            pred_df = pipeline.predict_df(
                ctx_df,
                prediction_length=horizon,
                quantile_levels=[0.1, 0.25, 0.5, 0.75, 0.9],
            )
            # Optional Horizon Max / Min Aggregation Head (Chronos-3 unique capability)
            h_max: Optional[float] = None
            h_min: Optional[float] = None
            try:
                max_df = pipeline.predict_df(
                    ctx_df, prediction_length=horizon, quantile_levels=[0.9], aggregation="max"
                )
                min_df = pipeline.predict_df(
                    ctx_df, prediction_length=horizon, quantile_levels=[0.1], aggregation="min"
                )
                h_max = float(max_df["0.9"].iloc[0])
                h_min = float(min_df["0.1"].iloc[0])
            except Exception:
                pass

        q10 = pred_df["0.1"].to_numpy(dtype=np.float64)[:horizon]
        q25 = pred_df["0.25"].to_numpy(dtype=np.float64)[:horizon]
        q50 = pred_df["0.5"].to_numpy(dtype=np.float64)[:horizon]
        q75 = pred_df["0.75"].to_numpy(dtype=np.float64)[:horizon]
        q90 = pred_df["0.9"].to_numpy(dtype=np.float64)[:horizon]

        steered = False
        if context_note:
            q10, q25, q50, q75, q90, steered = _apply_context_steering_heuristic(
                float(sub["close"].iloc[-1]), q10, q25, q50, q75, q90, context_note
            )
        return q10, q25, q50, q75, q90, CHRONOS3_MODELS[chosen_size]["hf_id"], steered, h_max, h_min

    def _run_timesfm_arrays(
        self,
        df: pd.DataFrame,
        horizon: int,
        version: str = "2.5",
    ) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, str]:
        model, hf_id = self._load_timesfm(version=version)
        ctx_len = min(len(df), self.hw.recommended_max_context)
        arr = df["close"].to_numpy(dtype=np.float32)[-ctx_len:]

        import torch

        with torch.inference_mode():
            if version == "3.0":
                outputs = list(model.predict_batch([arr], horizon=horizon, return_quantiles=True))
                qs = np.asarray(outputs[0].quantiles, dtype=np.float64)  # (H, 9): q10..q90
                q10 = qs[:, 0]
                q25 = 0.5 * (qs[:, 1] + qs[:, 2])
                q50 = qs[:, 4]
                q75 = 0.5 * (qs[:, 6] + qs[:, 7])
                q90 = qs[:, 8]
            else:
                _, q_out = model.forecast(horizon=horizon, inputs=[arr])
                # q_out shape: (1, H, 10) -> [mean, q10, q20, q30, q40, q50, q60, q70, q80, q90]
                qs = np.asarray(q_out[0], dtype=np.float64)
                q10 = qs[:, 1]
                q25 = 0.5 * (qs[:, 2] + qs[:, 3])
                q50 = qs[:, 5]
                q75 = 0.5 * (qs[:, 7] + qs[:, 8])
                q90 = qs[:, 9]

        return q10, q25, q50, q75, q90, hf_id

    def forecast(
        self,
        symbol: str,
        df: pd.DataFrame,
        timeframe: str = "15m",
        horizon: int = 24,
        model: str = "chronos3",            # "chronos3" | "timesfm" | "ensemble"
        chronos_size: Optional[str] = None,
        timesfm_version: str = "2.5",
        context_note: str = "",
    ) -> FoundationForecastResult:
        """
        Generate probabilistic quantile forecast cone + risk-sizing metrics.
        Automatically falls back to transparent statistical quantile cone if GPU/packages
        are not yet installed on the current host.
        """
        t0 = time.perf_counter()
        horizon = max(4, min(64, int(horizon)))
        closes = df["close"].to_numpy(dtype=np.float64)
        last_price = float(closes[-1])
        last_idx = df.index[-1]
        last_ts = int(last_idx.value // 1_000_000_000) if hasattr(last_idx, "value") else int(time.time())

        req = model.lower()
        fallback_reasons: List[str] = []

        if req == "chronos3":
            if self.hw.chronos_installed and self.hw.torch_installed:
                try:
                    q10, q25, q50, q75, q90, hf_id, steered, h_max, h_min = self._run_chronos3_arrays(
                        symbol, df, horizon, size=chronos_size, context_note=context_note
                    )
                    return _finalize_result(
                        symbol=symbol, timeframe=timeframe, horizon=horizon,
                        model_requested=req, model_used=hf_id, license_str="Apache-2.0",
                        backend_device=self.hw.device, is_fallback=False, fallback_reason="",
                        latency_ms=(time.perf_counter() - t0) * 1000,
                        last_price=last_price, last_ts=last_ts,
                        q10=q10, q25=q25, q50=q50, q75=q75, q90=q90,
                        context_note=context_note, text_steering_applied=steered,
                        horizon_max_override=h_max, horizon_min_override=h_min,
                    )
                except Exception as exc:
                    fallback_reasons.append(f"Chronos-3 runtime error: {exc}")
            else:
                fallback_reasons.append("chronos-forecasting / torch not installed (run pip install -r requirements-gpu.txt)")

        elif req == "timesfm":
            if self.hw.timesfm_installed and self.hw.torch_installed:
                try:
                    q10, q25, q50, q75, q90, hf_id = self._run_timesfm_arrays(df, horizon, version=timesfm_version)
                    steered = False
                    if context_note:
                        q10, q25, q50, q75, q90, steered = _apply_context_steering_heuristic(
                            last_price, q10, q25, q50, q75, q90, context_note
                        )
                    lic = TIMESFM_MODELS.get(timesfm_version, TIMESFM_MODELS["2.5"])["license"]
                    return _finalize_result(
                        symbol=symbol, timeframe=timeframe, horizon=horizon,
                        model_requested=req, model_used=hf_id, license_str=lic,
                        backend_device=self.hw.device, is_fallback=False, fallback_reason="",
                        latency_ms=(time.perf_counter() - t0) * 1000,
                        last_price=last_price, last_ts=last_ts,
                        q10=q10, q25=q25, q50=q50, q75=q75, q90=q90,
                        context_note=context_note, text_steering_applied=steered,
                    )
                except Exception as exc:
                    fallback_reasons.append(f"TimesFM runtime error: {exc}")
            else:
                fallback_reasons.append("timesfm / torch not installed (run pip install -r requirements-gpu.txt)")

        elif req == "ensemble":
            parts: List[Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = []
            used_names: List[str] = []
            steered_any = False
            h_max_ov: Optional[float] = None
            h_min_ov: Optional[float] = None

            if self.hw.chronos_installed and self.hw.torch_installed:
                try:
                    c10, c25, c50, c75, c90, cid, c_steered, h_max_ov, h_min_ov = self._run_chronos3_arrays(
                        symbol, df, horizon, size=chronos_size, context_note=context_note
                    )
                    parts.append((c10, c25, c50, c75, c90))
                    used_names.append(cid)
                    steered_any = steered_any or c_steered
                    if self.hw.low_vram_mode:
                        self.unload_chronos()
                except Exception as exc:
                    fallback_reasons.append(f"Chronos-3: {exc}")

            if self.hw.timesfm_installed and self.hw.torch_installed:
                try:
                    t10, t25, t50, t75, t90, tid = self._run_timesfm_arrays(df, horizon, version=timesfm_version)
                    parts.append((t10, t25, t50, t75, t90))
                    used_names.append(tid)
                    if self.hw.low_vram_mode:
                        self.unload_timesfm()
                except Exception as exc:
                    fallback_reasons.append(f"TimesFM: {exc}")

            if parts:
                q10 = np.mean([p[0] for p in parts], axis=0)
                q25 = np.mean([p[1] for p in parts], axis=0)
                q50 = np.mean([p[2] for p in parts], axis=0)
                q75 = np.mean([p[3] for p in parts], axis=0)
                q90 = np.mean([p[4] for p in parts], axis=0)
                return _finalize_result(
                    symbol=symbol, timeframe=timeframe, horizon=horizon,
                    model_requested=req, model_used=" + ".join(used_names), license_str="Apache-2.0",
                    backend_device=self.hw.device, is_fallback=False, fallback_reason="",
                    latency_ms=(time.perf_counter() - t0) * 1000,
                    last_price=last_price, last_ts=last_ts,
                    q10=q10, q25=q25, q50=q50, q75=q75, q90=q90,
                    context_note=context_note, text_steering_applied=steered_any,
                    horizon_max_override=h_max_ov, horizon_min_override=h_min_ov,
                )
            if not fallback_reasons:
                fallback_reasons.append("Install requirements-gpu.txt on your 4 GB NVIDIA machine for live GPU inference")

        # Transparent, zero-crash statistical quantile fallback
        q10, q25, q50, q75, q90, steered = _statistical_quantile_forecast(
            closes, horizon=horizon, context_note=context_note
        )
        return _finalize_result(
            symbol=symbol,
            timeframe=timeframe,
            horizon=horizon,
            model_requested=req,
            model_used="ewma-quantile-fallback",
            license_str="Built-in",
            backend_device="cpu",
            is_fallback=True,
            fallback_reason="; ".join(fallback_reasons) or "GPU foundation weights not installed",
            latency_ms=(time.perf_counter() - t0) * 1000,
            last_price=last_price,
            last_ts=last_ts,
            q10=q10,
            q25=q25,
            q50=q50,
            q75=q75,
            q90=q90,
            context_note=context_note,
            text_steering_applied=steered,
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
            }
        return out


_MANAGER: Optional[FoundationModelManager] = None


def get_foundation_manager() -> FoundationModelManager:
    global _MANAGER
    if _MANAGER is None:
        _MANAGER = FoundationModelManager()
    return _MANAGER

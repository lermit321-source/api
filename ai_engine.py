"""
AVLB AI Engine — Rule-based scoring модулі
FastAPI сервері осы модульді импорттайды.
"""

from dataclasses import dataclass
from enum import IntEnum
from typing import Optional
import logging
import random


# ─── Enums ───────────────────────────────────────────────────────────────────

class NetworkMode(IntEnum):
    NORMAL    = 0
    HIGH_LOAD = 1
    CRITICAL  = 2


logger = logging.getLogger("avlb.ai_engine")

# ─── Dataclasses ─────────────────────────────────────────────────────────────

@dataclass
class NodeMetrics:
    node_id: str
    latency_ms: int
    load_percent: int
    success_rate: float    # 0.0 – 1.0
    mempool_size: int = 0

    @property
    def score(self) -> float:
        """
        AI Score формуласы (0 – 100):

        Сәттілік деңгейі  →  ×40  (ең маңызды)
        Жүктеме аздығы    →  ×35
        Кідіріс аздығы    →  ×25

        Қосымша жазалар:
          - Mempool үлкен болса  → −5 балл
          - Кідіріс 500мс+ болса → −10 балл
        """
        s_score   = self.success_rate * 40
        l_score   = (1 - self.load_percent / 100) * 35
        lat_score = max(0.0, (1 - self.latency_ms / 1000)) * 25

        penalty = 0.0
        # Mempool толған сайын жазаны арттыру (Solana-да бұл маңызды)
        if self.mempool_size > 1000:
            penalty += 15.0
        elif self.mempool_size > 500:
            penalty += 5.0
            
        if self.latency_ms > 500:
            penalty += 10.0

        return round(max(0.0, s_score + l_score + lat_score - penalty), 2)


@dataclass
class NetworkDecision:
    mode: NetworkMode
    avg_latency_ms: int
    avg_load_percent: int
    success_rate_bps: int      # basis points 0–10000
    dropped_tx_count: int
    preferred_node: Optional[str]
    scores: dict               # node_id → float score


# ─── AI Engine ───────────────────────────────────────────────────────────────

class AIDecisionEngine:
    """
    Rule-based AI шешім қабылдау жүйесі.

    Алгоритм:
      1. Әр validator үшін score есептейді
      2. Желі жағдайын (NetworkMode) анықтайды
      3. Ең жақсы validator таңдайды
    """

    def __init__(self):
        self.dropped_total: int = 0
        self.last_metrics_map: dict[str, NodeMetrics] = {}

    def decide(self, metrics: list[NodeMetrics]) -> NetworkDecision:
        if not metrics:
            raise ValueError("Метрика тізімі бос")

        # last_metrics_map жаңарту (API /nodes endpoint үшін)
        self.last_metrics_map = {m.node_id: m for m in metrics}

        scores = {m.node_id: m.score for m in metrics}

        # Орташа метрикалар
        avg_load    = int(sum(m.load_percent for m in metrics) / len(metrics))
        avg_latency = int(sum(m.latency_ms   for m in metrics) / len(metrics))
        avg_success = sum(m.success_rate     for m in metrics) / len(metrics)
        avg_mempool = sum(m.mempool_size     for m in metrics) / len(metrics)
        success_bps = int(avg_success * 10_000)

        # Dropped tx симуляциясы
        current_dropped = 0
        if avg_load > 90:
            current_dropped = random.randint(100, 500)
        elif avg_load > 70:
            current_dropped = random.randint(10, 50)
        
        self.dropped_total += current_dropped

        # ── NetworkMode шешімі (Rule-based) ───────────────────────────────
        #
        # CRITICAL  : өте жоғары жүктеме немесе төмен сәттілік
        # HIGH_LOAD : орташадан жоғары жүктеме
        # NORMAL    : қалғаны
        #
        if avg_load >= 85 or avg_success < 0.60 or avg_mempool > 3000:
            mode = NetworkMode.CRITICAL
        elif avg_load >= 65 or avg_success < 0.85 or avg_mempool > 1500:
            mode = NetworkMode.HIGH_LOAD
        else:
            mode = NetworkMode.NORMAL

        logger.info(f"Decision made: mode={mode.name}, nodes={len(metrics)}, avg_load={avg_load}%")

        # ── Preferred node таңдау ─────────────────────────────────────────
        #
        # NORMAL    → жай ең жоғары score
        # HIGH_LOAD → жүктемесі ≤ 55% болған ең жоғары score (агрессивті)
        # CRITICAL  → жүктемесі ≤ 30% болған ең жоғары score (өте агрессивті)
        #
        load_threshold = {
            NetworkMode.NORMAL:    100,
            NetworkMode.HIGH_LOAD: 55,
            NetworkMode.CRITICAL:  30,
        }[mode]

        candidates = [m for m in metrics if m.load_percent <= load_threshold]
        if not candidates:
            # Егер бос узелдар болмаса, ең аз жүктелгенін таңдаймыз
            candidates = sorted(metrics, key=lambda m: m.load_percent)[:2]

        best = max(candidates, key=lambda m: m.score)
        preferred = best.node_id if best.score > 20 else None

        return NetworkDecision(
            mode=mode,
            avg_latency_ms=avg_latency,
            avg_load_percent=avg_load,
            success_rate_bps=success_bps,
            dropped_tx_count=self.dropped_total,
            preferred_node=preferred,
            scores=scores,
        )

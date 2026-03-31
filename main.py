"""
AVLB AI API Server
FastAPI негізінде жұмыс істейтін AI сервис.

Endpoints:
  POST /analyze          — validator метрикаларын талдайды
  POST /decide           — қай validator таңдау керек
  GET  /state            — қазіргі NetworkMode
  GET  /history          — соңғы 50 шешім
  GET  /nodes            — барлық node score
  GET  /health           — сервер тірі ме

Іске қосу:
  pip install fastapi uvicorn
  python -m uvicorn main:app --host 0.0.0.0 --port 8000

Тегін орналастыру (Easy & Free):
  1. Кодты GitHub-қа жүктеңіз.
  2. Render.com сайтына тіркеліп, "New Web Service" таңдаңыз.
  3. Репозиторийді қосып, "Start Command" ретінде мынаны жазыңыз: 
     uvicorn main:app --host 0.0.0.0 --port $PORT
"""

from fastapi import FastAPI, HTTPException, Security, Depends
from fastapi.security.api_key import APIKeyHeader
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime, timezone
from collections import deque
import logging
import os

from ai_engine import AIDecisionEngine, NodeMetrics, NetworkMode, NetworkDecision

# ─── App ─────────────────────────────────────────────────────────────────────

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger("avlb.api")

# Нақты өндірісте бұл кілтті Environment Variable арқылы орнатқан жөн
API_KEY = os.getenv("AVLB_API_KEY", "avlb_ai_secret_key_2025")
api_key_header = APIKeyHeader(name="X-API-KEY", auto_error=True)

app = FastAPI(
    title="AVLB AI API",
    description="Adaptive Validator Load Balancer — AI шешім қабылдау сервисі",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

async def get_api_key(api_key: str = Security(api_key_header)):
    if api_key == API_KEY:
        return api_key
    raise HTTPException(status_code=403, detail="API Key жарамсыз")


# ─── Глобал state ─────────────────────────────────────────────────────────────

engine = AIDecisionEngine()
history: deque = deque(maxlen=50)
current_state: Optional[dict] = None
started_at = datetime.now(timezone.utc)


# ─── Схемалар (Pydantic) ──────────────────────────────────────────────────────

class NodeInput(BaseModel):
    node_id: str = Field(..., example="validator-A")
    latency_ms: int = Field(..., ge=0, le=10_000, example=45)
    load_percent: int = Field(..., ge=0, le=100, example=30)
    success_rate: float = Field(..., ge=0.0, le=1.0, example=0.98)
    mempool_size: int = Field(0, ge=0, example=120)

class AnalyzeRequest(BaseModel):
    nodes: list[NodeInput] = Field(..., min_length=1)

class NodeScoreOut(BaseModel):
    node_id: str
    score: float
    latency_ms: int
    load_percent: int
    success_rate: float
    is_preferred: bool

class DecisionOut(BaseModel):
    network_mode: str
    network_mode_code: int
    avg_latency_ms: int
    avg_load_percent: int
    success_rate_percent: float
    dropped_tx_count: int
    preferred_node: Optional[str]
    node_scores: list[NodeScoreOut]
    timestamp: str
    recommendation: str

class StateOut(BaseModel):
    network_mode: str
    network_mode_code: int
    avg_load_percent: int
    success_rate_percent: float
    dropped_tx_total: int
    total_decisions: int
    uptime_seconds: int

class HistoryItem(BaseModel):
    network_mode: str
    avg_load_percent: int
    preferred_node: Optional[str]
    timestamp: str


# ─── Helpers ──────────────────────────────────────────────────────────────────

MODE_LABELS = {0: "NORMAL", 1: "HIGH_LOAD", 2: "CRITICAL"}

RECOMMENDATIONS = {
    NetworkMode.NORMAL:    "Желі тұрақты. Ең жылдам validator-ды таңдаңыз.",
    NetworkMode.HIGH_LOAD: "Жүктеме жоғары. Перегруженных узлдарды болдырмаңыз.",
    NetworkMode.CRITICAL:  "Критикалық жағдай! Трафикті бос узлдарға бөліңіз.",
}

def to_decision_out(decision: NetworkDecision) -> DecisionOut:
    scores_out = []
    for node_id, score in decision.scores.items():
        # NodeMetrics-тен деректерді алу
        nm = engine.last_metrics_map.get(node_id)
        scores_out.append(NodeScoreOut(
            node_id=node_id,
            score=score,
            latency_ms=nm.latency_ms if nm else 0,
            load_percent=nm.load_percent if nm else 0,
            success_rate=nm.success_rate if nm else 0.0,
            is_preferred=(node_id == decision.preferred_node),
        ))
    scores_out.sort(key=lambda x: -x.score)

    return DecisionOut(
        network_mode=MODE_LABELS[decision.mode],
        network_mode_code=int(decision.mode),
        avg_latency_ms=decision.avg_latency_ms,
        avg_load_percent=decision.avg_load_percent,
        success_rate_percent=round(decision.success_rate_bps / 100, 2),
        dropped_tx_count=decision.dropped_tx_count,
        preferred_node=decision.preferred_node,
        node_scores=scores_out,
        timestamp=datetime.now(timezone.utc).isoformat(),
        recommendation=RECOMMENDATIONS[decision.mode],
    )


# ─── Endpoints ────────────────────────────────────────────────────────────────

@app.get("/", tags=["System"])
def root():
    """Негізгі бет: Сервер мәртебесін көрсетеді."""
    return {
        "project": "AVLB AI (Adaptive Validator Load Balancer)",
        "status": "online",
        "docs": "/docs"
    }

@app.get("/health", tags=["System"])
def health():
    """Сервер тірі ме тексеру."""
    return {"status": "ok", "version": "1.0.0"}


@app.get("/state", response_model=StateOut, tags=["AI"])
def get_state():
    """Қазіргі желі жағдайы."""
    if current_state is None:
        raise HTTPException(status_code=404, detail="Әлі бір де бір талдау жасалмаған")
    return current_state


@app.get("/history", response_model=list[HistoryItem], tags=["AI"])
def get_history():
    """Соңғы 50 AI шешім."""
    return list(reversed(list(history)))


@app.get("/nodes", response_model=list[NodeScoreOut], tags=["AI"])
def get_nodes():
    """Барлық node score (соңғы талдаудан)."""
    if not engine.last_metrics_map:
        raise HTTPException(status_code=404, detail="Метрика жоқ")
    result = []
    for node_id, nm in engine.last_metrics_map.items():
        result.append(NodeScoreOut(
            node_id=node_id,
            score=nm.score,
            latency_ms=nm.latency_ms,
            load_percent=nm.load_percent,
            success_rate=nm.success_rate,
            is_preferred=False,
        ))
    result.sort(key=lambda x: -x.score)
    return result


@app.post("/analyze", response_model=DecisionOut, tags=["AI"], dependencies=[Depends(get_api_key)])
def analyze(req: AnalyzeRequest):
    """
    Validator метрикаларын талдайды және AI шешімін қайтарады.

    Бұл — AVLB-нің негізгі endpoint-і:
    Метрика → AI → NetworkMode + preferred node
    """
    metrics = [
        NodeMetrics(
            node_id=n.node_id,
            latency_ms=n.latency_ms,
            load_percent=n.load_percent,
            success_rate=n.success_rate,
            mempool_size=n.mempool_size,
        )
        for n in req.nodes
    ]

    try:
        decision = engine.decide(metrics)
        logger.info(f"Analysis successful for {len(metrics)} nodes. Mode: {decision.mode}")
    except Exception as e:
        logger.error(f"Error during analysis: {e}")
        raise HTTPException(status_code=500, detail=str(e))

    out = to_decision_out(decision)

    # History және state жаңарту
    history.append(HistoryItem(
        network_mode=out.network_mode,
        avg_load_percent=out.avg_load_percent,
        preferred_node=out.preferred_node,
        timestamp=out.timestamp,
    ))

    global current_state
    current_state = StateOut(
        network_mode=out.network_mode,
        network_mode_code=out.network_mode_code,
        avg_load_percent=out.avg_load_percent,
        success_rate_percent=out.success_rate_percent,
        dropped_tx_total=decision.dropped_tx_count,
        total_decisions=len(history),
        uptime_seconds=int((datetime.now(timezone.utc) - started_at).total_seconds()),
    )

    return out


@app.post("/decide", tags=["AI"])
def decide(node_id: str):
    """
    Берілген node-тың бал жетерлік пе — жылдам тексеру.
    dApp router осы endpoint-ті пайдаланады.
    """
    nm = engine.last_metrics_map.get(node_id)
    if nm is None:
        raise HTTPException(status_code=404, detail=f"Node '{node_id}' табылмады")

    return {
        "node_id": node_id,
        "score": nm.score,
        "approved": nm.score >= 50.0,
        "reason": "Score жеткілікті" if nm.score >= 50 else "Score тым төмен — басқа node таңдаңыз",
    }

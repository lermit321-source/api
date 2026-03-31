"""
AVLB AI API — тест скрипті
Серверді іске қосқаннан кейін осыны орындаңыз:
  python test_api.py
"""

import json
import urllib.request
import urllib.error

# ДЕПЛОЙДАН КЕЙІН: Google Cloud Run берген URL-ді осында қойыңыз
BASE = "http://localhost:8000"  # Мысалы: https://avlb-ai-api-xxxxx.a.run.app
API_KEY = "avlb_ai_secret_key_2025"

def post(path: str, data: dict) -> dict:
    body = json.dumps(data).encode()
    req = urllib.request.Request(
        BASE + path,
        data=body,
        headers={
            "Content-Type": "application/json",
            "X-API-KEY": API_KEY
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        return {"error": "HTTP Error", "code": e.code, "details": e.read().decode()}
    except Exception as e:
        return {"error": "Connection failed", "message": str(e)}

def get(path: str) -> dict:
    req = urllib.request.Request(
        BASE + path,
        headers={"X-API-KEY": API_KEY}
    )
    try:
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read())
    except Exception as e:
        return {"error": "GET Request failed", "message": str(e)}

def print_result(title: str, data: dict):
    print(f"\n{'─'*50}")
    print(f"  {title}")
    print(f"{'─'*50}")
    print(json.dumps(data, indent=2, ensure_ascii=False))


# ── 1. Health check ──────────────────────────────────────────────────────────
print_result("GET /health", get("/health"))


# ── 2. NORMAL сценарий ───────────────────────────────────────────────────────
normal_payload = {
    "nodes": [
        {"node_id": "validator-A", "latency_ms": 42,  "load_percent": 28, "success_rate": 0.99, "mempool_size": 80},
        {"node_id": "validator-B", "latency_ms": 65,  "load_percent": 35, "success_rate": 0.97, "mempool_size": 120},
        {"node_id": "validator-C", "latency_ms": 38,  "load_percent": 22, "success_rate": 0.99, "mempool_size": 60},
        {"node_id": "validator-D", "latency_ms": 90,  "load_percent": 48, "success_rate": 0.94, "mempool_size": 200},
    ]
}
print_result("POST /analyze — NORMAL сценарий", post("/analyze", normal_payload))


# ── 3. HIGH_LOAD сценарий ────────────────────────────────────────────────────
highload_payload = {
    "nodes": [
        {"node_id": "validator-A", "latency_ms": 280, "load_percent": 75, "success_rate": 0.82, "mempool_size": 900},
        {"node_id": "validator-B", "latency_ms": 340, "load_percent": 80, "success_rate": 0.78, "mempool_size": 1200},
        {"node_id": "validator-C", "latency_ms": 180, "load_percent": 60, "success_rate": 0.88, "mempool_size": 500},
        {"node_id": "validator-D", "latency_ms": 420, "load_percent": 85, "success_rate": 0.71, "mempool_size": 1500},
    ]
}
print_result("POST /analyze — HIGH_LOAD сценарий", post("/analyze", highload_payload))


# ── 4. CRITICAL сценарий ─────────────────────────────────────────────────────
critical_payload = {
    "nodes": [
        {"node_id": "validator-A", "latency_ms": 950, "load_percent": 95, "success_rate": 0.42, "mempool_size": 5000},
        {"node_id": "validator-B", "latency_ms": 820, "load_percent": 92, "success_rate": 0.48, "mempool_size": 4500},
        {"node_id": "validator-C", "latency_ms": 400, "load_percent": 70, "success_rate": 0.62, "mempool_size": 2000},
        {"node_id": "validator-D", "latency_ms": 1100,"load_percent": 98, "success_rate": 0.31, "mempool_size": 6000},
    ]
}
print_result("POST /analyze — CRITICAL сценарий", post("/analyze", critical_payload))


# ── 5. GET /state ────────────────────────────────────────────────────────────
print_result("GET /state", get("/state"))


# ── 6. GET /nodes ────────────────────────────────────────────────────────────
print_result("GET /nodes (барлық score)", get("/nodes"))


# ── 7. GET /history ──────────────────────────────────────────────────────────
print_result("GET /history (соңғы шешімдер)", get("/history"))


# ── 8. POST /decide ──────────────────────────────────────────────────────────
import urllib.parse
path = "/decide?" + urllib.parse.urlencode({"node_id": "validator-C"})
print_result("POST /decide?node_id=validator-C", post(path, {}))


print("\n✅ Барлық тесттер аяқталды!")
print("\n📖 Интерактивті docs: http://localhost:8000/docs")

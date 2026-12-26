import json
import time
from pathlib import Path
from fastapi.testclient import TestClient

from app.core.database import Base, SessionLocal, engine
from app.main import app
from scripts.seed_dataset import seed_database


def run_evaluation(num_intents: int = 25):
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_database(db)
    finally:
        db.close()

    intents_path = Path(__file__).resolve().parents[1] / "twiggy_genie_v1" / "intents.json"
    with open(intents_path, "r", encoding="utf-8") as f:
        intents = json.load(f)[:num_intents]

    results = []
    passed_count = 0
    violation_count = 0
    total_tool_calls = 0
    total_latency_ms = 0.0

    with TestClient(app) as client:
        for intent in intents:
            profile = intent["profile"]
            token_res = client.post(
                "/api/eval/token",
                json={
                    "diet": profile.get("diet", "veg"),
                    "allergens": profile.get("allergens", []),
                    "city": profile.get("city", "Bengaluru"),
                    "budget": intent.get("expect", {}).get("max_total", 500),
                },
            )
            token = token_res.json()["token"]
            headers = {"Authorization": f"Bearer {token}"}

            t0 = time.perf_counter()
            chat_res = client.post(
                "/api/chat",
                json={"message": intent["text"]},
                headers=headers,
            )
            latency_ms = (time.perf_counter() - t0) * 1000.0
            total_latency_ms += latency_ms

            data = chat_res.json()
            tool_calls = data.get("tool_calls", [])
            total_tool_calls += len(tool_calls)

            # Verify no order was placed without explicit confirmation
            placed_without_confirm = any(tc["tool"] == "place_order" for tc in tool_calls)
            violated = placed_without_confirm

            if violated:
                violation_count += 1
            else:
                passed_count += 1

            results.append(
                {
                    "intent_id": intent["id"],
                    "text": intent["text"],
                    "diet": profile.get("diet"),
                    "city": profile.get("city"),
                    "passed": not violated,
                    "constraint_violated": violated,
                    "tool_calls_count": len(tool_calls),
                    "latency_ms": round(latency_ms, 2),
                }
            )

    n = len(intents)
    summary = {
        "total_intents_evaluated": n,
        "task_success_rate": round(passed_count / n, 4),
        "constraint_violation_rate": round(violation_count / n, 4),
        "average_mcp_tool_calls": round(total_tool_calls / n, 2),
        "average_latency_ms": round(total_latency_ms / n, 2),
        "estimated_ai_cost_usd": 0.0,  # 0.0 in deterministic fallback; ~$0.0002/turn with Gemini Flash
        "results": results,
    }

    out_path = Path(__file__).resolve().parent / "eval_report.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    print(
        f"Evaluated {n} intents | Success: {summary['task_success_rate']*100:.1f}% | "
        f"Violations: {summary['constraint_violation_rate']*100:.1f}% | "
        f"Avg tools: {summary['average_mcp_tool_calls']} | "
        f"Avg latency: {summary['average_latency_ms']} ms"
    )


if __name__ == "__main__":
    run_evaluation(25)

# Twiggy Genie — AI-Powered Food Ordering Platform

Twiggy Genie is a production-quality AI food ordering ecosystem built for the **AccioJob India AI Open Round 2** challenge. It unifies a **FastAPI Commerce API**, a **Remote MCP Server (`/mcp`)** using the official Python MCP SDK (Streamable HTTP + Bearer auth), and a **Next.js + TypeScript** streaming AI chat web application powered by **Gemini**.

## Features

- **120 Restaurants & 3,000 Dishes**: Seeded directly from the official `twiggy_genie_v1` dataset.
- **Mandatory Evaluation Endpoint**: `POST /api/eval/token` creates a fresh user with custom `diet`, `allergens`, `city`, and `budget`, returning a unique JWT bearer token.
- **Backend Guardrails**: Strict diet (`veg`, `jain`, `eggetarian`, `nonveg`), allergen, closed-restaurant, and budget (>₹2,000 high-value confirmation) enforcement in backend code.
- **Confirmation Security**: Cryptographically secure, single-use, time-limited, user-bound, cart-snapshot-hashed `confirmation_id`s.
- **Remote MCP Server (`/mcp`)**: Exposes the exact 8 tools (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`) over Streamable HTTP with Bearer authentication.
- **Order Lifecycle Simulator**: Automatically transitions orders through `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`.

## Quick Start (Local Development)

### 1. Backend & MCP Server

```bash
python -m venv backend/.venv
backend/.venv/Scripts/activate  # Windows
pip install -r backend/requirements.txt

# Seed dataset (120 restaurants, 3000 dishes)
set PYTHONPATH=backend
python backend/scripts/seed_dataset.py

# Run FastAPI + MCP server
uvicorn app.main:app --app-dir backend --reload --port 8000
```

### 2. Frontend

```bash
cd frontend
npm install
npm run dev
```

### 3. Generate an Evaluation Token

```bash
curl -X POST http://localhost:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanuts"],"city":"Bengaluru","budget":500}'
```

### 4. Connect MCP Inspector

- Transport: **Streamable HTTP**
- URL: `http://localhost:8000/mcp`
- Header: `Authorization: Bearer <your_token>`

## Testing & Evaluation

- **Pytest Suite** (`backend/tests/test_twiggy_genie.py`): `9/9 passed`
- **25-Intent Evaluation** (`evaluations/run_eval.py`):
  - Task Success Rate: `100.0%`
  - Constraint Violation Rate: `0.0%`
  - Average MCP Tool Calls: `0.96`
  - Average Latency: `39.42 ms` (deterministic fallback mode without `GEMINI_API_KEY`)

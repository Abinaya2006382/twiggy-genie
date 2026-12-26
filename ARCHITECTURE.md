# Twiggy Genie — Architecture

## System Overview

```mermaid
flowchart LR
    User[User / Browser] --> NextJS[Next.js Frontend]
    MCPClient[MCP Inspector / Claude] -->|Streamable HTTP + Bearer| MCP["/mcp Remote MCP Server"]
    NextJS -->|REST + SSE| FastAPI[FastAPI Backend]
    FastAPI --> Agent[Genie AI Agent - Gemini]
    Agent --> Services[Commerce & Guardrail Services]
    MCP --> Services
    Services --> DB[(PostgreSQL / SQLite)]
    Sim[Order Lifecycle Simulator] --> DB
```

## Key Architectural Decisions

1. **Shared Service Layer**: Both the REST API (`/api/*`) and the Remote MCP Server (`/mcp`) call `backend/app/services/commerce.py` and `backend/app/services/guardrails.py`, ensuring identical business rules, diet/allergen checks, and user isolation.
2. **Confirmation ID Security**: `preview_order` hashes the cart snapshot (restaurant + items + quantities + prices) and stores a cryptographically random `conf_*` token in `order_confirmations` with `user_id`, `expires_at`, and `used=False`. `place_order` validates all of these before creating an order.
3. **Prompt Injection Defense**: Restaurant descriptions and dish names are never interpolated into system instructions as trusted directives; all safety checks are enforced deterministically in Python.
4. **Distance-Based ETA**: `ETA = prep_minutes + max(5, round(haversine_km * 3.5))`.

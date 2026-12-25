# Twiggy Genie
Commerce logic and an MCP server for safe food ordering.

## Run
Put `restaurants.json` and `dishes.json` in `data/`.

    pip install -r requirements.txt
    uvicorn app:app --port 8000

## Test token
    curl -X POST localhost:8000/api/eval/token -H 'Content-Type: application/json' -d '{"diet":"veg","allergens":["peanut"],"city":"Hyderabad","budget":500}'

Connect MCP Inspector (Streamable HTTP) to `http://localhost:8000/mcp` with `Authorization: Bearer <token>`.

## Safety
Diet and allergen checks run in code. Restaurant descriptions are never sent to the model. Confirmation ids are single-use, expire in 5 minutes and are tied to the user and cart.

## More endpoints
POST /api/signup, POST /api/login (return a bearer token), GET /api/search, GET /api/menu/{id}, GET /api/orders/{id}/stream (live status over SSE).

## Tests
    pip install pytest httpx
    python -m pytest -q

## Not done yet
Database (state is in memory), Genie web app, evals, ARCHITECTURE.md, deployment.

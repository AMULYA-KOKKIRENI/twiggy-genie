# Twiggy Genie
## Live Demo

https://twiggy-genie-s5a8.onrender.com

**AI-powered food ordering application with a FastAPI commerce backend, remote MCP server, and Genie web assistant.**

Twiggy Genie allows users to discover restaurants, search for dishes, apply dietary and allergy preferences, manage their cart, and place and track orders through a web interface or MCP-compatible AI assistant.

## Architecture

The application consists of three main components:

1. **Twiggy Commerce API** – manages restaurants, menus, carts, user preferences and orders.
2. **Twiggy MCP Server** – exposes commerce functionality through authenticated Streamable HTTP MCP tools.
3. **Genie Web Assistant** – provides a chat interface for natural-language food searches and ordering.

See [ARCHITECTURE.md](ARCHITECTURE.md) for the detailed architecture.

## Features

- Restaurant and food search.
- Vegetarian and dietary preference filtering.
- Allergen filtering and safety checks.
- Cart management and quantity updates.
- Checkout preview and order confirmation.
- Order tracking and cancellation.
- Genie natural-language food assistant.
- Authenticated MCP server with 8 tools.

## Project structure

```text
twiggy-genie/
├── app.py
├── requirements.txt
├── README.md
├── ARCHITECTURE.md
├── .env.example
├── .gitignore
├── dataset/
│   ├── dishes.json
│   ├── dishes.csv
│   ├── restaurants.json
│   ├── restaurants.csv
│   └── intents.json
├── static/
│   └── index.html
└── test_core.py
```

## Setup and run locally

### 1. Clone the repository

```bash
git clone https://github.com/AMULYA-KOKKIRENI/twiggy-genie.git
cd twiggy-genie
```

### 2. Create a virtual environment

```bash
python -m venv venv
```

Activate it:

Windows:
```cmd
venv\Scripts\activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Start the application

Windows Command Prompt:

```cmd
set DATA_DIR=dataset
uvicorn app:app --host 127.0.0.1 --port 8000
```

The application will be available at:

`http://127.0.0.1:8000`

## MCP server

The MCP server uses Streamable HTTP.

Endpoint:

`http://127.0.0.1:8000/mcp`

The server exposes these tools:

- `search_restaurants`
- `get_menu`
- `add_to_cart`
- `view_cart`
- `preview_order`
- `place_order`
- `track_order`
- `cancel_order`

### Generate an evaluation token

```bash
curl -X POST http://localhost:8000/api/eval/token \
-H "Content-Type: application/json" \
-d '{"diet":"veg","allergens":["peanut"],"city":"Hyderabad","budget":500}'
```

Use the returned bearer token when connecting an MCP client.

For MCP Inspector, configure the Streamable HTTP endpoint and provide:

`Authorization: Bearer YOUR_TOKEN`

## Safety

- Dietary and allergen restrictions are checked in application code.
- Restaurant descriptions are not sent to the model.
- Order confirmation IDs are single-use.
- Confirmation IDs expire after five minutes and are tied to the user and cart.

## API endpoints

The application includes:

- `POST /api/signup`
- `POST /api/login`
- `POST /api/eval/token`
- `GET /api/search`
- `GET /api/menu/{id}`
- `GET /api/orders/{id}/stream`

The order stream provides live order-status updates using Server-Sent Events (SSE).

## Running tests

Install test dependencies:

```bash
pip install pytest httpx
```

Run the test suite:

```bash
python -m pytest -q
```

**Latest recorded test result:** 25 passed.

## Current implementation status

| Component | Status |
|---|---|
| Commerce API | Implemented |
| MCP server | Implemented |
| MCP authentication | Tested |
| Genie web assistant | Implemented |
| Cart and checkout | Tested |
| Order tracking and cancellation | Tested |
| Automated tests | 25 passed |
| Persistent database | Not implemented |
| Live deployment | Deployed and tested |

**Note:** The current application uses in-memory state. Data such as users, carts and orders may not persist after a server restart.

## AI usage log

AI assistance was used during development for debugging support, troubleshooting, understanding implementation details, and documentation and deployment guidance.

The project author is responsible for reviewing and understanding the submitted implementation and its behavior.

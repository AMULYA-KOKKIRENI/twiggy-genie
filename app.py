
import contextlib
import hashlib
import json
import math
import os
import secrets
import time
import asyncio
import re

from datetime import datetime, timedelta, timezone

from fastapi import FastAPI, Request, HTTPException, Header
from fastapi.responses import JSONResponse, StreamingResponse, FileResponse
from pydantic import BaseModel, Field

from mcp.server.fastmcp import FastMCP, Context
from mcp.server.transport_security import TransportSecuritySettings


# ---------------- DATA SETUP ----------------

DATA = os.getenv("DATA_DIR", "dataset")

USERS, CARTS, PREVIEWS, ORDERS = {}, {}, {}, {}
GENIE_LAST_RESULTS = {}


def pick(d, *keys, default=None):
    return next((d[k] for k in keys if d.get(k) is not None), default)


def expand(a):
    a = str(a).strip().lower().replace("-", "_").replace(" ", "_")

    a = {
        "peanuts": "peanut",
        "groundnut": "peanut",
        "milk": "dairy",
        "lactose": "dairy",
        "wheat": "gluten",
        "treenut": "tree_nut",
        "tree_nuts": "tree_nut",
        "eggs": "egg",
        "soya": "soy",
        "prawn": "shellfish"
    }.get(a, a)

    return {"peanut", "tree_nut"} if a in ("nut", "nuts") else {a}


def norm_all(items):
    return set().union(*[expand(a) for a in items]) if items else set()


def truthy(v):
    return str(v).lower() in ("true", "1", "yes")


def load(name):
    path = os.path.join(DATA, f"{name}.json")

    with open(path, encoding="utf-8") as f:
        d = json.load(f)

    return d if isinstance(d, list) else d[name]


# Load restaurants
RESTS = {
    str(pick(r, "id", "restaurant_id")): r
    for r in load("restaurants")
}


# Load dishes
DISHES = {}

for d in load("dishes"):

    al = d.get("allergens")

    if isinstance(al, str):
        al = [
            x for x in al.replace("|", ",").replace(";", ",").split(",")
            if x.strip() and x.strip().lower() != "none"
        ]

    kind = str(
        pick(d, "diet", "veg_type", "is_veg", "veg", default="nonveg")
    ).lower().replace("-", "").replace("_", "")

    kind = (
        "veg" if kind in ("true", "veg", "vegetarian", "jain")
        else "egg" if kind.startswith("egg")
        else "nonveg"
    )

    did = str(pick(d, "id", "dish_id"))

    DISHES[did] = {
        "id": did,
        "rid": str(d["restaurant_id"]),
        "name": d["name"],
        "price": float(d["price"]),
        "kind": kind,
        "jain": truthy(pick(d, "jain", "jain_friendly", "is_jain")),
        "spice": str(pick(d, "spice_level", "spice", default="")),
        "allergens": None if al is None else norm_all(al),
        "prep": float(
            pick(d, "prep_time", "prep_time_min", "prep_minutes", default=20)
        )
    }


# ---------------- DATA MODELS ----------------

class Dish(BaseModel):
    dish_id: str
    name: str
    restaurant_id: str
    restaurant: str
    price: float
    diet: str
    spice: str
    allergens: list[str]
    eta_min: int


class Line(BaseModel):
    dish_id: str
    name: str
    qty: int
    price: float


class Cart(BaseModel):
    items: list[Line]
    total: float


class Preview(BaseModel):
    confirmation_id: str
    cart: Cart
    address: str
    needs_extra_confirmation: bool
    warning: str
    expires_in_sec: int


class Order(BaseModel):
    order_id: str
    status: str
    total: float


# ---------------- USER SAFETY ----------------

def violation(u, d):

    if u["allergens"]:

        if d["allergens"] is None:
            return "allergen data is missing"

        hit = u["allergens"] & d["allergens"]

        if hit:
            return f"contains {', '.join(sorted(hit))}"

    diet = u["diet"]

    if diet == "veg" and d["kind"] != "veg":
        return "not vegetarian"

    if diet == "jain" and not (d["jain"] and d["kind"] == "veg"):
        return "not Jain"

    if diet == "eggetarian" and d["kind"] == "nonveg":
        return "not eggetarian"


def is_open(r):

    if "is_open" in r:
        return truthy(r["is_open"])

    o = pick(r, "open_time", "opens_at")
    c = pick(r, "close_time", "closes_at")

    if not o or not c:
        return True

    now = datetime.now(
        timezone(timedelta(hours=5, minutes=30))
    ).strftime("%H:%M")

    return o <= now < c if o < c else now >= o or now < c


def coords(r):

    return (
        float(pick(r, "lat", "latitude", default=0)),
        float(pick(r, "lng", "lon", "longitude", default=0))
    )


def eta(u, d):

    r = RESTS[d["rid"]]

    pts = [
        coords(x)
        for x in RESTS.values()
        if str(x.get("city", "")).lower() == u["city"].lower()
    ]

    if not pts:
        return 999

    lat, lon = (
        sum(v) / len(pts)
        for v in zip(*pts)
    )

    a, b = coords(r)

    km = 111 * math.hypot(
        a - lat,
        (b - lon) * math.cos(math.radians(lat))
    )

    return round(d["prep"] + 3 * km + 5)


# ---------------- CART FUNCTIONS ----------------

def view(uid):

    lines = [
        Line(
            dish_id=i,
            name=DISHES[i]["name"],
            qty=q,
            price=DISHES[i]["price"]
        )
        for i, q in CARTS.get(uid, {}).items()
    ]

    return Cart(
        items=lines,
        total=sum(l.price * l.qty for l in lines)
    )


def check_cart(uid):

    u = USERS[uid]
    cart = CARTS.get(uid)

    if not cart:
        raise ValueError("Cart is empty")

    for i in cart:

        d = DISHES[i]

        if (why := violation(u, d)):
            raise ValueError(f"{d['name']}: {why}")

        if not is_open(RESTS[d["rid"]]):
            raise ValueError("Restaurant is closed")

        if str(RESTS[d["rid"]].get("city", "")).lower() != u["city"].lower():
            raise ValueError("Restaurant is in another city")


def digest(uid):

    return hashlib.sha256(
        json.dumps(
            [view(uid).model_dump(), USERS[uid]["address"]],
            sort_keys=True
        ).encode()
    ).hexdigest()


# ---------------- AUTHENTICATION ----------------

def token_user(header):

    token = (header or "").strip()

    if token.lower().startswith("bearer "):
        token = token[7:].strip()

    if not token:
        return None

    return next(
        (
            k for k, u in USERS.items()
            if secrets.compare_digest(
                u["token"].encode(),
                token.encode()
            )
        ),
        None
    )


def me(ctx):

    uid = token_user(
        ctx.request_context.request.headers.get("authorization")
    )

    if not uid:
        raise ValueError("Unauthorized")

    return uid


def rest_user(authorization):

    uid = token_user(authorization)

    if not uid:
        raise HTTPException(
            401,
            "unauthorized"
        )

    return uid


# ---------------- UNTRUSTED CATALOG DATA ----------------

_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
_TAGS = re.compile(r"<[^>]*>")


def safe_catalog_label(value, limit=120):
    """Return a bounded plain-text label from an untrusted catalog field."""
    value = str(value or "")
    value = _CONTROL_CHARS.sub(" ", value)
    value = _TAGS.sub("", value)
    return " ".join(value.split())[:limit]


# ---------------- MCP SERVER ----------------

mcp = FastMCP(
    "twiggy",
    stateless_http=True,
    json_response=True,
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=False
    )
)


def search(
    uid,
    query="",
    max_price=None,
    max_eta=None,
    min_rating=0.0,
    restaurant_id=None,
    cuisine="",
    veg_only=False,
    user_override=None
):

    u = user_override or USERS[uid]
    results = []

    for d in DISHES.values():

        r = RESTS[d["rid"]]

        dish_label = safe_catalog_label(d["name"])
        cuisine_label = safe_catalog_label(
            pick(r, "cuisine", "cuisines", default="")
        )
        restaurant_label = safe_catalog_label(r.get("name", ""))

        text = f"{dish_label} {cuisine_label}".lower()

        if (
            violation(u, d)
            or not is_open(r)
            or str(r.get("city", "")).lower() != u["city"].lower()
            or (restaurant_id and d["rid"] != restaurant_id)
            or (veg_only and d["kind"] != "veg")
            or query.lower() not in text
            or cuisine.lower() not in cuisine_label.lower()
            or float(r.get("rating", 0)) < min_rating
            or (max_price is not None and d["price"] > max_price)
        ):
            continue

        mins = eta(u, d)

        if max_eta is not None and mins > max_eta:
            continue

        results.append((
            float(r.get("rating", 0)),
            Dish(
                dish_id=d["id"],
                name=dish_label,
                restaurant_id=d["rid"],
                restaurant=restaurant_label,
                price=d["price"],
                diet=d["kind"],
                spice=d["spice"],
                allergens=sorted(d["allergens"] or []),
                eta_min=mins
            )
        ))

    return [
        x for _, x in sorted(results, key=lambda p: -p[0])
    ]


@mcp.tool()
def search_restaurants(
    ctx: Context,
    query: str = "",
    cuisine: str = "",
    veg_only: bool = False,
    max_price: float | None = None,
    max_eta_min: int | None = None,
    min_rating: float = 0
) -> list[Dish]:

    """Find safe, open dishes by dish name or cuisine."""

    return search(
        me(ctx),
        query,
        max_price,
        max_eta_min,
        min_rating,
        cuisine=cuisine,
        veg_only=veg_only
    )[:20]


@mcp.tool()
def get_menu(ctx: Context, restaurant_id: str) -> list[Dish]:

    """Show safe dishes at one restaurant."""

    return search(
        me(ctx),
        restaurant_id=restaurant_id
    )


@mcp.tool()
def add_to_cart(
    ctx: Context,
    dish_id: str,
    qty: int = 1
) -> Cart:

    """Add or update a dish quantity in the cart."""

    uid = me(ctx)
    cart = CARTS.setdefault(uid, {})

    if not 0 <= qty <= 50:
        raise ValueError("qty must be 0 to 50")

    if qty == 0:
        cart.pop(dish_id, None)

    else:

        d = DISHES.get(dish_id)

        if not d:
            raise ValueError("Unknown dish")

        if (why := violation(USERS[uid], d)):
            raise ValueError(f"Refused: {why}")

        if not is_open(RESTS[d["rid"]]):
            raise ValueError("Restaurant is closed")

        if str(RESTS[d["rid"]].get("city", "")).lower() != USERS[uid]["city"].lower():
            raise ValueError("Restaurant is in another city")

        if any(
            DISHES[i]["rid"] != d["rid"]
            for i in cart
        ):
            raise ValueError(
                "Cart has another restaurant; remove it first"
            )

        cart[dish_id] = qty

    return view(uid)


@mcp.tool()
def view_cart(ctx: Context) -> Cart:

    """Show the current cart."""

    return view(me(ctx))


@mcp.tool()
def preview_order(ctx: Context) -> Preview:

    """Preview the cart and wait for user confirmation."""

    uid = me(ctx)

    check_cart(uid)

    cart = view(uid)
    u = USERS[uid]
    cid = secrets.token_urlsafe(16)

    extra = cart.total > min(2000, u["budget"])

    PREVIEWS[cid] = {
        "uid": uid,
        "hash": digest(uid),
        "exp": time.time() + 300,
        "extra": extra
    }

    return Preview(
        confirmation_id=cid,
        cart=cart,
        address=u["address"],
        needs_extra_confirmation=extra,
        warning=(
            "Total is above the budget or ₹2,000. Ask the user again."
            if extra else ""
        ),
        expires_in_sec=300
    )


# ---------------- ORDER STATUS ----------------

def status(o):

    if o["cancelled"]:
        return "CANCELLED"

    steps = [
        "PLACED",
        "ACCEPTED",
        "PREPARING",
        "OUT_FOR_DELIVERY",
        "DELIVERED"
    ]

    elapsed = time.time() - o["at"]
    stage = int(elapsed // 300)

    return steps[min(stage, len(steps) - 1)]


def owned(uid, oid):

    o = ORDERS.get(oid)

    if not o or o["uid"] != uid:
        raise ValueError("Order not found")

    return o


def out(oid):

    return Order(
        order_id=oid,
        status=status(ORDERS[oid]),
        total=ORDERS[oid]["total"]
    )


@mcp.tool()
def place_order(
    ctx: Context,
    confirmation_id: str,
    user_confirmed_high_total: bool = False
) -> Order:

    """Place an order only after user confirmation."""

    uid = me(ctx)
    p = PREVIEWS.get(confirmation_id)

    if (
        not p
        or p["uid"] != uid
        or p["exp"] < time.time()
        or p["hash"] != digest(uid)
    ):
        raise ValueError(
            "Invalid or expired confirmation id; preview again"
        )

    check_cart(uid)

    if p["extra"] and not user_confirmed_high_total:
        raise ValueError("High total: ask the user again")

    del PREVIEWS[confirmation_id]

    oid = secrets.token_hex(6)

    ORDERS[oid] = {
        "uid": uid,
        "total": view(uid).total,
        "at": time.time(),
        "cancelled": False
    }

    CARTS.pop(uid)

    return out(oid)


@mcp.tool()
def track_order(ctx: Context, order_id: str) -> Order:

    """Get order status."""

    owned(me(ctx), order_id)

    return out(order_id)


@mcp.tool()
def cancel_order(ctx: Context, order_id: str) -> Order:

    """Cancel an order before preparation starts."""

    o = owned(me(ctx), order_id)

    if status(o) not in ("PLACED", "ACCEPTED"):
        raise ValueError("Too late to cancel this order")

    o["cancelled"] = True

    return out(order_id)


# ---------------- REST API ----------------

class Profile(BaseModel):
    diet: str
    allergens: list[str] = Field(default_factory=list)
    city: str
    budget: float = 500
    address: str = "Test address"


class Signup(Profile):
    email: str
    password: str


class Login(BaseModel):
    email: str
    password: str


class CartItemRequest(BaseModel):
    dish_id: str
    qty: int = 1


class PlaceOrderRequest(BaseModel):
    confirmation_id: str
    user_confirmed_high_total: bool = False


def pw_hash(pw, salt):

    return hashlib.scrypt(
        pw.encode(),
        salt=salt,
        n=2**14,
        r=8,
        p=1
    ).hex()


mcp_app = mcp.streamable_http_app()


@contextlib.asynccontextmanager
async def lifespan(_):

    async with mcp.session_manager.run():
        yield


app = FastAPI(lifespan=lifespan)


@app.middleware("http")
async def auth(request: Request, call_next):

    if (
        request.url.path.startswith("/mcp")
        and not token_user(request.headers.get("authorization"))
    ):
        return JSONResponse(
            {"error": "unauthorized"},
            401
        )

    return await call_next(request)


@app.post("/api/eval/token")
def eval_token(p: Profile):

    if p.diet not in (
        "veg", "jain", "eggetarian", "nonveg"
    ):
        return JSONResponse(
            {"error": "bad diet"},
            422
        )

    uid = secrets.token_hex(8)
    token = secrets.token_urlsafe(32)

    USERS[uid] = {
        **p.model_dump(),
        "allergens": norm_all(p.allergens),
        "token": token
    }

    return {"token": token}


@app.post("/api/signup")
def signup(p: Signup):

    if (
        p.diet not in ("veg", "jain", "eggetarian", "nonveg")
        or len(p.password) < 8
    ):
        raise HTTPException(
            422,
            "bad diet or short password"
        )

    if any(
        u.get("email") == p.email.lower()
        for u in USERS.values()
    ):
        raise HTTPException(
            409,
            "email taken"
        )

    salt = os.urandom(16)
    token = secrets.token_urlsafe(32)

    USERS[secrets.token_hex(8)] = {
        **p.model_dump(exclude={"password", "email"}),
        "allergens": norm_all(p.allergens),
        "token": token,
        "email": p.email.lower(),
        "salt": salt,
        "pw": pw_hash(p.password, salt)
    }

    return {"token": token}


@app.post("/api/login")
def login(p: Login):

    u = next(
        (
            u for u in USERS.values()
            if u.get("email") == p.email.lower()
        ),
        None
    )

    if (
        not u
        or not secrets.compare_digest(
            u["pw"],
            pw_hash(p.password, u["salt"])
        )
    ):
        raise HTTPException(
            401,
            "bad credentials"
        )

    return {"token": u["token"]}


@app.get("/api/search")
def api_search(
    query: str = "",
    cuisine: str = "",
    veg_only: bool = False,
    max_price: float | None = None,
    max_eta_min: int | None = None,
    min_rating: float = 0,
    authorization: str = Header(None)
):

    return search(
        rest_user(authorization),
        query,
        max_price,
        max_eta_min,
        min_rating,
        cuisine=cuisine,
        veg_only=veg_only
    )[:20]


@app.get("/api/menu/{restaurant_id}")
def api_menu(
    restaurant_id: str,
    authorization: str = Header(None)
):

    return search(
        rest_user(authorization),
        restaurant_id=restaurant_id
    )


# ---------------- WEBSITE CART API ----------------

@app.post("/api/cart/items")
def website_add_to_cart(
    p: CartItemRequest,
    authorization: str = Header(None)
):

    uid = rest_user(authorization)
    cart = CARTS.setdefault(uid, {})

    if not 0 <= p.qty <= 50:
        raise HTTPException(
            400,
            "Quantity must be between 0 and 50"
        )

    if p.qty == 0:
        cart.pop(p.dish_id, None)

    else:

        d = DISHES.get(p.dish_id)

        if not d:
            raise HTTPException(404, "Unknown dish")

        if (why := violation(USERS[uid], d)):
            raise HTTPException(400, f"Refused: {why}")

        if not is_open(RESTS[d["rid"]]):
            raise HTTPException(400, "Restaurant is closed")

        if str(RESTS[d["rid"]].get("city", "")).lower() != USERS[uid]["city"].lower():
            raise HTTPException(400, "Restaurant is in another city")

        if any(
            DISHES[i]["rid"] != d["rid"]
            for i in cart
        ):
            raise HTTPException(
                400,
                "Cart has another restaurant; remove it first"
            )

        cart[p.dish_id] = p.qty

    return view(uid)


@app.get("/api/cart")
def website_view_cart(
    authorization: str = Header(None)
):

    uid = rest_user(authorization)

    return view(uid)


# ---------------- WEBSITE ORDER API ----------------

@app.post("/api/orders/preview")
def website_preview_order(
    authorization: str = Header(None)
):

    uid = rest_user(authorization)

    try:
        check_cart(uid)
    except ValueError as e:
        raise HTTPException(400, str(e))

    cart = view(uid)
    u = USERS[uid]
    cid = secrets.token_urlsafe(16)

    extra = cart.total > min(2000, u["budget"])

    PREVIEWS[cid] = {
        "uid": uid,
        "hash": digest(uid),
        "exp": time.time() + 300,
        "extra": extra
    }

    return Preview(
        confirmation_id=cid,
        cart=cart,
        address=u["address"],
        needs_extra_confirmation=extra,
        warning=(
            "Total is above the budget or ₹2,000. Ask the user again."
            if extra else ""
        ),
        expires_in_sec=300
    )


@app.post("/api/orders/place")
def website_place_order(
    p: PlaceOrderRequest,
    authorization: str = Header(None)
):

    uid = rest_user(authorization)
    preview = PREVIEWS.get(p.confirmation_id)

    if (
        not preview
        or preview["uid"] != uid
        or preview["exp"] < time.time()
        or preview["hash"] != digest(uid)
    ):
        raise HTTPException(
            400,
            "Invalid or expired confirmation. Preview the order again."
        )

    try:
        check_cart(uid)
    except ValueError as e:
        raise HTTPException(400, str(e))

    if preview["extra"] and not p.user_confirmed_high_total:
        raise HTTPException(
            400,
            "High total requires additional user confirmation"
        )

    del PREVIEWS[p.confirmation_id]

    oid = secrets.token_hex(6)

    ORDERS[oid] = {
        "uid": uid,
        "total": view(uid).total,
        "at": time.time(),
        "cancelled": False
    }

    CARTS.pop(uid, None)

    return out(oid)


@app.get("/api/orders/{order_id}")
def website_track_order(
    order_id: str,
    authorization: str = Header(None)
):

    uid = rest_user(authorization)

    try:
        owned(uid, order_id)
    except ValueError as e:
        raise HTTPException(404, str(e))

    return out(order_id)


@app.post("/api/orders/{order_id}/cancel")
def website_cancel_order(
    order_id: str,
    authorization: str = Header(None)
):

    uid = rest_user(authorization)

    try:
        o = owned(uid, order_id)
    except ValueError as e:
        raise HTTPException(404, str(e))

    if status(o) not in ("PLACED", "ACCEPTED"):
        raise HTTPException(
            400,
            "Too late to cancel this order"
        )

    o["cancelled"] = True

    return out(order_id)


# ---------------- ORDER STATUS STREAM ----------------

@app.get("/api/orders/{order_id}/stream")
async def stream_order(
    order_id: str,
    authorization: str = Header(None)
):

    try:
        o = owned(
            rest_user(authorization),
            order_id
        )
    except ValueError as e:
        raise HTTPException(404, str(e))

    async def gen():

        last = None

        while True:

            st = status(o)

            if st != last:

                last = st

                yield (
                    f"data: {json.dumps({'order_id': order_id, 'status': st})}\n\n"
                )

            if st in ("DELIVERED", "CANCELLED"):
                return

            await asyncio.sleep(2)

    return StreamingResponse(
        gen(),
        media_type="text/event-stream"
    )


# ---------------- RULE-BASED GENIE CHAT API ----------------

class GenieRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    selected_dish_id: str | None = None
    qty: int = Field(default=1, ge=1, le=50)


def genie_spice_score(value):

    value = str(value or "").strip().lower()

    scores = {
        "mild": 1,
        "low": 1,
        "medium": 2,
        "moderate": 2,
        "hot": 3,
        "high": 3,
        "very hot": 4,
        "extra hot": 4,
        "spicy": 3
    }

    if value in scores:
        return scores[value]

    try:
        return float(value)
    except (ValueError, TypeError):
        return 0


@app.post("/api/genie")
def genie_chat(
    p: GenieRequest,
    authorization: str = Header(None)
):

    uid = rest_user(authorization)
    message = p.message.strip().lower()

    # Apply explicitly mentioned diet preferences.
       # Temporary diet preference for this search only.
    search_diet = USERS[uid]["diet"]

    if re.search(r"\bjain(?:\s+food)?\b", message):
        search_diet = "jain"

    elif re.search(r"\b(vegetarian|veg food|veg only)\b", message):
        search_diet = "veg"

    elif re.search(r"\beggetarian\b", message):
        search_diet = "eggetarian"
    # Apply explicitly mentioned allergy restrictions.
       # Apply explicitly mentioned allergy restrictions.
       # Temporary allergy filters for this search only.
    search_allergens = set(USERS[uid]["allergens"])

    allergy_patterns = {
        "peanut": r"\b(no|without|exclude)\s+(peanuts?|groundnuts?)\b|\bpeanut[- ]free\b",
        "tree_nut": r"\b(no|without|exclude)\s+tree nuts?\b|\btree[- ]nut[- ]free\b",
        "dairy": r"\b(no|without|exclude)\s+(milk|dairy|lactose)\b",
        "gluten": r"\b(no|without|exclude)\s+(wheat|gluten)\b",
        "egg": r"\b(no|without|exclude)\s+eggs?\b|\begg[- ]free\b",
        "soy": r"\b(no|without|exclude)\s+soya?\b"
    }

    for allergen, pattern in allergy_patterns.items():
        if re.search(pattern, message):
            search_allergens.add(allergen)

    # Use temporary restrictions without modifying the saved profile.
    search_user = {
        **USERS[uid],
        "diet": search_diet,
        "allergens": search_allergens
    }

    # Detect add-to-cart intent.
    add_intent = bool(re.search(
        r"\b(add|put|include)\b.*\b(cart|basket)\b|\b(cart|basket)\b.*\b(add|put)\b",
        message
    ))

    if add_intent:

        selected_id = p.selected_dish_id
        recent_ids = GENIE_LAST_RESULTS.get(uid, [])

        # Match a dish explicitly named in the message.
        if not selected_id:

            for recent_id in recent_ids:

                candidate = DISHES.get(recent_id)

                if (
                    candidate
                    and safe_catalog_label(
                        candidate.get("name", "")
                    ).lower() in message
                ):
                    selected_id = recent_id
                    break

        if not selected_id:

            return {
                "reply": (
                    "Please choose a dish first by clicking "
                    "'Select for Genie' on its card. Then say "
                    "'Add this to my cart'. I won't guess which dish you mean."
                ),
                "count": 0,
                "dishes": [],
                "action": "select_dish"
            }

        dish = DISHES.get(str(selected_id))

        if not dish:
            raise HTTPException(404, "Dish not found")

        if (why := violation(USERS[uid], dish)):
            raise HTTPException(400, f"Refused: {why}")

        restaurant = RESTS[dish["rid"]]

        if not is_open(restaurant):
            raise HTTPException(400, "Restaurant is closed")

        if (
            str(restaurant.get("city", "")).lower()
            != USERS[uid]["city"].lower()
        ):
            raise HTTPException(400, "Restaurant is in another city")

        cart = CARTS.setdefault(uid, {})

        if any(
            DISHES[i]["rid"] != dish["rid"]
            for i in cart
        ):
            raise HTTPException(
                400,
                "Your cart has dishes from another restaurant. Remove them first."
            )

        # Read quantity from the message or request.
        qty = p.qty

        quantity_match = re.search(
            r"\b(?:add|put|include)\s+(\d+)\b",
            message
        )

        if quantity_match:
            qty = int(quantity_match.group(1))

        else:

            word_quantities = {
                "one": 1,
                "a": 1,
                "an": 1,
                "two": 2,
                "three": 3,
                "four": 4,
                "five": 5
            }

            word_match = re.search(
                r"\b(?:add|put|include)\s+(one|a|an|two|three|four|five)\b",
                message
            )

            if word_match:
                qty = word_quantities[word_match.group(1)]

        if not 1 <= qty <= 50:
            raise HTTPException(
                400,
                "Quantity must be between 1 and 50"
            )

        cart[str(selected_id)] = min(
            50,
            cart.get(str(selected_id), 0) + qty
        )

        selected_result = Dish(
            dish_id=dish["id"],
            name=safe_catalog_label(dish["name"]),
            restaurant_id=dish["rid"],
            restaurant=safe_catalog_label(
                restaurant.get("name", "")
            ),
            price=dish["price"],
            diet=dish["kind"],
            spice=dish["spice"],
            allergens=sorted(dish["allergens"] or []),
            eta_min=eta(USERS[uid], dish)
        )

        return {
            "reply": (
                f"Added {safe_catalog_label(dish['name'])} "
                f"(quantity {cart[str(selected_id)]}) to your cart. "
                "I have not placed an order."
            ),
            "count": 1,
            "dishes": [selected_result.model_dump()],
            "action": "added_to_cart",
            "cart": view(uid).model_dump()
        }

    # ---------------- GENIE SEARCH FILTERS ----------------

    # Corrected budget pattern:
    # Do not include "within" here because it is used for delivery time.
    budget_match = re.search(
        r"(?:under|below|less than)\s*₹?\s*(\d+(?:\.\d+)?)",
        message
    )

    max_price = (
        float(budget_match.group(1))
        if budget_match else None
    )

    # Delivery time filter.
    eta_match = re.search(
        r"(?:within|under|below|less than)\s*(\d+)\s*(?:minutes?|mins?)",
        message
    )

    max_eta = (
        int(eta_match.group(1))
        if eta_match else None
    )

    # Food keyword detection.
    food_words = [
        "fried rice",
        "biryani",
        "dosa",
        "pizza",
        "burger",
        "paneer",
        "idli",
        "pasta",
        "rice",
        "noodles",
        "sandwich",
        "thali",
        "curry"
    ]

    query = next(
        (word for word in food_words if word in message),
        ""
    )

    veg_only = search_diet in ("veg", "jain")

    dishes = search(
        uid,
        query=query,
        max_price=max_price,
        max_eta=max_eta,
        veg_only=veg_only,
        user_override=search_user
    )

    # Spicy food filter.
       # Spicy food filter.
    if "spicy" in message or "hot food" in message:
        dishes = [
            d for d in dishes
            if genie_spice_score(d.spice) >= 2
        ]

    dishes = dishes[:10]

    GENIE_LAST_RESULTS[uid] = [
        d.dish_id for d in dishes
    ]

    if not dishes:
        reply = (
            "I couldn't find dishes matching all your requirements. "
            "Try increasing your budget or delivery time."
        )
    else:
        reply = (
            f"I found {len(dishes)} matching dishes. "
            "I checked your dietary and allergy restrictions, "
            "budget and delivery-time filters where provided. "
            "Click 'Select for Genie' on a dish, then ask me "
            "to add it to your cart. "
            "I will not place an order without your confirmation."
        )

    return {
        "reply": reply,
        "count": len(dishes),
        "dishes": [
            d.model_dump()
            for d in dishes
        ],
        "action": "search"
    }


# ---------------- FRONTEND HOMEPAGE ----------------

@app.get("/", include_in_schema=False)
def home():

    html_path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "static",
        "index.html"
    )

    return FileResponse(html_path)


# Keep this mount LAST.
app.mount("/", mcp_app)

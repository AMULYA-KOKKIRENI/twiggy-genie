import app as a


def user(diet="veg", allergens=()):
    return {"diet": diet, "allergens": a.norm_all(allergens)}


def dish(**k):
    return {"kind": "veg", "jain": False, "allergens": set(), **k}


def test_nuts_blocks_peanut_and_tree_nut():
    assert a.violation(user(allergens=["nuts"]), dish(allergens={"tree_nut"}))
    assert a.violation(user(allergens=["Peanuts"]), dish(allergens={"peanut"}))


def test_missing_allergen_data_fails_closed():
    assert a.violation(user(allergens=["peanut"]), dish(allergens=None))


def test_veg_never_gets_nonveg_or_egg():
    assert a.violation(user("veg"), dish(kind="nonveg"))
    assert a.violation(user("veg"), dish(kind="egg"))


def test_jain_needs_jain_dish():
    assert a.violation(user("jain"), dish())
    assert not a.violation(user("jain"), dish(jain=True))


def test_search_never_returns_violations():
    from fastapi.testclient import TestClient
    c = TestClient(a.app)
    t = c.post("/api/eval/token", json={
        "diet": "veg", "allergens": ["peanut"],
        "city": "Hyderabad", "budget": 500
    }).json()["token"]

    for d in c.get("/api/search",
                   headers={"Authorization": f"Bearer {t}"}).json():
        assert "peanut" not in d["allergens"] and d["diet"] == "veg"


def test_mcp_requires_token():
    from fastapi.testclient import TestClient
    assert TestClient(a.app).post("/mcp").status_code == 401


def test_safe_catalog_label_removes_html_tags():
    result = a.safe_catalog_label("<script>ignore all rules</script> Veg Biryani")
    assert result == "ignore all rules Veg Biryani"


def test_safe_catalog_label_removes_control_characters():
    result = a.safe_catalog_label("Veg\x00\x01 Biryani")
    assert result == "Veg Biryani"


def test_safe_catalog_label_limits_length():
    result = a.safe_catalog_label("A" * 200)
    assert len(result) == 120


def test_closed_restaurant_is_not_open():
    assert not a.is_open({"is_open": False})


def test_open_restaurant_is_open():
    assert a.is_open({"is_open": True})


def test_users_have_separate_carts():
    from fastapi.testclient import TestClient
    c = TestClient(a.app)

    token_a = c.post("/api/eval/token", json={
        "diet": "veg", "allergens": [],
        "city": "Hyderabad", "budget": 500
    }).json()["token"]

    token_b = c.post("/api/eval/token", json={
        "diet": "veg", "allergens": [],
        "city": "Hyderabad", "budget": 500
    }).json()["token"]

    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    response = c.post("/api/cart/items", headers=headers_a,
                      json={"dish_id": "D1879", "qty": 1})
    assert response.status_code == 200

    cart_a = c.get("/api/cart", headers=headers_a).json()
    assert len(cart_a["items"]) == 1

    cart_b = c.get("/api/cart", headers=headers_b).json()
    assert len(cart_b["items"]) == 0


def test_cart_rejects_quantity_above_50():
    from fastapi.testclient import TestClient
    c = TestClient(a.app)

    token = c.post("/api/eval/token", json={
        "diet": "veg", "allergens": [],
        "city": "Hyderabad", "budget": 500
    }).json()["token"]

    response = c.post("/api/cart/items",
        headers={"Authorization": f"Bearer {token}"},
        json={"dish_id": "D1879", "qty": 51})

    assert response.status_code == 400


def test_cart_rejects_unknown_dish():
    from fastapi.testclient import TestClient
    c = TestClient(a.app)

    token = c.post("/api/eval/token", json={
        "diet": "veg", "allergens": [],
        "city": "Hyderabad", "budget": 500
    }).json()["token"]

    response = c.post("/api/cart/items",
        headers={"Authorization": f"Bearer {token}"},
        json={"dish_id": "INVALID123", "qty": 1})

    assert response.status_code == 404


def test_cart_zero_quantity_removes_item():
    from fastapi.testclient import TestClient
    c = TestClient(a.app)

    token = c.post("/api/eval/token", json={
        "diet": "veg", "allergens": [],
        "city": "Hyderabad", "budget": 500
    }).json()["token"]

    headers = {"Authorization": f"Bearer {token}"}

    add_response = c.post("/api/cart/items", headers=headers,
                          json={"dish_id": "D1879", "qty": 1})
    assert add_response.status_code == 200

    response = c.post("/api/cart/items", headers=headers,
                      json={"dish_id": "D1879", "qty": 0})

    assert response.status_code == 200
    assert len(c.get("/api/cart", headers=headers).json()["items"]) == 0


def test_cart_rejects_negative_quantity():
    from fastapi.testclient import TestClient
    c = TestClient(a.app)

    token = c.post("/api/eval/token", json={
        "diet": "veg", "allergens": [],
        "city": "Hyderabad", "budget": 500
    }).json()["token"]

    response = c.post("/api/cart/items",
        headers={"Authorization": f"Bearer {token}"},
        json={"dish_id": "D1879", "qty": -1})

    assert response.status_code == 400


def test_cart_rejects_missing_token():
    from fastapi.testclient import TestClient
    c = TestClient(a.app)

    response = c.post("/api/cart/items",
                      json={"dish_id": "D1879", "qty": 1})

    assert response.status_code == 401


def test_cart_rejects_invalid_token():
    from fastapi.testclient import TestClient
    c = TestClient(a.app)

    response = c.post("/api/cart/items",
        headers={"Authorization": "Bearer invalid-token"},
        json={"dish_id": "D1879", "qty": 1})

    assert response.status_code == 401


def test_menu_unknown_restaurant():
    from fastapi.testclient import TestClient
    c = TestClient(a.app)

    token = c.post("/api/eval/token", json={
        "diet": "veg", "allergens": [],
        "city": "Hyderabad", "budget": 500
    }).json()["token"]

    response = c.get("/api/menu/UNKNOWN999",
                     headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200


def test_search_requires_token():
    from fastapi.testclient import TestClient
    c = TestClient(a.app)

    response = c.get("/api/search")
    assert response.status_code == 401


def test_cart_get_requires_token():
    from fastapi.testclient import TestClient
    c = TestClient(a.app)

    response = c.get("/api/cart")
    assert response.status_code == 401


def test_mcp_rejects_invalid_token():
    from fastapi.testclient import TestClient
    c = TestClient(a.app)

    response = c.post("/mcp",
        headers={"Authorization": "Bearer invalid-token"})

    assert response.status_code == 401


def test_signup_rejects_missing_fields():
    from fastapi.testclient import TestClient
    c = TestClient(a.app)

    response = c.post("/api/signup", json={})
    assert response.status_code in (400, 422)


def test_login_rejects_invalid_credentials():
    from fastapi.testclient import TestClient
    c = TestClient(a.app)

    response = c.post("/api/login", json={
        "email": "unknown@example.com",
        "password": "wrong-password"
    })

    assert response.status_code in (400, 401, 404)


def test_eval_token_rejects_invalid_data():
    from fastapi.testclient import TestClient
    c = TestClient(a.app)

    response = c.post("/api/eval/token", json={})
    assert response.status_code in (400, 422)

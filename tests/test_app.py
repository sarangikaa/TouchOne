import json
import pytest

from app import create_app
from config import Config


@pytest.fixture
def client(tmp_path):
    class TestConfig(Config):
        TESTING = True
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path}/test.db"

    app = create_app(TestConfig)
    with app.test_client() as client:
        yield client


def login(client, role, username, password):
    return client.post("/login", data={"role": role, "username": username, "password": password}, follow_redirects=True)


def test_manager_login_success(client):
    r = login(client, "manager", "Manager#1", "password123")
    assert r.status_code == 200
    assert b"Sales Dashboard" in r.data or b"Today" in r.data


def test_manager_login_wrong_password(client):
    r = login(client, "manager", "Manager#1", "wrong")
    assert b"Invalid username or password" in r.data


def test_staff_login_success(client):
    r = login(client, "staff", "staff1", "staffpass123")
    assert r.status_code == 200


def test_staff_cannot_access_manager_pages(client):
    login(client, "staff", "staff1", "staffpass123")
    r = client.get("/manager/dashboard")
    assert r.status_code == 403


def test_menu_api_returns_categories(client):
    login(client, "staff", "staff1", "staffpass123")
    r = client.get("/staff/api/menu")
    data = r.get_json()
    assert "locations" in data
    assert len(data["hot_drinks"]) > 0
    assert len(data["fillings"]) > 0


def test_create_drink_order_with_options(client):
    login(client, "staff", "staff1", "staffpass123")
    menu = client.get("/staff/api/menu").get_json()
    americano = next(d for d in menu["hot_drinks"] if d["name"] == "Americano")
    oat_milk = next(o for o in menu["drink_options"] if o["name"] == "Oat Milk")

    payload = {
        "location_id": menu["locations"][0]["id"],
        "table_number": 1,
        "allergy_status": False,
        "allergens": [],
        "payment_method": "Card",
        "payment_confirmed": True,
        "items": [{"type": "drink", "menu_item_id": americano["id"], "option_ids": [oat_milk["id"]], "quantity": 1}],
    }
    r = client.post("/staff/api/orders", data=json.dumps(payload), content_type="application/json")
    data = r.get_json()
    assert r.status_code == 200
    assert data["total"] == americano["price"] + oat_milk["price"]


def test_table_number_validation(client):
    login(client, "staff", "staff1", "staffpass123")
    menu = client.get("/staff/api/menu").get_json()
    payload = {
        "location_id": menu["locations"][0]["id"],
        "table_number": 99,
        "payment_method": "Card",
        "payment_confirmed": True,
        "items": [{"type": "drink", "menu_item_id": menu["hot_drinks"][0]["id"], "option_ids": [], "quantity": 1}],
    }
    r = client.post("/staff/api/orders", data=json.dumps(payload), content_type="application/json")
    assert r.status_code == 400


def test_cash_payment_change_calculation(client):
    login(client, "staff", "staff1", "staffpass123")
    menu = client.get("/staff/api/menu").get_json()
    americano = next(d for d in menu["hot_drinks"] if d["name"] == "Americano")
    payload = {
        "location_id": menu["locations"][0]["id"],
        "table_number": 2,
        "payment_method": "Cash",
        "amount_received": 5.00,
        "items": [{"type": "drink", "menu_item_id": americano["id"], "option_ids": [], "quantity": 1}],
    }
    r = client.post("/staff/api/orders", data=json.dumps(payload), content_type="application/json")
    assert r.status_code == 200


def test_cash_insufficient_amount_rejected(client):
    login(client, "staff", "staff1", "staffpass123")
    menu = client.get("/staff/api/menu").get_json()
    americano = next(d for d in menu["hot_drinks"] if d["name"] == "Americano")
    payload = {
        "location_id": menu["locations"][0]["id"],
        "table_number": 3,
        "payment_method": "Cash",
        "amount_received": 0.50,
        "items": [{"type": "drink", "menu_item_id": americano["id"], "option_ids": [], "quantity": 1}],
    }
    r = client.post("/staff/api/orders", data=json.dumps(payload), content_type="application/json")
    assert r.status_code == 400


def test_sandwich_price_calculation(client):
    login(client, "staff", "staff1", "staffpass123")
    menu = client.get("/staff/api/menu").get_json()
    filling = next(f for f in menu["fillings"] if f["name"] == "Tuna Mayonnaise and Cucumber")
    bread = next(b for b in menu["bread"] if b["name"] == "White Baguette")
    extra = next(e for e in menu["extras"] if e["name"] == "Cheese")
    payload = {
        "location_id": menu["locations"][0]["id"],
        "table_number": 4,
        "payment_method": "Card",
        "payment_confirmed": True,
        "items": [{"type": "sandwich", "filling_id": filling["id"], "bread_id": bread["id"], "extra_ids": [extra["id"]], "quantity": 1}],
    }
    r = client.post("/staff/api/orders", data=json.dumps(payload), content_type="application/json")
    data = r.get_json()
    assert round(data["total"], 2) == round(filling["price"] + bread["price"] + extra["price"], 2)


def test_order_status_update(client):
    login(client, "staff", "staff1", "staffpass123")
    menu = client.get("/staff/api/menu").get_json()
    payload = {
        "location_id": menu["locations"][0]["id"],
        "table_number": 6,
        "payment_method": "Card",
        "payment_confirmed": True,
        "items": [{"type": "drink", "menu_item_id": menu["hot_drinks"][0]["id"], "option_ids": [], "quantity": 1}],
    }
    r = client.post("/staff/api/orders", data=json.dumps(payload), content_type="application/json")
    order_id = r.get_json()["order_id"]
    r2 = client.post(f"/staff/orders/{order_id}/status", data={"status": "Delivered"})
    assert r2.get_json()["status"] == "Delivered"


def test_manager_can_search_members(client):
    login(client, "manager", "Manager#1", "password123")
    r = client.get("/manager/members?q=1001")
    assert r.status_code == 200
    assert b"1001" in r.data


def test_manager_menu_management(client):
    login(client, "manager", "Manager#1", "password123")
    r = client.get("/manager/menu")
    assert r.status_code == 200


def test_manager_location_management(client):
    login(client, "manager", "Manager#1", "password123")
    r = client.post("/manager/locations/add", data={"name": "Rooftop"}, follow_redirects=True)
    assert r.status_code == 200
    assert b"Rooftop" in r.data


import math


def _create_member(client, first="Ana", surname="Petrosyan", phone="+374 91 123456"):
    return client.post(
        "/staff/api/members",
        data=json.dumps({"first_name": first, "surname": surname, "phone": phone}),
        content_type="application/json",
    )


def _drink_order(client, menu, member_id=None, payment_method="Card", **extra):
    americano = next(d for d in menu["hot_drinks"] if d["name"] == "Americano")
    payload = {
        "location_id": menu["locations"][0]["id"],
        "table_number": 9,
        "member_id": member_id,
        "payment_method": payment_method,
        "payment_confirmed": True,
        "items": [{"type": "drink", "menu_item_id": americano["id"], "option_ids": [], "quantity": 3}],
    }
    payload.update(extra)
    return client.post("/staff/api/orders", data=json.dumps(payload), content_type="application/json")


def test_staff_can_create_member_with_auto_number(client):
    login(client, "staff", "staff1", "staffpass123")
    r = _create_member(client)
    assert r.status_code == 201
    member = r.get_json()["member"]
    assert member["member_number"] == "#1002"
    assert member["name"] == "Ana Petrosyan"
    assert member["phone"] == "+37491123456"
    assert member["points"] == 0

    results = client.get("/staff/api/members/search?q=91123456").get_json()["results"]
    assert any(m["id"] == member["id"] for m in results)


def test_create_member_validation(client):
    login(client, "staff", "staff1", "staffpass123")
    assert _create_member(client, first="").status_code == 400
    assert _create_member(client, phone="12").status_code == 400
    assert _create_member(client).status_code == 201
    dup = _create_member(client, first="Other", phone="+37491123456")
    assert dup.status_code == 409
    assert dup.get_json()["existing"]["member_number"] == "#1002"


def test_member_earns_points_on_card_order(client):
    login(client, "staff", "staff1", "staffpass123")
    menu = client.get("/staff/api/menu").get_json()
    member = _create_member(client).get_json()["member"]
    data = _drink_order(client, menu, member_id=member["id"]).get_json()
    assert data["points_earned"] == math.floor(data["total"])
    assert data["member_points"] == data["points_earned"]


def test_pay_with_member_points(client):
    login(client, "staff", "staff1", "staffpass123")
    menu = client.get("/staff/api/menu").get_json()
    member = client.get("/staff/api/members/search?q=1001").get_json()["results"][0]
    member_id, before = member["id"], member["points"]
    americano = next(d for d in menu["hot_drinks"] if d["name"] == "Americano")
    needed = math.ceil(round(americano["price"] * 100) / 10)

    payload = {
        "location_id": menu["locations"][0]["id"],
        "table_number": 10,
        "member_id": member_id,
        "payment_method": "Member Points",
        "items": [{"type": "drink", "menu_item_id": americano["id"], "option_ids": [], "quantity": 1}],
    }
    r = client.post("/staff/api/orders", data=json.dumps(payload), content_type="application/json")
    assert r.status_code == 200, r.get_json()
    data = r.get_json()
    assert data["points_redeemed"] == needed
    assert data["points_earned"] == 0
    assert data["member_points"] == before - needed


def test_member_points_rejected_when_balance_too_low(client):
    login(client, "staff", "staff1", "staffpass123")
    menu = client.get("/staff/api/menu").get_json()
    member = _create_member(client).get_json()["member"]
    r = _drink_order(client, menu, member_id=member["id"], payment_method="Member Points")
    assert r.status_code == 400
    assert "Not enough points" in r.get_json()["error"]


def test_member_points_requires_member(client):
    login(client, "staff", "staff1", "staffpass123")
    menu = client.get("/staff/api/menu").get_json()
    r = _drink_order(client, menu, payment_method="Member Points")
    assert r.status_code == 400


def test_cancelling_order_reverses_points(client):
    login(client, "staff", "staff1", "staffpass123")
    menu = client.get("/staff/api/menu").get_json()
    member = _create_member(client).get_json()["member"]
    data = _drink_order(client, menu, member_id=member["id"]).get_json()
    assert data["member_points"] > 0

    client.post(f"/staff/orders/{data['order_id']}/status", data={"status": "Cancelled"})
    after = client.get("/staff/api/members/search?q=" + member["member_number"].lstrip("#")).get_json()["results"][0]
    assert after["points"] == 0


def test_manager_sees_orders_taken_by_staff(client):
    login(client, "staff", "staff1", "staffpass123")
    menu = client.get("/staff/api/menu").get_json()
    order = _drink_order(client, menu).get_json()
    client.get("/logout")

    login(client, "manager", "Manager#1", "password123")
    r = client.get("/manager/orders")
    assert order["order_number"].encode() in r.data
    assert b"Alex Staff" in r.data

    dash = client.get("/manager/dashboard")
    assert order["order_number"].encode() in dash.data


def test_manager_can_create_staff_who_can_then_log_in(client):
    login(client, "manager", "Manager#1", "password123")
    r = client.post("/manager/staff/create", data={
        "name": "Mariam Staff", "username": "mariam", "password": "secret123",
        "confirm_password": "secret123", "role": "staff",
    }, follow_redirects=True)
    assert b"Mariam Staff" in r.data
    client.get("/logout")

    r = login(client, "staff", "mariam", "secret123")
    assert b"My Orders" in r.data


def test_manager_creates_member_without_login(client):
    login(client, "manager", "Manager#1", "password123")
    r = client.post("/manager/members/create", data={
        "first_name": "Aram", "surname": "Sargsyan", "phone": "+374 99 000111",
    }, follow_redirects=True)
    assert b"Aram Sargsyan" in r.data
    assert b"#1002" in r.data


def _item(menu, category, name):
    cat = next(c for c in menu["categories"] if c["name"] == category)
    return next(i for i in cat["items"] if i["name"] == name)


def _order(client, menu, items, **extra):
    payload = {"location_id": menu["locations"][0]["id"], "table_number": 5,
               "payment_method": "Card", "payment_confirmed": True, "items": items}
    payload.update(extra)
    return client.post("/staff/api/orders", json=payload)


def _breakfast(client, menu, name, **selections):
    item = _item(menu, "New Breakfast", name)
    return _order(client, menu, [{"type": "item", "menu_item_id": item["id"], "selections": selections}])


def test_till_buttons_and_separate_breakfasts(client):
    login(client, "staff", "staff1", "staffpass123")
    menu = client.get("/staff/api/menu").get_json()
    assert [c["name"] for c in menu["categories"]] == [
        "Hot Drinks", "Cold Drinks", "Pastries", "Old Breakfast", "New Breakfast", "Dessert", "Café Mains", "Grills",
        "Pre-Event Food", "Kids Food", "Salads", "Other", "Grab & Go", "Deli", "Pizza", "Fruit", "Extras"]
    items = {c["name"]: c["items"] for c in menu["categories"]}
    assert len(items["New Breakfast"]) == 18
    assert items["Old Breakfast"] == []
    assert len(items["Hot Drinks"]) == 20 and len(items["Cold Drinks"]) == 23 and len(items["Deli"]) == 16


def test_allergen_list_is_complete(client):
    login(client, "staff", "staff1", "staffpass123")
    allergens = client.get("/staff/api/menu").get_json()["allergens"]
    assert set(allergens) >= {"Molluscs", "Eggs", "Lupin", "Soya", "Peanuts", "Gluten", "Mustard", "Nuts", "Fish",
                              "Milk", "Crustaceans", "Sesame", "Sulphites", "Celery", "Shellfish", "Wheat"}


def test_egg_style_is_required_and_saved(client):
    login(client, "staff", "staff1", "staffpass123")
    menu = client.get("/staff/api/menu").get_json()
    assert _breakfast(client, menu, "Full Club Breakfast").status_code == 400
    assert _breakfast(client, menu, "Full Club Breakfast", eggs=["Boiled"]).status_code == 400
    r = _breakfast(client, menu, "Full Club Breakfast", eggs=["Scrambled"])
    assert r.get_json()["total"] == 10.95
    assert b"Eggs: Scrambled" in client.get(f"/staff/orders/{r.get_json()['order_id']}/receipt").data
    assert _breakfast(client, menu, "Toasted Sourdough", eggs=["Fried"], topping=["Shaved ham"]).status_code == 400


def test_create_your_own_and_paid_extras(client):
    login(client, "manager", "Manager#1", "password123")
    menu = client.get("/staff/api/menu").get_json()
    name = "Create Your Own Breakfast"
    assert _breakfast(client, menu, name, items=["Bacon", "Sausage"]).status_code == 400
    assert _breakfast(client, menu, name, items=["Bacon", "Sausage", "Eggs"]).status_code == 400
    assert _breakfast(client, menu, name, items=["Bacon", "Sausage", "Eggs"], eggs=["Fried"]).get_json()["total"] == 5.0
    four = ["Bacon", "Sausage", "Mushrooms", "Hash brown"]
    assert _breakfast(client, menu, name, items=four).get_json()["total"] == 6.0
    item = _item(menu, "New Breakfast", name)
    client.post(f"/manager/menu/{item['id']}/details", data={"extra_price": "1.25", "description": "x"})
    assert _breakfast(client, menu, name, items=four).get_json()["total"] == 6.25


def test_omelette_price_can_be_changed_by_manager(client):
    login(client, "manager", "Manager#1", "password123")
    menu = client.get("/staff/api/menu").get_json()
    name = "Three-Egg Free-Range Omelette"
    assert _breakfast(client, menu, name).get_json()["total"] == 8.9
    client.post(f"/manager/menu/{_item(menu, 'New Breakfast', name)['id']}/update", data={"name": name, "price": "7.50"})
    with client.application.app_context():
        from app.food_extras import add_food_extras
        add_food_extras()
    menu = client.get("/staff/api/menu").get_json()
    assert _breakfast(client, menu, name, fillings=["Onion"]).get_json()["total"] == 7.5
    assert len(next(c for c in menu["categories"] if c["name"] == "Extras")["items"]) == 33


def test_food_extras_and_leave_outs(client):
    login(client, "staff", "staff1", "staffpass123")
    menu = client.get("/staff/api/menu").get_json()
    tuna, white = next(f for f in menu["fillings"] if f["name"] == "Tuna Mayonnaise and Cucumber"), next(b for b in menu["bread"] if b["name"] == "White")
    mods = [_item(menu, "Extras", n)["id"] for n in ("Extra pickles", "No tomato")]
    line = {"type": "sandwich", "filling_id": tuna["id"], "bread_id": white["id"], "mod_ids": mods, "quantity": 2}
    r = _order(client, menu, [line]).get_json()
    assert r["total"] == 11.4
    page = client.get("/staff/dashboard").data
    assert b"Extra pickles, No tomato" in page
    assert _order(client, menu, [{**line, "mod_ids": [tuna["id"]]}]).status_code == 400


def test_discounts(client):
    login(client, "staff", "staff1", "staffpass123")
    menu = client.get("/staff/api/menu").get_json()
    line = [{"type": "item", "menu_item_id": _item(menu, "New Breakfast", "Full Vegan Breakfast")["id"]}]

    def total(kind, value):
        r = _order(client, menu, line, discount={"type": kind, "value": value})
        return r.get_json().get("total"), r.status_code

    assert total("percent", 15) == (8.5, 200)
    assert total("amount", "2.50") == (7.5, 200)
    assert total("amount", "99") == (0.0, 200)
    assert total("percent", 101)[1] == 400
    assert total("amount", "-5")[1] == 400
    r = _order(client, menu, line, discount={"type": "percent", "value": 10}).get_json()
    assert b"Discount 10%" in client.get(f"/staff/orders/{r['order_id']}/receipt").data


def test_changed_price_stops_the_sale(client):
    login(client, "staff", "staff1", "staffpass123")
    menu = client.get("/staff/api/menu").get_json()
    drink = menu["hot_drinks"][0]
    r = _order(client, menu, [{"type": "drink", "menu_item_id": drink["id"]}], expected_total="0.01")
    assert r.status_code == 409


def test_credit_account(client):
    login(client, "staff", "staff1", "staffpass123")
    menu = client.get("/staff/api/menu").get_json()
    member = client.get("/staff/api/members/search?q=1001").get_json()["results"][0]["id"]
    line = [{"type": "item", "menu_item_id": _item(menu, "New Breakfast", "Croissant")["id"], "quantity": 5}]

    def buy():
        return _order(client, menu, line, payment_method="Credit Account", member_id=member)

    def owed():
        return client.get(f"/staff/api/credit/{member}").get_json()["member"]["credit_balance"]

    assert buy().status_code == 400
    assert client.post(f"/staff/api/credit/{member}/settings", json={"enabled": True, "limit": "20"}).status_code == 403
    client.get("/logout")
    login(client, "manager", "Manager#1", "password123")
    assert client.post(f"/staff/api/credit/{member}/settings", json={"enabled": True, "limit": "20"}).status_code == 200

    assert buy().status_code == 200
    second = buy().get_json()
    assert owed() == 18.0
    assert buy().status_code == 400
    client.post(f"/staff/orders/{second['order_id']}/status", data={"status": "Cancelled"})
    assert owed() == 9.0
    pay = f"/staff/api/credit/{member}/payment"
    assert client.post(pay, json={"amount": "50", "method": "Cash"}).status_code == 400
    assert client.post(pay, json={"amount": "4", "method": "Cash"}).status_code == 200
    assert client.get("/staff/api/credit").get_json()["total_owed"] == 5.0


def test_messages(client):
    login(client, "staff", "staff1", "staffpass123")
    client.post("/staff/api/messages", json={"body": "Out of oat milk"})
    assert client.get("/staff/api/messages/unread").get_json()["unread"] == 0
    client.get("/logout")
    login(client, "manager", "Manager#1", "password123")
    assert client.get("/staff/api/messages/unread").get_json()["unread"] == 1
    assert client.get("/staff/api/messages").get_json()["messages"][0]["body"] == "Out of oat milk"
    assert client.get("/staff/api/messages/unread").get_json()["unread"] == 0


def test_add_a_whole_list_to_old_breakfast(client):
    login(client, "manager", "Manager#1", "password123")
    client.post("/manager/menu/add-many", data={"category": "Old Breakfast", "lines": "Test item A 4.50\nTest item B, £3"})
    menu = client.get("/staff/api/menu").get_json()
    assert _item(menu, "Old Breakfast", "Test item A")["price"] == 4.5
    assert _item(menu, "Old Breakfast", "Test item B")["price"] == 3.0
    client.post("/manager/menu/add-many", data={"category": "Old Breakfast", "lines": "Good 1.00\nNo price here"})
    old = next(c for c in client.get("/staff/api/menu").get_json()["categories"] if c["name"] == "Old Breakfast")
    assert len(old["items"]) == 2


def test_new_menu_items_wait_for_a_price(client):
    login(client, "manager", "Manager#1", "password123")
    menu = client.get("/staff/api/menu").get_json()
    cats = {c["name"]: c["items"] for c in menu["categories"]}
    assert len(cats["Café Mains"]) == 27 and len(cats["Cold Drinks"]) == 23 and len(cats["Hot Drinks"]) == 20
    roast = _item(menu, "Café Mains", "Bar Roast")
    assert roast["price_pending"]
    assert _order(client, menu, [{"type": "item", "menu_item_id": roast["id"]}]).status_code == 400
    client.post(f"/manager/menu/{roast['id']}/update", data={"name": "Bar Roast", "price": "11.50"})
    assert _order(client, menu, [{"type": "item", "menu_item_id": roast["id"]}]).get_json()["total"] == 11.5
    with client.application.app_context():
        from app.menu_additions import add_menu_additions
        add_menu_additions()
    cats = {c["name"]: c["items"] for c in client.get("/staff/api/menu").get_json()["categories"]}
    assert len(cats["Café Mains"]) == 27
    assert any(o["name"] == "Own Cup" for o in client.get("/staff/api/menu").get_json()["drink_options"])


def test_full_menu_prices_options_and_allergens(client):
    login(client, "staff", "staff1", "staffpass123")
    menu = client.get("/staff/api/menu").get_json()

    def total(cat, name, **sel):
        line = {"type": "item", "menu_item_id": _item(menu, cat, name)["id"], "selections": sel}
        r = _order(client, menu, [line])
        return r.get_json().get("total") if r.status_code == 200 else r.status_code

    assert total("Pizza", "Margherita") == 400
    assert total("Pizza", "Margherita", size=["8 inch"]) == 6.95
    assert total("Pizza", "Margherita", size=["12 inch"]) == 8.25
    assert total("Pizza", "Simply Salami", size=["12 inch"], base=["Gluten-free base"]) == 9.75
    assert total("Café Mains", "Korean Rice") == 10.25
    assert total("Café Mains", "Korean Rice", topping=["Chicken"]) == 13.5
    assert total("Café Mains", "Korean Rice", topping=["Smoked almond tofu"]) == 10.75
    assert total("Café Mains", "Pad Thai") == 400
    assert total("Café Mains", "Pad Thai", topping=["Prawns"]) == 13.5
    assert total("Salads", "Caesar Salad Small", add=["Chicken"]) == 10.75
    assert total("Salads", "Caesar Salad Large", add=["Hot smoked salmon"]) == 13.5
    assert total("Salads", "Recovery Bowl Large", add=["Chicken"]) == 12.95
    assert total("Kids Food", "Kids Fusilli", sauce=["Bolognese"]) == 7.95
    assert total("Café Mains", "Market Fish") == 400

    pad_thai = _item(menu, "Café Mains", "Pad Thai")
    assert pad_thai["allergens"] == ["Soya", "Sesame", "Gluten"]
    assert pad_thai["modifiers"][0]["allergens"]["Prawns"] == ["Crustaceans"]
    assert _item(menu, "Kids Food", "Kids Fish Goujons")["allergens"] == ["Fish", "Eggs", "Milk", "Gluten"]
    assert _item(menu, "Café Mains", "Club Curry")["allergens"] is None
    assert _item(menu, "Dessert", "French Vanilla Ice Cream")["allergens"] == ["Lupin", "Milk"]
    omelette = _item(menu, "New Breakfast", "Three-Egg Free-Range Omelette")
    assert omelette["allergens"] == ["Eggs"] and omelette["modifiers"][0]["allergens"]["Smoked salmon"] == ["Fish"]
    prawn = next(f for f in menu["fillings"] if f["name"] == "Marie Rose Prawn and Lettuce")
    assert prawn["price"] == 5.95 and "Crustaceans" in prawn["allergens"]

    with client.application.app_context():
        from app.full_menu import add_full_menu, MARKER
        from app.models import MenuItem
        from app import db
        add_full_menu()
        db.session.delete(MenuItem.query.filter_by(category=MARKER[0], name=MARKER[1]).first())
        db.session.commit()
        add_full_menu()
        names = [(i.category, i.name.lower()) for i in MenuItem.query.all()]
        assert len(names) == len(set(names))
    sections = [i["section"] for i in next(c for c in client.get("/staff/api/menu").get_json()["categories"]
                                         if c["name"] == "Café Mains")["items"]]
    order = [s for n, s in enumerate(sections) if n == 0 or sections[n - 1] != s]
    assert order == ["Small Plates", "Club Classics", "Mains", "Burgers and Sandwiches", "Sides", "Other Café Items"]


def test_return_items_after_payment(client):
    login(client, "staff", "staff1", "staffpass123")
    menu = client.get("/staff/api/menu").get_json()
    croissant = _item(menu, "New Breakfast", "Croissant")
    vegan = _item(menu, "New Breakfast", "Full Vegan Breakfast")
    r = _order(client, menu, [{"type": "item", "menu_item_id": croissant["id"], "quantity": 2},
                              {"type": "item", "menu_item_id": vegan["id"]}],
               discount={"type": "percent", "value": 10}).get_json()
    assert r["total"] == 12.24
    with client.application.app_context():
        from app.models import Order
        order = Order.query.get(r["order_id"])
        croissant_line = next(i.id for i in order.items if i.item_name == "Croissant")
    url = f"/staff/orders/{r['order_id']}/return"
    assert client.post(url, json={"item_id": croissant_line, "quantity": 3}).status_code == 400
    done = client.post(url, json={"item_id": croissant_line, "quantity": 1}).get_json()
    assert done["amount"] == 1.62 and "card machine" in done["message"]
    status = client.post(f"/staff/orders/{r['order_id']}/status", data={"status": "Cancelled"})
    assert status.status_code == 400
    page = client.get("/staff/dashboard").data
    assert b"1 returned" in page and b"\xc2\xa310.62" in page
    receipt = client.get(f"/staff/orders/{r['order_id']}/receipt").data
    assert b"Returned 1 x Croissant" in receipt and b"Total after returns" in receipt
    client.get("/logout")
    login(client, "manager", "Manager#1", "password123")
    report = client.get("/manager/reports/export.csv?start=2000-01-01&end=2100-01-01").data
    assert b"Returns,1.62" in report


def test_return_on_credit_account_and_points(client):
    login(client, "manager", "Manager#1", "password123")
    menu = client.get("/staff/api/menu").get_json()
    member = client.get("/staff/api/members/search?q=1001").get_json()["results"][0]["id"]
    client.post(f"/staff/api/credit/{member}/settings", json={"enabled": True, "limit": "50"})
    line = [{"type": "item", "menu_item_id": _item(menu, "New Breakfast", "Croissant")["id"], "quantity": 2}]
    r = _order(client, menu, line, payment_method="Credit Account", member_id=member).get_json()
    with client.application.app_context():
        from app.models import Order
        item_id = Order.query.get(r["order_id"]).items[0].id
    done = client.post(f"/staff/orders/{r['order_id']}/return", json={"item_id": item_id, "quantity": 2}).get_json()
    assert "credit account" in done["message"]
    assert client.get(f"/staff/api/credit/{member}").get_json()["member"]["credit_balance"] == 0.0
    assert client.post(f"/staff/orders/{r['order_id']}/return", json={"item_id": item_id}).status_code == 400

    before = client.get(f"/staff/api/members/{member}").get_json()["member"]["points"]
    r = _order(client, menu, [line[0] | {"quantity": 1}], payment_method="Member Points", member_id=member).get_json()
    with client.application.app_context():
        from app.models import Order
        item_id = Order.query.get(r["order_id"]).items[0].id
    client.post(f"/staff/orders/{r['order_id']}/return", json={"item_id": item_id})
    assert client.get(f"/staff/api/members/{member}").get_json()["member"]["points"] == before

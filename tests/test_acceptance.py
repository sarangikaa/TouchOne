import threading
import pytest
from app import create_app, db
from config import Config
from app.models import Order, User


@pytest.fixture
def app(tmp_path):
    class C(Config):
        TESTING = True
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path}/t.db"
    return create_app(C)


def login(app, role="staff", user="staff1", pw="staffpass123"):
    c = app.test_client()
    c.post("/login", data={"role": role, "username": user, "password": pw})
    return c


def basket(menu, **over):
    drink = next(d for d in menu["hot_drinks"] if d["name"] == "Latte")
    milk = {o["name"]: o["id"] for o in menu["drink_options"]}
    terrace = next(l for l in menu["locations"] if l["name"] == "Terrace Main")
    names = [n for n in milk if "Milk" in n][:2]
    p = {"location_id": terrace["id"], "table_number": 7, "payment_method": "Card", "payment_confirmed": True,
         "items": [{"type": "drink", "menu_item_id": drink["id"], "option_ids": [milk[n]], "quantity": 1} for n in names]}
    p.update(over)
    return p, names


def orders(app):
    with app.app_context():
        return Order.query.count()


def test_AT01_two_coffees_two_milks_reach_dashboard(app):
    c = login(app); m = c.get("/staff/api/menu").get_json()
    p, names = basket(m)
    r = c.post("/staff/api/orders", json=p).get_json()
    page = c.get("/staff/dashboard").data.decode()
    assert "Terrace Main, table 7" in page and r["order_number"] in page
    assert all(n in page for n in names) and page.count("Latte</") + page.count("Latte<small") >= 2


def test_AT02_missing_location_creates_no_order(app):
    c = login(app); m = c.get("/staff/api/menu").get_json(); n = orders(app)
    r = c.post("/staff/api/orders", json=basket(m, location_id=None)[0])
    assert r.status_code == 400 and orders(app) == n


def test_AT03_empty_basket_creates_no_order(app):
    c = login(app); m = c.get("/staff/api/menu").get_json(); n = orders(app)
    r = c.post("/staff/api/orders", json=basket(m, items=[])[0])
    assert r.status_code == 400 and orders(app) == n


def test_AT04_status_change_shown_in_words(app):
    c = login(app); m = c.get("/staff/api/menu").get_json()
    i = c.post("/staff/api/orders", json=basket(m)[0]).get_json()["order_id"]
    c.post(f"/staff/orders/{i}/status", data={"status": "Preparing"})
    assert '<span class="status preparing">Preparing</span>' in c.get("/staff/dashboard").data.decode()


def test_AT05_order_unchanged_after_reload(app):
    c = login(app); m = c.get("/staff/api/menu").get_json()
    i = c.post("/staff/api/orders", json=basket(m)[0]).get_json()["order_id"]
    c.get("/staff/orders/" + str(i))
    a, b = c.get(f"/staff/orders/{i}").data, c.get(f"/staff/orders/{i}").data
    assert a == b and b"Terrace Main" in a


def test_AT06_signed_out_user_blocked(app):
    c = app.test_client()
    assert c.get("/staff/dashboard").status_code == 302 and "/login" in c.get("/staff/dashboard").location
    assert c.post("/staff/orders/1/status", data={"status": "Delivered"}).status_code == 302


def test_AT07_manager_adds_bridge_room(app):
    c = login(app, "manager", "Manager#1", "password123")
    c.post("/manager/locations/add", data={"name": "Bridge Room"})
    assert "Bridge Room" in [l["name"] for l in login(app).get("/staff/api/menu").get_json()["locations"]]


def test_AT08_passwords_hashed(app):
    with app.app_context():
        h = User.query.first().password_hash
        print("HASH", h[:20]); assert "password123" not in h and h.startswith("scrypt:")


def test_AT09_script_in_member_name_escaped(app):
    c = login(app)
    mid = c.post("/staff/api/members", json={"first_name": "<script>x</script>", "surname": "T", "phone": "07700900123"}).get_json()["member"]["id"]
    g = login(app, "manager", "Manager#1", "password123")
    assert b"<script>x</script>" not in g.get("/manager/members").data


def test_AT10_other_staff_see_order_on_dashboard(app):
    g = login(app, "manager", "Manager#1", "password123")
    g.post("/manager/staff/create", data={"name": "Second", "username": "second", "password": "secret123", "confirm_password": "secret123", "role": "staff"})
    c = login(app); m = c.get("/staff/api/menu").get_json()
    no = c.post("/staff/api/orders", json=basket(m)[0]).get_json()["order_number"]
    s = login(app, "staff", "second", "secret123")
    assert no.encode() in s.get("/staff/dashboard").data


def test_AT11_member_can_sign_in_or_register(app):
    rules = [r.rule for r in app.url_map.iter_rules()]
    assert any("register" in r or "member/login" in r for r in rules)


def test_AT12_repeated_wrong_passwords_are_limited(app):
    c = app.test_client()
    for _ in range(20):
        c.post("/login", data={"role": "staff", "username": "staff1", "password": "bad"})
    r = c.post("/login", data={"role": "staff", "username": "staff1", "password": "staffpass123"})
    assert r.status_code == 429 or b"Invalid" in r.data


def test_AT13_simultaneous_orders_all_saved(app):
    app.config["PROPAGATE_EXCEPTIONS"] = False; app.testing = False
    cs = [login(app) for _ in range(10)]
    p = basket(cs[0].get("/staff/api/menu").get_json())[0]; out = []; g = threading.Barrier(10)
    def go(c):
        g.wait(); out.append(c.post("/staff/api/orders", json=p).status_code)
    ts = [threading.Thread(target=go, args=(c,)) for c in cs]
    [t.start() for t in ts]; [t.join() for t in ts]
    print("CODES", sorted(out)); assert out.count(200) == 10


def test_AT14_state_change_without_csrf_token_rejected(app):
    c = login(app); m = c.get("/staff/api/menu").get_json()
    i = c.post("/staff/api/orders", json=basket(m)[0]).get_json()["order_id"]
    assert c.post(f"/staff/orders/{i}/status", data={"status": "Delivered"}).status_code in (400, 403)

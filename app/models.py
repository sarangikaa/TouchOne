import json
from datetime import datetime
from decimal import Decimal

from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

from app import db

# The 14 allergens from the till, plus "Shellfish" and "Wheat", which TouchOne
# already had and which must not be removed.
ALLERGEN_OPTIONS = [
    "Molluscs", "Eggs", "Lupin", "Soya", "Peanuts", "Gluten", "Mustard",
    "Nuts", "Fish", "Milk", "Crustaceans", "Sesame", "Sulphites", "Celery",
    "Shellfish", "Wheat",
]
# Older orders (and older clients) say "Dairy/Milk" for Milk.
ALLERGEN_ALIASES = {"Dairy/Milk": "Milk"}

# Category buttons on the till, in order, and the menu categories behind each.
# "Drinks", "Sandwiches" and "Fillings" are the original category names and are
# left as they were; only the button label differs.
TILL_CATEGORIES = [
    ("Hot Drinks", ["Hot Drinks"]),
    ("Cold Drinks", ["Drinks"]),
    ("Pastries", ["Pastries"]),
    ("Old Breakfast", ["Old Breakfast"]),
    ("New Breakfast", ["New Breakfast"]),
    ("Dessert", ["Dessert"]),
    ("Café Mains", ["Café Mains"]),
    ("Grills", ["Grills"]),
    ("Pre-Event Food", ["Pre-Event Food"]),
    ("Kids Food", ["Kids Food"]),
    ("Salads", ["Salads"]),
    ("Other", ["Other"]),
    ("Grab & Go", ["Grab & Go"]),
    ("Deli", ["Deli", "Sandwiches", "Fillings"]),
    ("Pizza", ["Pizza"]),
    ("Fruit", ["Fruit"]),
    ("Extras", ["Extras"]),
]
DRINK_CATEGORIES = ("Hot Drinks", "Drinks")
# Parts of a built sandwich, never sold on their own
SANDWICH_PART_CATEGORIES = ("Fillings", "Sandwich Extras", "Bread")

MENU_CATEGORIES = [c for _, sources in TILL_CATEGORIES for c in sources] + ["Sandwich Extras", "Bread"]

ORDER_STATUSES = ["Pending", "Preparing", "Confirmed", "Delivered", "Cancelled"]
PAYMENT_METHODS = ["Card", "Cash", "Member Points", "Credit Account"]

# Loyalty points rules — change these to tune the scheme.
# Members earn POINTS_PER_POUND points for every whole £1 spent by card or cash,
# and each point is worth POINT_VALUE when paying with points.
POINTS_PER_POUND = 1
POINT_VALUE = Decimal("0.10")


class User(db.Model, UserMixin):
    """Staff and manager login accounts."""
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False)  # 'manager' or 'staff'
    name = db.Column(db.String(120), nullable=False)
    active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    last_read_message_id = db.Column(db.Integer, nullable=False, default=0, server_default="0")

    orders = db.relationship("Order", backref="staff", lazy=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def get_id(self):
        return f"user:{self.id}"

    @property
    def is_manager(self):
        return self.role == "manager"


class Member(db.Model):
    """Loyalty customers. They don't log in — staff attach them to orders by
    member number, name or phone, and they collect / spend points."""
    __tablename__ = "members"

    id = db.Column(db.Integer, primary_key=True)
    member_number = db.Column(db.String(20), unique=True, nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False)
    phone = db.Column(db.String(30), nullable=True, index=True)
    points = db.Column(db.Integer, nullable=False, default=0, server_default="0")
    # Old login columns — no longer used, kept so existing databases still load
    username = db.Column(db.String(64), unique=True, nullable=True)
    password_hash = db.Column(db.String(255), nullable=True)
    active = db.Column(db.Boolean, default=True, nullable=False)
    joined_at = db.Column(db.DateTime, default=datetime.utcnow)
    # Credit account: the customer orders now and pays later, up to the limit
    credit_enabled = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    credit_limit = db.Column(db.Numeric(8, 2), nullable=False, default=0, server_default="0")

    orders = db.relationship("Order", backref="member", lazy=True)
    credit_transactions = db.relationship("CreditTransaction", backref="member", lazy=True)

    @property
    def credit_balance(self):
        """What the customer owes right now."""
        total = db.session.query(db.func.sum(CreditTransaction.amount)).filter_by(member_id=self.id).scalar()
        return Decimal(str(total or 0)).quantize(Decimal("0.01"))

    @property
    def credit_available(self):
        return Decimal(self.credit_limit or 0) - self.credit_balance


class CreditTransaction(db.Model):
    """One line on a customer's credit account. Positive = owes more, negative = paid off."""
    __tablename__ = "credit_transactions"

    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(db.Integer, db.ForeignKey("members.id"), nullable=False, index=True)
    order_id = db.Column(db.Integer, db.ForeignKey("orders.id"), nullable=True)
    staff_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    amount = db.Column(db.Numeric(8, 2), nullable=False)
    note = db.Column(db.String(120), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    staff = db.relationship("User")


class Message(db.Model):
    """Team message board, shared by everyone who can log in."""
    __tablename__ = "messages"

    id = db.Column(db.Integer, primary_key=True)
    sender_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    body = db.Column(db.String(500), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    sender = db.relationship("User")


class Location(db.Model):
    __tablename__ = "locations"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), unique=True, nullable=False)
    active = db.Column(db.Boolean, default=True, nullable=False)

    orders = db.relationship("Order", backref="location", lazy=True)


class MenuItem(db.Model):
    __tablename__ = "menu_items"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    category = db.Column(db.String(40), nullable=False)  # one of MENU_CATEGORIES
    price = db.Column(db.Numeric(6, 2), nullable=False, default=0)
    active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    description = db.Column(db.Text, nullable=True)
    section = db.Column(db.String(60), nullable=True)  # sub-heading, e.g. "Morning Treats"
    dietary = db.Column(db.String(120), nullable=True)  # e.g. "Gluten-free, Vegan"
    # None = nobody has recorded allergens yet; "" = checked, contains none
    allergens = db.Column(db.String(255), nullable=True)
    modifiers = db.Column(db.Text, nullable=True)  # JSON list of choice groups, see app/new_breakfast.py
    extra_price = db.Column(db.Numeric(6, 2), nullable=True)  # each choice beyond the included number
    price_pending = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())  # can't be sold yet

    def allergen_list(self):
        if self.allergens is None:
            return None
        return [a for a in self.allergens.split(",") if a]

    def modifier_groups(self):
        return json.loads(self.modifiers) if self.modifiers else []


class DrinkOption(db.Model):
    """Milk types, chocolate, extra hot, own cup, etc. Applied to drinks."""
    __tablename__ = "drink_options"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    price_adjustment = db.Column(db.Numeric(6, 2), nullable=False, default=0)
    active = db.Column(db.Boolean, default=True, nullable=False)


class Order(db.Model):
    __tablename__ = "orders"

    id = db.Column(db.Integer, primary_key=True)
    order_number = db.Column(db.String(20), unique=True, nullable=False, index=True)
    staff_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    member_id = db.Column(db.Integer, db.ForeignKey("members.id"), nullable=True)
    location_id = db.Column(db.Integer, db.ForeignKey("locations.id"), nullable=False)
    table_number = db.Column(db.Integer, nullable=False)

    allergy_status = db.Column(db.Boolean, default=False, nullable=False)
    allergens_text = db.Column(db.String(255), default="", nullable=False)

    payment_method = db.Column(db.String(20), nullable=True)
    payment_status = db.Column(db.String(20), default="Pending", nullable=False)
    order_status = db.Column(db.String(20), default="Pending", nullable=False)

    total = db.Column(db.Numeric(8, 2), nullable=False, default=0)  # after any discount
    discount = db.Column(db.Numeric(8, 2), nullable=False, default=0, server_default="0")
    discount_label = db.Column(db.String(30), nullable=True)  # e.g. "Discount 10%"
    amount_received = db.Column(db.Numeric(8, 2), nullable=True)
    change_due = db.Column(db.Numeric(8, 2), nullable=True)

    points_earned = db.Column(db.Integer, nullable=False, default=0, server_default="0")
    points_redeemed = db.Column(db.Integer, nullable=False, default=0, server_default="0")

    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    items = db.relationship("OrderItem", backref="order", lazy=True, cascade="all, delete-orphan")

    def allergen_list(self):
        return [a for a in self.allergens_text.split(",") if a] if self.allergens_text else []

    @property
    def refunded_total(self):
        return sum((r.amount for r in self.refunds), Decimal("0.00"))

    def returned_quantity(self, item):
        return sum(r.quantity for r in self.refunds if r.order_item_id == item.id)


class Refund(db.Model):
    __tablename__ = "refunds"

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("orders.id"), nullable=False, index=True)
    order_item_id = db.Column(db.Integer, db.ForeignKey("order_items.id"), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    amount = db.Column(db.Numeric(8, 2), nullable=False)
    method = db.Column(db.String(30), nullable=False)
    staff_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    order = db.relationship("Order", backref=db.backref("refunds", lazy=True, order_by="Refund.id"))
    item = db.relationship("OrderItem")
    staff = db.relationship("User")


class OrderItem(db.Model):
    __tablename__ = "order_items"

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("orders.id"), nullable=False)
    menu_item_id = db.Column(db.Integer, db.ForeignKey("menu_items.id"), nullable=True)
    item_name = db.Column(db.String(120), nullable=False)
    item_type = db.Column(db.String(20), nullable=False, default="drink")  # drink | sandwich | item
    base_price = db.Column(db.Numeric(6, 2), nullable=False, default=0)
    quantity = db.Column(db.Integer, nullable=False, default=1)
    total_price = db.Column(db.Numeric(8, 2), nullable=False, default=0)
    options = db.Column(db.Text, nullable=True)  # JSON list of {"name": ..., "price": ...}

    def options_list(self):
        if not self.options:
            return []
        try:
            return json.loads(self.options)
        except (ValueError, TypeError):
            return []

from app import db
from app.models import MenuItem

CATEGORY = "Extras"
ADDED_BY = "Food extras"  # marks our items, so deleted ones don't come back

EXTRAS = [
    ("egg", "1.00"), ("sausage", "1.00"), ("hash brown", "1.00"), ("bacon", "1.00"), ("mushroom", "1.00"),
    ("black pudding", "1.00"), ("½ avocado", "1.00"), ("sourdough", "1.00"), ("toast", "1.00"),
    ("spinach", "1.00"), ("baked beans", "1.00"), ("smoked salmon", "1.00"),
    ("tomato", "0.50"), ("pickles", "0.50"),
]
LEAVE_OUT = [
    "tofu", "bacon", "sausage", "mushroom", "black pudding", "tomato", "hash brown", "egg", "baked beans",
    "avocado", "toast", "spinach", "pickles",
]

OMELETTE_PRICE = "8.50"  # estimate, change it under Menu
EXTRA_CHOICE_PRICE = "1.00"  # 4th omelette filling, 4th Create Your Own item, and so on


def add_food_extras():
    if not MenuItem.query.filter_by(category=CATEGORY, section=ADDED_BY).first():
        rows = [(f"Extra {name}", price) for name, price in EXTRAS] + [(f"No {name}", 0) for name in LEAVE_OUT]
        for name, price in rows:
            db.session.add(MenuItem(name=name, category=CATEGORY, price=price, section=ADDED_BY, active=True))

    # Fill in the prices the New Breakfast menu was missing; never overwrite one a manager has set
    for item in MenuItem.query.filter_by(category="New Breakfast").all():
        if item.price_pending and "Omelette" in item.name:
            item.price, item.price_pending = OMELETTE_PRICE, False
        if item.modifiers and "paid_extras" in item.modifiers and item.extra_price is None:
            item.extra_price = EXTRA_CHOICE_PRICE
    db.session.commit()

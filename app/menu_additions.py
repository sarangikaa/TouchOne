from app import db
from app.models import DrinkOption, MenuItem

ADDITIONS = {
    "Café Mains": [
        "Korean Rice", "Pad Thai", "Smash Burger", "Chicken Burger", "Club Sandwich", "Quiche of the Day",
        "Soup of the Day", "Fish & Chips", "Pasta of the Day", "Club Curry", "GF Soup", "Plant Burger",
        "GF Pasta", "Bar Roast", "Quesadillas", "Carvery Sandwich", "Market Fish", "Hummus & Flatbread",
        "Vietnamese Pho", "Camembert", "Spring Roll",
    ],
    "Hot Drinks": ["Festive Hot", "Herbal Tea Pot", "2x Breakfast Tea", "3x Special"],
    "Drinks": [  # the Cold Drinks button
        "Heart Farm", "Dash Water", "Cawston Can", "Orange Juice", "Press Juice", "Firefly", "Camp Cordial",
        "Get More Vits", "Deeply Drink", "Mission Drink", "Jug of Milk", "Bottle of Milk", "Bottle of Sparkling Water",
        "Bottle of Still Water", "Diet Coke", "Coke Can", "Coke Zero", "Glass of Milk", "Pip Organic", "No Caffeine",
    ],
}


def add_menu_additions():
    for category, names in ADDITIONS.items():
        existing = {n.lower() for (n,) in db.session.query(MenuItem.name).filter_by(category=category)}
        if existing & {n.lower() for n in names}:
            continue  # this list was already added
        for name in names:
            db.session.add(MenuItem(name=name, category=category, price=0, price_pending=True, active=True))
            db.session.flush()  # keep the order given
    if not DrinkOption.query.filter(db.func.lower(DrinkOption.name) == "own cup").first():
        db.session.add(DrinkOption(name="Own Cup", price_adjustment=0, active=True))
    db.session.commit()

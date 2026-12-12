import json
from decimal import Decimal

from app import db
from app.models import MenuItem

CODES = {
    "CE": "Celery", "CRU": "Crustaceans", "CR": "Crustaceans", "E": "Eggs", "F": "Fish", "G": "Gluten",
    "L": "Lupin", "M": "Milk", "MU": "Mustard", "MO": "Molluscs", "N": "Nuts", "P": "Peanuts",
    "S": "Soya", "SE": "Sesame", "SUL": "Sulphites",
}

MARKER = ("Dessert", "Sticky Toffee Pudding")


def a(codes):
    if codes is None:
        return None
    names = []
    for code in codes.replace("/", ",").split(","):
        code = code.strip().upper()
        if code and CODES[code] not in names:
            names.append(CODES[code])
    return ",".join(names)


def group(id, name, options, need=1, prices=None, allergens=None, label=None):
    g = {"id": id, "name": name, "min": need, "included": 1, "options": options}
    if label:
        g["label"] = label
    if prices:
        g["prices"] = prices
    if allergens:
        g["allergens"] = {k: a(v).split(",") for k, v in allergens.items()}
    return g


CHICKEN, SALMON, PORK, TOFU = "Mu,Ce", "F", "S", "S,Se,N"


def additions(chicken, salmon):
    return [group("add", "Add", ["Chicken", "Hot smoked salmon"], need=0, label="Add",
                  prices={"Chicken": chicken, "Hot smoked salmon": salmon},
                  allergens={"Chicken": CHICKEN, "Hot smoked salmon": SALMON})]


def pizza(large_extra):
    return [group("size", "Size", ["8 inch", "12 inch"], prices={"12 inch": large_extra}, label="Size"),
            {"id": "base", "name": "Vegan or gluten-free", "min": 0, "included": 2,
             "options": ["Vegan", "Gluten-free base"]}]


FRIES_SWAP = [group("swap", "Instead of fries", ["Steamed basmati rice", "Boiled new potatoes", "Green vegetables"],
                    need=0, label="Instead of fries")]

FRIES_MAYO = "Served with confit garlic mayonnaise."

CAFE_MAINS = [
    ("Soup of the Day", "6.25", "G,M,S,Se", "Small Plates", "Served with two warm rolls and butter.", None),
    ("Hummus & Flatbread", "6.25", "Se,G", "Small Plates",
     "Chickpea beetroot hummus with extra virgin olive oil, crispy corn, sumac, pomegranates and chargrilled "
     "flatbread. Vegan.", None),
    ("Spring Roll", "7.25", "G,E,Sul", "Small Plates", "Pork Shanghai spring rolls with sweet chilli vinaigrette.", None),
    ("Camembert", "12.50", "M,G,N,Mu,Se", "Small Plates",
     "Baked camembert and rosemary honey with toasted pecan nut and six-grain sourdough. To share.", None),
    ("Fish & Chips", "14.95", "M,E,G,F,Sul", "Club Classics",
     "Crispy battered fish, mushy peas, tartar sauce, lemon wedge and chunky chips.", None),
    ("Club Curry", "16.50", None, "Club Classics", "Allergens change. Check with the kitchen.", None),
    ("Pasta of the Day", "11.95", None, "Club Classics", "With garlic bread and mixed leaf salad.", None),
    ("GF Pasta", "11.95", None, "Club Classics", "Gluten-free pasta of the day with garlic bread and mixed leaf salad.",
     None),
    ("Quiche of the Day", "9.50", "M,E,G,Sul", "Club Classics", "With Greek salad.", None),
    ("Market Fish", None, None, "Club Classics", "Market price. Allergens change. Check with the kitchen.", None),
    ("Korean Rice", "10.25", "E,G,Se,S,N,Ce,Sul", "Mains",
     "Korean fried rice with crispy fried egg, kimchi, gochujang, sesame, spring onion, soy sauce and pickled "
     "vegetables.",
     [group("topping", "Topping", ["Smoked almond tofu", "Smoky pulled pork", "Chicken", "Hot smoked salmon"],
            need=0, label="Topping",
            prices={"Smoked almond tofu": "0.50", "Smoky pulled pork": "3.25", "Chicken": "3.25",
                    "Hot smoked salmon": "3.25"},
            allergens={"Smoked almond tofu": TOFU, "Smoky pulled pork": PORK, "Chicken": CHICKEN,
                       "Hot smoked salmon": SALMON})]),
    ("Pad Thai", "13.50", "S,Se,G", "Mains",
     "Rice noodles, tamarind sauce, stir-fried vegetables and crispy shallot topping.",
     [group("topping", "Topping", ["Chicken", "Prawns", "Smoked almond tofu"], label="Topping",
            allergens={"Chicken": CHICKEN, "Prawns": "Cru", "Smoked almond tofu": TOFU})]),
    ("Quesadillas", "12.25", "G,Ce,M,Sul,S,Mu", "Mains",
     "Chipotle quesadillas with fried black beans, charred sweetcorn, smoked cheese, peppadew, sour cream, pickled "
     "green chillies and guacamole.",
     [group("filling", "Filling", ["Chicken", "Pulled pork"], label="Filling")]),
    ("Vietnamese Pho", "13.50", "F", "Mains",
     "Rich beef broth, sliced brisket, rice noodles, red chilli, beansprouts, coriander, basil, spring onion and lime.",
     None),
    ("Smash Burger", "12.75", "M,E,G,Se,Ce,Mu,Sul", "Burgers and Sandwiches",
     "Two 3oz beef patties, American cheese, pickle relish, sesame brioche bun and seasoned fries.", None),
    ("Chicken Burger", "13.95", "M,E,G,Se,Ce,Mu,Sul,S", "Burgers and Sandwiches",
     "Crispy herb-parmesan crusted chicken escalope, pickle relish, lettuce, sesame brioche bun and seasoned fries.",
     None),
    ("Plant Burger", "13.95", "G,S,Mu,Ce", "Burgers and Sandwiches",
     "Beetroot linseed bun, avocado, tomato, lettuce, vegan mayo and seasoned fries. Vegan.", None),
    ("Club Sandwich", "13.95", "M,E,G,Ce,Mu", "Burgers and Sandwiches",
     "Herb-baked chicken, confit garlic mayo, smoked bacon, egg, tomato, lettuce, root vegetable crisps and seasoned "
     "fries.", None),
    ("Koffmann's Seasoned Fries", "4.50", "Mu,Ce,M,E", "Sides", FRIES_MAYO, None),
    ("Koffmann's Seasoned Chips", "4.50", "Mu,Ce,M,E", "Sides", FRIES_MAYO, None),
    ("Koffmann's Sweet Potato Fries", "6.20", "Mu,Ce,M,E", "Sides", FRIES_MAYO, None),
    ("New Potatoes", "4.50", "M", "Sides", "With garlic-herb butter.", None),
    ("Garlic Bread", "4.50", "M,G", "Sides", None, None),
    ("Seasonal Greens", "4.50", None, "Sides", None, None),
]

LEFTOVER_SECTION = "Other Café Items"

NEW_ITEMS = [
    ("Salads", "Caesar Salad Small", "7.95", "M,E,G,F,Se", None,
     "Romaine lettuce, baby gem, sesame-herb croutons, anchovies, parmesan, confit garlic dressing, crispy bacon "
     "and boiled egg.", additions("2.80", "3.35")),
    ("Salads", "Caesar Salad Large", "9.95", "M,E,G,F,Se", None,
     "Romaine lettuce, baby gem, sesame-herb croutons, anchovies, parmesan, confit garlic dressing, crispy bacon "
     "and boiled egg.", additions("3.00", "3.55")),
    ("Salads", "Recovery Bowl Small", "8.95", "G,Se,Sul,S", None,
     "Falafel, beetroot hummus, pomegranate, mint, artichokes, edamame, pickled cucumber, avocado, spiced quinoa, "
     "pumpkin seeds, alfalfa sprouts and sour cherry harissa dressing.", additions("1.80", "2.35")),
    ("Salads", "Recovery Bowl Large", "10.95", "G,Se,Sul,S", None,
     "Falafel, beetroot hummus, pomegranate, mint, artichokes, edamame, pickled cucumber, avocado, spiced quinoa, "
     "pumpkin seeds, alfalfa sprouts and sour cherry harissa dressing.", additions("2.00", "2.55")),
    ("Salads", "Salmon Poke Bowl", "14.50", "F,Sul,Mu,S,Se,G,E", None,
     "Japanese salmon poke bowl with sushi rice, wakame seaweed, avocado, edamame, daikon, cucumber, pickled ginger, "
     "spring onion, wasabi and sesame furikake, kewpie mayonnaise and citrus soy dressing.", None),

    ("Pizza", "Margherita", "6.95", "G,M", None, "Tomato-herb sauce and Fior di Latte mozzarella.", pizza("1.30")),
    ("Pizza", "Simply Salami", "8.20", "G,M", None,
     "Tomato-herb sauce, Fior di Latte mozzarella and salami Napoli.", pizza("1.55")),
    ("Pizza", "Spicy Pulled Pork Pizza", "8.75", "G,M,Ce", None,
     "Tomato-herb sauce, Fior di Latte mozzarella, pulled pork, nduja sausage and peppadew pepper.", pizza("1.20")),
    ("Pizza", "The Garden Club", "8.25", "G,M,Sul", None,
     "Tomato-herb sauce, Fior di Latte mozzarella, olive, artichoke, balsamic onion and peppadew pepper.",
     pizza("1.50")),

    ("Dessert", "Fruit Salad", "3.15", None, "Desserts", "Fresh fruit salad.", None),
    ("Dessert", "Sticky Toffee Pudding", "7.25", "M,E,G,S", "Desserts",
     "With butterscotch sauce and vanilla ice cream.", None),
    ("Dessert", "Frangipane Tart", "7.25", "M,E,G,N,S", "Desserts",
     "Seasonal frangipane tart with vanilla ice cream.", None),
    ("Dessert", "Classic Tiramisu", "7.25", "M,E,G,Sul", "Desserts",
     "Espresso, whipped mascarpone and Savoiardi biscuits.", None),
    ("Dessert", "French Vanilla Ice Cream", "2.95", "L,M", "Ice Cream and Sorbet", "Jefferson's. Per scoop.", None),
    ("Dessert", "Vanilla Honeycomb Ice Cream", "2.95", "L,M", "Ice Cream and Sorbet", "Jefferson's. Per scoop.", None),
    ("Dessert", "Chocolate Ice Cream", "2.95", "S,M", "Ice Cream and Sorbet", "Jefferson's. Per scoop.", None),
    ("Dessert", "Salt Caramel Ice Cream", "2.95", "L,M", "Ice Cream and Sorbet", "Jefferson's. Per scoop.", None),
    ("Dessert", "Malted Milk Ball Ice Cream", "2.95", "M", "Ice Cream and Sorbet", "Jefferson's. Per scoop.", None),
    ("Dessert", "Iced Coffee Ice Cream", "2.95", "M", "Ice Cream and Sorbet",
     "Jefferson's iced cold pressed coffee. Per scoop.", None),
    ("Dessert", "Dark Chocolate Sorbet", "2.95", "S", "Ice Cream and Sorbet", "Jefferson's. Vegan. Per scoop.", None),
    ("Dessert", "Lemon Sorbet", "2.95", None, "Ice Cream and Sorbet", "Jefferson's. Vegan. Per scoop.", None),
    ("Dessert", "Mango Sorbet", "2.95", None, "Ice Cream and Sorbet", "Jefferson's. Vegan. Per scoop.", None),

    ("Kids Food", "Kids Chicken Katsu Curry", "7.95", "M,G,S", "Kids Mains", "Steamed rice and edamame beans.", None),
    ("Kids Food", "Kids Smash Burger", "7.95", "G", "Kids Mains", "Beef patty, soft flour bap and Koffmann's fries.",
     FRIES_SWAP),
    ("Kids Food", "Kids Oven Baked Chicken", "7.95", "G", "Kids Mains",
     "Oven baked chicken breast with Koffmann's fries and green vegetables.", FRIES_SWAP),
    ("Kids Food", "Kids Fusilli", "7.95", "M,G", "Kids Mains",
     "Tri-colour fusilli with parmesan and garlic bread.",
     [group("sauce", "Sauce", ["Bolognese", "Tomato sauce"], label="Sauce")]),
    ("Kids Food", "Kids Fish Goujons", "7.95", "F,E,M,G", "Kids Mains",
     "Fish goujons and chunky chips with mushy peas, tartar sauce and lemon.", None),
    ("Kids Food", "Kids Chicken Gyros", "7.95", "M,S,G,Sul", "Kids Mains",
     "Tzatziki, lettuce, tomato, cucumber, flatbread and Koffmann's fries.", FRIES_SWAP),
    ("Kids Food", "Kids Boiled New Potatoes", "1.70", None, "Kids Sides", None, None),
    ("Kids Food", "Kids Green Vegetables", "1.70", None, "Kids Sides", None, None),
    ("Kids Food", "Kids Koffmann's Fries", "1.70", "Mu,Ce", "Kids Sides", None, None),
    ("Kids Food", "Kids Chunky Chips", "1.70", "Mu,Ce", "Kids Sides", None, None),
    ("Kids Food", "Kids Chocolate Brownie", "3.65", "E,S", "Kids Desserts", "Warm, with vanilla ice cream.", None),
    ("Kids Food", "Kids Frozen Yoghurt", "3.10", "M", "Kids Desserts", "BeeMe frozen yoghurt.", None),

    ("New Breakfast", "Pain Raisin", "2.50", "M,E,G", "Morning Treats", "Pastry with raisins.", None),
    ("New Breakfast", "Pain Chocolat", "2.45", "M,E,G", "Morning Treats", "Chocolate-filled pastry.", None),
    ("New Breakfast", "Almond Croissant", "2.65", "M,E,G,N", "Morning Treats", "Croissant with almond filling.", None),
    ("New Breakfast", "Cinnamon Bun", "2.60", "M,E,G", "Morning Treats", "Cinnamon sweet pastry.", None),
    ("New Breakfast", "Muffin", "2.95", "M,E,G", "Morning Treats", "Mega berry or apple cinnamon.",
     [group("flavour", "Flavour", ["Mega berry", "Apple cinnamon"], label="Flavour")]),

    ("Deli", "Toasted Ham and Cheese", "4.95", "M,G", "Toasted Sandwiches", None, None),
    ("Deli", "Toasted Cheese and Tomato", "4.65", "M,G", "Toasted Sandwiches", None, None),
    ("Deli", "Tuna Melt", "5.20", "M,G,F,E", "Toasted Sandwiches", None, None),
    ("Deli", "Toasted Brie and Smoked Bacon", "5.20", "M,G,Sul", "Toasted Sandwiches", None, None),

    ("Extras", "Extra American cheese", "1.00", "M", "Food extras", None, None),
    ("Extras", "Extra red onion", "1.00", None, "Food extras", None, None),
    ("Extras", "Extra jalapeño", "1.00", "Sul", "Food extras", None, None),
    ("Extras", "Extra sweet potato", "1.60", None, "Food extras", None, None),
    ("Extras", "Extra smoky pulled pork", "2.15", "S", "Food extras", None, None),
    ("Extras", "Extra patty", "1.70", None, "Food extras", None, None),
]

SANDWICH_NOTE = "Served with salted crisps."

FILLINGS = [
    ("Coronation Chicken", "4.10", "Coronation Chicken with Mango Chutney", "5.20", "M,E,G,Mu"),
    ("Ham and Cheese", "3.90", "Shaved Ham and Mature Cheddar", "4.95", "M,G"),
    ("Brie and Bacon", "4.30", "Smoked Bacon and Cornish Brie", "5.20", "M,G,Sul"),
    ("Smoked Salmon", "4.90", "Smoked Salmon, Cream Cheese and Cucumber", "6.25", "M,G,F"),
    ("Tuna", "3.80", "Tuna Mayonnaise and Cucumber", "5.20", "Se,M,G"),
    ("Prawn Marie", "4.80", "Marie Rose Prawn and Lettuce", "5.95", "M,E,G,Cr,F,Sul,Mu"),
    ("Egg", "3.20", "Egg Mayonnaise and Mustard Cress", "4.65", "M,E,G,Mu"),
    ("Cheese and Pickle", "3.50", "Cheddar Cheese, Branston Pickle and Tomato", "4.70", "M,G,Sul"),
    (None, None, "Avocado, Tomato, Hummus and Rocket", "4.95", "Se,M,G"),
    (None, None, "Mozzarella, Nut-Free Pesto, Rocket, Tomato and Basil", "5.20", "M,G"),
]

BREAKFAST_ALLERGENS = {
    "Three-Egg Free-Range Omelette": ("Eggs", {"Gruyère cheese": "M", "Smoked salmon": "F"}),
}

EXTRA_ALLERGENS = {"Extra egg": "E", "Extra smoked salmon": "F", "Extra sourdough": "G", "Extra toast": "G"}


def find(category, name):
    return MenuItem.query.filter(MenuItem.category == category,
                                 db.func.lower(MenuItem.name) == name.lower()).first()


def add(category, name, price, allergens, section=None, description=None, modifiers=None):
    db.session.add(MenuItem(
        name=name, category=category, price=price or 0, price_pending=price is None, allergens=a(allergens),
        section=section, description=description, active=True,
        modifiers=json.dumps(modifiers) if modifiers else None,
    ))
    db.session.flush()


def fill(item, price, allergens, section, description, modifiers):
    if item.price_pending and price is not None:
        item.price, item.price_pending = price, False
    if item.allergens is None and allergens is not None:
        item.allergens = a(allergens)
    if not item.section and section:
        item.section = section
    if not item.description and description:
        item.description = description
    if not item.modifiers and modifiers:
        item.modifiers = json.dumps(modifiers)


def add_full_menu():
    if find(*MARKER):
        return

    for name, price, allergens, section, description, modifiers in CAFE_MAINS:
        item = find("Café Mains", name)
        if item:
            fill(item, price, allergens, section, description, modifiers)
        else:
            add("Café Mains", name, price, allergens, section, description, modifiers)
    for item in MenuItem.query.filter_by(category="Café Mains").all():
        if not item.section:
            item.section = LEFTOVER_SECTION

    for category, name, price, allergens, section, description, modifiers in NEW_ITEMS:
        if not find(category, name):
            add(category, name, price, allergens, section, description, modifiers)

    for old, old_price, name, price, allergens in FILLINGS:
        item = (old and find("Fillings", old)) or find("Fillings", name)
        if not item:
            add("Fillings", name, price, allergens, description=SANDWICH_NOTE)
            continue
        if item.name == old and item.price == Decimal(old_price):
            item.name, item.price = name, price
        if item.allergens is None:
            item.allergens = a(allergens)
        if not item.description:
            item.description = SANDWICH_NOTE

    if not find("Bread", "Ryvita"):
        add("Bread", "Ryvita", "0.00", None)

    omelette = find("New Breakfast", "Three-Egg Free-Range Omelette")
    if omelette:
        if omelette.price_pending or omelette.price == Decimal("8.50"):
            omelette.price, omelette.price_pending = "8.90", False
        base, extra = BREAKFAST_ALLERGENS[omelette.name]
        if omelette.allergens in (None, "Eggs,Milk,Fish"):
            omelette.allergens = base
            groups = omelette.modifier_groups()
            for g in groups:
                if g["id"] == "fillings":
                    g["allergens"] = {k: a(v).split(",") for k, v in extra.items()}
            omelette.modifiers = json.dumps(groups)

    for name, codes in EXTRA_ALLERGENS.items():
        item = find("Extras", name)
        if item and item.allergens is None:
            item.allergens = a(codes)

    db.session.commit()

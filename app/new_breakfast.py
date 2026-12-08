import json

from app import db
from app.models import MenuItem

CATEGORY = "New Breakfast"


def eggs(*options, default=None, only_if=None):
    group = {"id": "eggs", "name": "Egg style", "label": "Eggs", "min": 1, "included": 1,
             "options": list(options) or ["Fried", "Poached", "Scrambled"]}
    if default:
        group["default"] = default
    if only_if:
        group["only_if"] = only_if
    return group


def one_of(id, name, *options):
    return {"id": id, "name": name, "min": 1, "included": 1, "options": list(options)}


SERVED_ON = one_of("base", "Served on", "Toast", "English muffin")
POACHED = eggs(default="Poached")

# Menu codes: G gluten, E eggs, M milk, F fish, N nuts, S soya, Se sesame, Mu mustard.
# allergens None = the menu gives none, so the till says "not recorded".
# price None = not on the menu yet; the till won't sell it until a manager sets one.
ITEMS = [
    dict(name="Full Club Breakfast", price="10.95", allergens="Gluten,Eggs",
         description="Cumberland sausage, streaky bacon, black pudding, grilled tomato, mushroom, baked beans, "
                     "hash brown and two eggs of your choice.",
         modifiers=[eggs()]),
    dict(name="Full Vegan Breakfast", price="10.00", allergens="Sesame,Nuts,Soya",
         description="Smoked almond tofu, grilled tomato, mushroom, baked beans, hash brown, spinach and avocado."),
    dict(name="Eggs Florentine", price="8.00", allergens="Milk,Eggs,Gluten",
         description="Two poached eggs served on toast or an English muffin with Hollandaise sauce and spinach.",
         modifiers=[SERVED_ON, POACHED]),
    dict(name="Eggs Benedict", price="8.00", allergens="Milk,Eggs,Gluten",
         description="Two poached eggs served on toast or an English muffin with Hollandaise sauce and ham.",
         modifiers=[SERVED_ON, POACHED]),
    dict(name="Eggs Royale", price="9.40", allergens="Milk,Gluten,Fish,Eggs",
         description="Two poached eggs served on toast or an English muffin with Hollandaise sauce and smoked salmon.",
         modifiers=[SERVED_ON, POACHED]),
    dict(name="Three-Egg Free-Range Omelette", price=None, allergens="Eggs,Milk,Fish",
         description="Free-range three-egg omelette with a choice of three fillings.",
         modifiers=[{"id": "fillings", "name": "Fillings", "min": 0, "included": 3, "paid_extras": True,
                     "options": ["Gruyère cheese", "Tomato", "Sautéed mushroom", "Shaved ham", "Sautéed spinach",
                                 "Onion", "Smoked salmon"]}]),
    dict(name="Breakfast Bap", price="6.50", allergens="Gluten,Eggs,Milk",
         description="Cumberland sausage, streaky bacon and fried egg.",
         modifiers=[eggs(default="Fried")]),
    dict(name="Cumberland Sausage or Bacon Sandwich", price="4.50", allergens="Gluten,Eggs,Milk",
         description="Served on white bread, brown bread, a flour bap or gluten-free bread.",
         modifiers=[one_of("filling", "Sausage or bacon", "Cumberland sausage", "Bacon"),
                    one_of("bread", "Bread", "White bread", "Brown bread", "Flour bap", "Gluten-free bread")]),
    dict(name="Porridge Oats", price="4.95", allergens=None, dietary="Gluten-free, Vegan",
         description="Cooked with oat milk, seasonal berries and organic maple syrup."),
    dict(name="Toasted Sourdough", price="7.95", allergens="Gluten,Eggs,Milk,Fish,Mustard,Sesame",
         description="Served with poached or scrambled eggs and a choice of topping.",
         modifiers=[eggs("Poached", "Scrambled"),
                    one_of("topping", "Topping", "Smashed avocado", "Smoked salmon", "Shaved ham")]),
    dict(name="Eggs on Toasted Sourdough", price="5.00", allergens="Gluten,Eggs,Mustard,Sesame",
         description="Served with a choice of poached, scrambled or fried eggs.",
         modifiers=[eggs("Poached", "Scrambled", "Fried")]),
    dict(name="Create Your Own Breakfast", price="5.00", allergens=None,
         description="Choose three items. Additional items are charged as extras.",
         modifiers=[{"id": "items", "name": "Items", "min": 3, "included": 3, "paid_extras": True,
                     "options": ["Sausage", "Bacon", "Grilled tomato", "Hash brown", "Mushrooms", "Eggs",
                                 "Two slices of toast", "Black pudding"]},
                    eggs(only_if={"group": "items", "option": "Eggs"})]),
    dict(name="Croissant", price="1.80", allergens="Milk,Eggs,Gluten,Soya", section="Morning Treats"),
]


def add_new_breakfast():
    """Add the menu the first time this version runs. Later edits by a manager are left alone."""
    if MenuItem.query.filter_by(category=CATEGORY).first():
        return
    for item in ITEMS:
        db.session.add(MenuItem(
            name=item["name"], category=CATEGORY, price=item["price"] or 0, price_pending=item["price"] is None,
            description=item.get("description"), section=item.get("section"), dietary=item.get("dietary"),
            allergens=item["allergens"], active=True,
            modifiers=json.dumps(item["modifiers"]) if item.get("modifiers") else None,
        ))
        db.session.flush()  # keep ids in menu order
    db.session.commit()

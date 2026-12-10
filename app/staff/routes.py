import json
from decimal import Decimal, ROUND_HALF_UP

from flask import Blueprint, render_template, jsonify, request, abort
from flask_login import login_required, current_user

from app import db
from app.models import (
    Location, MenuItem, DrinkOption, Order, OrderItem, Member, Refund, CreditTransaction, Message,
    ALLERGEN_OPTIONS, ALLERGEN_ALIASES, TILL_CATEGORIES, DRINK_CATEGORIES, SANDWICH_PART_CATEGORIES, ORDER_STATUSES, PAYMENT_METHODS, POINTS_PER_POUND, POINT_VALUE,
)
from app.utils import (
    role_required, next_order_number, next_member_number, normalise_phone,
    points_earned_for, points_needed_for, parse_money,
)

staff_bp = Blueprint("staff", __name__, url_prefix="/staff")

ONGOING_STATUSES = ["Pending", "Preparing", "Confirmed"]
PAID_STATUS = {"Card": "Paid (Simulated)", "Member Points": "Paid (Points)", "Credit Account": "On Account"}



@staff_bp.route("/dashboard")
@login_required
@role_required("staff", "manager")
def dashboard():
    tab = request.args.get("tab", "ongoing")

    query = Order.query.filter_by(staff_id=current_user.id)
    ongoing_count = query.filter(Order.order_status.in_(ONGOING_STATUSES)).count()
    if tab == "delivered":
        orders = query.filter_by(order_status="Delivered").order_by(Order.updated_at.desc()).limit(60).all()
    elif tab == "cancelled":
        orders = query.filter_by(order_status="Cancelled").order_by(Order.updated_at.desc()).limit(60).all()
    else:
        tab = "ongoing"
        orders = query.filter(Order.order_status.in_(ONGOING_STATUSES)).order_by(Order.created_at.desc()).all()

    return render_template("staff/dashboard.html", orders=orders, tab=tab, ongoing_count=ongoing_count)


@staff_bp.route("/orders/new")
@login_required
@role_required("staff", "manager")
def new_order():
    return render_template(
        "staff/new_order.html",
        points_per_pound=POINTS_PER_POUND,
        point_value=float(POINT_VALUE),
    )


@staff_bp.route("/orders/<int:order_id>")
@login_required
@role_required("staff", "manager")
def order_detail(order_id):
    order = Order.query.get_or_404(order_id)
    return render_template("staff/order_detail.html", order=order)


@staff_bp.route("/orders/<int:order_id>/receipt")
@login_required
@role_required("staff", "manager")
def order_receipt(order_id):
    order = Order.query.get_or_404(order_id)
    return render_template("staff/receipt.html", order=order)


@staff_bp.route("/orders/<int:order_id>/status", methods=["POST"])
@login_required
@role_required("staff", "manager")
def update_status(order_id):
    order = Order.query.get_or_404(order_id)
    status = request.form.get("status")
    if status not in ORDER_STATUSES:
        abort(400)
    previous = order.order_status
    if status == "Cancelled" and order.refunds and previous != status:
        return jsonify({"error": "Items on this order were already returned. Return the rest one by one instead."}), 400
    if order.payment_method == "Credit Account" and order.member and previous != status:
        if status == "Cancelled":
            _add_credit(order.member, -order.total, f"Order {order.order_number} cancelled", order)
        elif previous == "Cancelled":
            if order.member.credit_available < order.total:
                return jsonify({"error": "This customer no longer has enough credit to reopen the order."}), 400
            _add_credit(order.member, order.total, f"Order {order.order_number} reopened", order)
    if order.member and previous != status:
        if status == "Cancelled":
            # Give back points spent on this order and take back points earned
            _apply_order_points(order, reverse=True)
        elif previous == "Cancelled":
            _apply_order_points(order, reverse=False)
    order.order_status = status
    if status == "Cancelled":
        order.payment_status = "Cancelled"
    elif previous == "Cancelled":
        order.payment_status = PAID_STATUS.get(order.payment_method, "Paid")
    db.session.commit()
    return jsonify({"ok": True, "status": order.order_status})



def _decimal_to_float(value):
    return float(value) if isinstance(value, Decimal) else value


def _apply_order_points(order, reverse):
    """Apply (or undo, when reverse=True) an order's points against its member."""
    sign = -1 if reverse else 1
    member = order.member
    member.points = max(0, member.points + sign * ((order.points_earned or 0) - (order.points_redeemed or 0)))


def _add_credit(member, amount, note, order=None):
    db.session.add(CreditTransaction(
        member_id=member.id, order_id=order.id if order else None,
        staff_id=current_user.id, amount=amount, note=note,
    ))


def _member_json(m):
    return {
        "id": m.id,
        "member_number": m.member_number,
        "name": m.name,
        "phone": m.phone or "",
        "points": m.points or 0,
        "credit_enabled": bool(m.credit_enabled),
        "credit_limit": float(m.credit_limit or 0),
        "credit_balance": float(m.credit_balance),
    }


def _menu_item_json(i):
    if i.category in DRINK_CATEGORIES:
        kind = "drink"
    elif i.category == "Fillings":
        kind = "sandwich"
    else:
        kind = "item"
    return {
        "id": i.id, "kind": kind, "name": i.name, "price": _decimal_to_float(i.price),
        "description": i.description or "", "section": i.section or "", "dietary": i.dietary or "",
        "allergens": i.allergen_list(), "modifiers": i.modifier_groups(),
        "extra_price": _decimal_to_float(i.extra_price), "price_pending": bool(i.price_pending),
    }


def _price_food_extras(raw_ids):
    """The "Extra ..." and "No ..." choices on a food item. Returns (options, cost, error message)."""
    ids = raw_ids if isinstance(raw_ids, list) else []
    rows = MenuItem.query.filter(MenuItem.id.in_(ids), MenuItem.category == "Extras", MenuItem.active == True).all()  # noqa: E712
    if len(rows) != len(ids):
        return None, None, "One of the extras selected is no longer available."
    rows.sort(key=lambda r: ids.index(r.id))
    return [{"name": r.name, "price": float(r.price)} for r in rows], sum((r.price for r in rows), Decimal("0.00")), None


def _work_out_discount(subtotal, discount):
    """Whole-order discount, {"type": "percent" or "amount", "value": ...}. Returns (amount off, label, error)."""
    if not discount:
        return Decimal("0.00"), None, None
    value = parse_money(discount.get("value")) if isinstance(discount, dict) else None
    if not value:
        return None, None, "Enter a valid discount."
    if discount.get("type") == "percent" and value <= 100:
        off = (subtotal * value / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return off, f"Discount {value.normalize():f}%", None
    if discount.get("type") == "amount":
        return min(value, subtotal), "Discount", None
    return None, None, "Enter a valid discount."


def _price_selections(menu_item, selections):
    """Check the choices made for an item against its modifier groups.
    Returns (options, extra cost, error message)."""
    selections = selections if isinstance(selections, dict) else {}
    options, cost = [], Decimal("0.00")
    for group in menu_item.modifier_groups():
        only_if = group.get("only_if")  # e.g. ask for egg style only when Eggs was picked
        if only_if and only_if["option"] not in (selections.get(only_if["group"]) or []):
            continue
        chosen = selections.get(group["id"]) or []
        if not isinstance(chosen, list) or len(set(map(str, chosen))) != len(chosen) \
                or any(c not in group["options"] for c in chosen):
            return None, None, f"Please check the choices for {menu_item.name}."
        if len(chosen) < group["min"]:
            return None, None, f"{menu_item.name}: choose {group['name'].lower()}."
        for n, choice in enumerate(chosen):
            if n < group["included"]:
                options.append({"name": f"{group['label']}: {choice}" if group.get("label") else choice, "price": 0.0})
                continue
            if not group.get("paid_extras"):
                return None, None, f"{menu_item.name}: too many choices for {group['name'].lower()}."
            if menu_item.extra_price is None:
                return None, None, f"The price for extras on {menu_item.name} has not been set yet."
            options.append({"name": f"Extra: {choice}", "price": float(menu_item.extra_price)})
            cost += menu_item.extra_price
    return options, cost, None


@staff_bp.route("/api/menu")
@login_required
@role_required("staff", "manager")
def api_menu():
    locations = [
        {"id": l.id, "name": l.name}
        for l in Location.query.filter_by(active=True).order_by(Location.name).all()
    ]

    def items_for(category):
        rows = MenuItem.query.filter_by(category=category, active=True).order_by(MenuItem.name).all()
        return [
            {"id": i.id, "name": i.name, "price": _decimal_to_float(i.price), "allergens": i.allergen_list()}
            for i in rows
        ]

    def till_items(sources):
        found = []
        for source in sources:
            # New Breakfast keeps the printed menu's order; everything else is A-Z as before
            order = MenuItem.id if source == "New Breakfast" else MenuItem.name
            found += MenuItem.query.filter_by(category=source, active=True).order_by(order).all()
        return [_menu_item_json(i) for i in found]

    drink_options = [
        {"id": o.id, "name": o.name, "price": _decimal_to_float(o.price_adjustment)}
        for o in DrinkOption.query.filter_by(active=True).order_by(DrinkOption.id).all()
    ]

    return jsonify({
        "locations": locations,
        "hot_drinks": items_for("Hot Drinks"),
        "drinks": items_for("Drinks"),
        "fillings": items_for("Fillings"),
        "bread": items_for("Bread"),
        "extras": items_for("Sandwich Extras"),
        "drink_options": drink_options,
        "allergens": ALLERGEN_OPTIONS,
        "categories": [{"name": label, "items": till_items(sources)} for label, sources in TILL_CATEGORIES],
    })


@staff_bp.route("/api/members/search")
@login_required
@role_required("staff", "manager")
def api_members_search():
    q = request.args.get("q", "").strip()
    if not q:
        return jsonify({"results": []})
    filters = [Member.member_number.ilike(f"%{q}%"), Member.name.ilike(f"%{q}%")]
    phone_q = normalise_phone(q).lstrip("+")
    if len(phone_q) >= 3:
        filters.append(Member.phone.ilike(f"%{phone_q}%"))
    rows = Member.query.filter(
        Member.active == True,  # noqa: E712
        db.or_(*filters),
    ).limit(10).all()
    return jsonify({"results": [_member_json(m) for m in rows]})


@staff_bp.route("/api/members", methods=["POST"])
@login_required
@role_required("staff", "manager")
def api_create_member():
    """Quick member sign-up from the order screen: name, surname and phone."""
    data = request.get_json(force=True, silent=True) or {}
    first_name = (data.get("first_name") or "").strip()
    surname = (data.get("surname") or "").strip()
    phone = normalise_phone(data.get("phone"))

    if not first_name or not surname:
        return jsonify({"error": "Please enter the member's name and surname."}), 400
    if len(phone.lstrip("+")) < 6:
        return jsonify({"error": "Please enter a valid phone number."}), 400

    existing = Member.query.filter_by(phone=phone).first()
    if existing:
        return jsonify({
            "error": f"This phone number already belongs to member {existing.member_number} ({existing.name}).",
            "existing": _member_json(existing),
        }), 409

    member = Member(
        member_number=next_member_number(),
        name=f"{first_name} {surname}",
        phone=phone,
        points=0,
        active=True,
    )
    db.session.add(member)
    db.session.commit()
    return jsonify({"ok": True, "member": _member_json(member)}), 201


@staff_bp.route("/api/orders", methods=["POST"])
@login_required
@role_required("staff", "manager")
def api_create_order():
    data = request.get_json(force=True, silent=True) or {}

    location = Location.query.get(data.get("location_id"))
    if not location or not location.active:
        return jsonify({"error": "Please choose a valid location."}), 400

    try:
        table_number = int(data.get("table_number"))
    except (TypeError, ValueError):
        return jsonify({"error": "Please choose a table number."}), 400
    if table_number < 1 or table_number > 50:
        return jsonify({"error": "Table number must be between 1 and 50."}), 400

    raw_items = data.get("items") or []
    if not raw_items:
        return jsonify({"error": "Add at least one item before placing the order."}), 400

    allergy_status = bool(data.get("allergy_status"))
    allergens = data.get("allergens") or []
    allergens = [ALLERGEN_ALIASES.get(a, a) for a in allergens]
    allergens = [a for a in allergens if a in ALLERGEN_OPTIONS]
    if not allergy_status:
        allergens = []

    member = None
    if data.get("member_id"):
        member = Member.query.get(data.get("member_id"))
        if not member or not member.active:
            return jsonify({"error": "That member account is not active."}), 400

    payment_method = data.get("payment_method")
    if payment_method not in PAYMENT_METHODS:
        return jsonify({"error": "Please choose a payment method."}), 400
    if payment_method == "Member Points" and not member:
        return jsonify({"error": "Select a member to pay with points."}), 400
    if payment_method == "Credit Account" and (not member or not member.credit_enabled):
        return jsonify({"error": "Choose a customer who has a credit account."}), 400

    order_items = []
    total = Decimal("0.00")

    for raw in raw_items:
        item_type = raw.get("type")
        try:
            quantity = int(raw.get("quantity", 1))
        except (TypeError, ValueError):
            quantity = 0
        if not 1 <= quantity <= 99:
            return jsonify({"error": "Quantity must be between 1 and 99."}), 400

        if item_type == "drink":
            menu_item = MenuItem.query.get(raw.get("menu_item_id"))
            if not menu_item or not menu_item.active or menu_item.category not in DRINK_CATEGORIES:
                return jsonify({"error": "One of the drinks selected is no longer available."}), 400

            option_ids = raw.get("option_ids") or []
            options = DrinkOption.query.filter(DrinkOption.id.in_(option_ids), DrinkOption.active == True).all()  # noqa: E712
            option_payload = [{"name": o.name, "price": _decimal_to_float(o.price_adjustment)} for o in options]

            unit_price = menu_item.price + sum((o.price_adjustment for o in options), Decimal("0.00"))
            line_total = unit_price * quantity

            order_items.append(OrderItem(
                menu_item_id=menu_item.id,
                item_name=menu_item.name,
                item_type="drink",
                base_price=menu_item.price,
                quantity=quantity,
                total_price=line_total,
                options=json.dumps(option_payload),
            ))
            total += line_total

        elif item_type == "sandwich":
            filling = MenuItem.query.get(raw.get("filling_id"))
            bread = MenuItem.query.get(raw.get("bread_id"))
            if not filling or not bread or filling.category != "Fillings" or bread.category != "Bread":
                return jsonify({"error": "Please choose a filling and bread for the sandwich."}), 400

            extra_ids = raw.get("extra_ids") or []
            extras = MenuItem.query.filter(
                MenuItem.id.in_(extra_ids), MenuItem.category == "Sandwich Extras", MenuItem.active == True  # noqa: E712
            ).all()

            option_payload = [{"name": bread.name, "price": _decimal_to_float(bread.price)}]
            option_payload += [{"name": e.name, "price": _decimal_to_float(e.price)} for e in extras]

            food_extras, food_extra_cost, problem = _price_food_extras(raw.get("mod_ids"))
            if problem:
                return jsonify({"error": problem}), 400
            option_payload += food_extras

            unit_price = filling.price + bread.price + sum((e.price for e in extras), food_extra_cost)
            line_total = unit_price * quantity

            order_items.append(OrderItem(
                menu_item_id=filling.id,
                item_name=f"{filling.name} Sandwich",
                item_type="sandwich",
                base_price=filling.price,
                quantity=quantity,
                total_price=line_total,
                options=json.dumps(option_payload),
            ))
            total += line_total
        elif item_type == "item":
            menu_item = MenuItem.query.get(raw.get("menu_item_id"))
            if not menu_item or not menu_item.active or menu_item.category in DRINK_CATEGORIES + SANDWICH_PART_CATEGORIES:
                return jsonify({"error": "One of the items selected is no longer available."}), 400
            if menu_item.price_pending:
                return jsonify({"error": f"{menu_item.name} has no price yet. A manager can set it under Menu."}), 400

            option_payload, extra_cost, problem = _price_selections(menu_item, raw.get("selections"))
            if problem:
                return jsonify({"error": problem}), 400
            food_extras, food_extra_cost, problem = _price_food_extras(raw.get("mod_ids"))
            if problem:
                return jsonify({"error": problem}), 400
            option_payload += food_extras
            line_total = (menu_item.price + extra_cost + food_extra_cost) * quantity

            order_items.append(OrderItem(
                menu_item_id=menu_item.id,
                item_name=menu_item.name,
                item_type="item",
                base_price=menu_item.price,
                quantity=quantity,
                total_price=line_total,
                options=json.dumps(option_payload),
            ))
            total += line_total
        else:
            return jsonify({"error": "Unrecognised item type."}), 400

    discount, discount_label, problem = _work_out_discount(total, data.get("discount"))
    if problem:
        return jsonify({"error": problem}), 400
    total -= discount

    # The till sends the total it showed the customer. If a manager changed a
    # price in the meantime, stop rather than charge a different amount.
    if data.get("expected_total") is not None and parse_money(data["expected_total"]) != total:
        return jsonify({"error": "A menu price has changed. Check the new total and take payment again.",
                        "menu_changed": True}), 409

    amount_received = None
    change_due = None
    payment_status = "Pending"
    points_earned = 0
    points_redeemed = 0

    if payment_method == "Member Points":
        points_redeemed = points_needed_for(total)
        if member.points < points_redeemed:
            return jsonify({
                "error": f"Not enough points: this order needs {points_redeemed} points "
                         f"and the member has {member.points}."
            }), 400
        payment_status = "Paid (Points)"
    elif payment_method == "Cash":
        amount_received = parse_money(data.get("amount_received", "0"))
        if amount_received is None:
            return jsonify({"error": "Enter a valid cash amount."}), 400
        if amount_received < total:
            return jsonify({"error": "Amount received is less than the order total."}), 400
        change_due = amount_received - total
        payment_status = "Paid"
    elif payment_method == "Credit Account":
        if member.credit_available < total:
            return jsonify({"error": f"Over the credit limit: £{max(member.credit_available, 0):.2f} available."}), 400
        payment_status = "On Account"
    else:
        # Card — demo mode uses a clearly labelled simulated payment
        if not data.get("payment_confirmed"):
            return jsonify({"error": "Please confirm the card payment before placing the order."}), 400
        payment_status = "Paid (Simulated)"

    # Members earn points on every order they pay for with money (not with points)
    if member and payment_method != "Member Points":
        points_earned = points_earned_for(total)

    order = Order(
        order_number=next_order_number(),
        staff_id=current_user.id,
        member_id=member.id if member else None,
        location_id=location.id,
        table_number=table_number,
        allergy_status=allergy_status,
        allergens_text=",".join(allergens),
        payment_method=payment_method,
        payment_status=payment_status,
        order_status="Pending",
        total=total,
        discount=discount,
        discount_label=discount_label,
        amount_received=amount_received,
        change_due=change_due,
        points_earned=points_earned,
        points_redeemed=points_redeemed,
    )
    order.items = order_items
    if member:
        member.points = (member.points or 0) + points_earned - points_redeemed
    db.session.add(order)
    if payment_method == "Credit Account":
        db.session.flush()
        _add_credit(member, total, f"Order {order.order_number}", order)
    db.session.commit()

    return jsonify({
        "ok": True,
        "change_due": _decimal_to_float(change_due),
        "order_id": order.id,
        "order_number": order.order_number,
        "total": _decimal_to_float(total),
        "points_earned": points_earned,
        "points_redeemed": points_redeemed,
        "member_points": member.points if member else None,
    })



@staff_bp.route("/api/orders/recent")
@login_required
@role_required("staff", "manager")
def api_recent_orders():
    rows = Order.query.filter_by(staff_id=current_user.id).order_by(Order.id.desc()).limit(12).all()
    return jsonify({"orders": [{
        "id": o.id, "order_number": o.order_number, "total": float(o.total), "table": o.table_number,
        "location": o.location.name, "time": o.created_at.isoformat() + "Z", "status": o.order_status,
    } for o in rows]})


@staff_bp.route("/api/members/<int:member_id>")
@login_required
@role_required("staff", "manager")
def api_member(member_id):
    return jsonify({"member": _member_json(Member.query.get_or_404(member_id))})


@staff_bp.route("/api/credit")
@login_required
@role_required("staff", "manager")
def api_credit_accounts():
    owing = db.session.query(CreditTransaction.member_id)
    rows = Member.query.filter(
        db.or_(Member.credit_enabled == True, Member.id.in_(owing))  # noqa: E712
    ).order_by(Member.name).all()
    accounts = [_member_json(m) for m in rows]
    return jsonify({"accounts": accounts, "total_owed": round(sum(a["credit_balance"] for a in accounts), 2)})


def _credit_detail(member):
    rows = (CreditTransaction.query.filter_by(member_id=member.id)
            .order_by(CreditTransaction.id.desc()).limit(30).all())
    return jsonify({"member": _member_json(member), "transactions": [{
        "amount": float(t.amount), "note": t.note, "staff": t.staff.name, "time": t.created_at.isoformat() + "Z",
    } for t in rows]})


@staff_bp.route("/api/credit/<int:member_id>")
@login_required
@role_required("staff", "manager")
def api_credit_account(member_id):
    return _credit_detail(Member.query.get_or_404(member_id))


@staff_bp.route("/api/credit/<int:member_id>/payment", methods=["POST"])
@login_required
@role_required("staff", "manager")
def api_credit_payment(member_id):
    """The customer pays off some or all of what they owe."""
    member = Member.query.get_or_404(member_id)
    data = request.get_json(force=True, silent=True) or {}
    amount = parse_money(data.get("amount"))
    if not amount:
        return jsonify({"error": "Enter the amount being paid."}), 400
    if amount > member.credit_balance:
        return jsonify({"error": f"The customer only owes £{member.credit_balance:.2f}."}), 400
    if data.get("method") not in ("Cash", "Card"):
        return jsonify({"error": "Choose cash or card."}), 400
    _add_credit(member, -amount, f"Paid by {data['method'].lower()}")
    db.session.commit()
    return _credit_detail(member)


@staff_bp.route("/api/credit/<int:member_id>/settings", methods=["POST"])
@login_required
@role_required("manager")
def api_credit_settings(member_id):
    """Only managers decide who gets credit and how much."""
    member = Member.query.get_or_404(member_id)
    data = request.get_json(force=True, silent=True) or {}
    limit = parse_money(data.get("limit"))
    if limit is None:
        return jsonify({"error": "Enter a valid credit limit."}), 400
    member.credit_enabled = bool(data.get("enabled"))
    member.credit_limit = limit
    db.session.commit()
    return _credit_detail(member)


@staff_bp.route("/api/messages", methods=["GET", "POST"])
@login_required
@role_required("staff", "manager")
def api_messages():
    if request.method == "POST":
        body = str((request.get_json(force=True, silent=True) or {}).get("body") or "").strip()
        if not body or len(body) > 500:
            return jsonify({"error": "Write a message of up to 500 characters."}), 400
        db.session.add(Message(sender_id=current_user.id, body=body))
        db.session.commit()
    rows = Message.query.order_by(Message.id.desc()).limit(50).all()
    if rows:
        current_user.last_read_message_id = rows[0].id
        db.session.commit()
    return jsonify({"messages": [{
        "sender": m.sender.name, "mine": m.sender_id == current_user.id, "body": m.body,
        "time": m.created_at.isoformat() + "Z",
    } for m in reversed(rows)]})


@staff_bp.route("/api/messages/unread")
@login_required
@role_required("staff", "manager")
def api_messages_unread():
    count = Message.query.filter(
        Message.id > (current_user.last_read_message_id or 0), Message.sender_id != current_user.id
    ).count()
    return jsonify({"unread": count})


REFUND_WORDS = {
    "Cash": "Give the customer £{amount} in cash.",
    "Card": "Refund £{amount} on the card machine.",
    "Credit Account": "£{amount} was taken off {member}'s credit account.",
    "Member Points": "{points} points were given back to {member}.",
}


@staff_bp.route("/orders/<int:order_id>/return", methods=["POST"])
@login_required
@role_required("staff", "manager")
def return_item(order_id):
    order = Order.query.get_or_404(order_id)
    data = request.get_json(force=True, silent=True) or {}
    item = OrderItem.query.filter_by(id=data.get("item_id"), order_id=order.id).first()
    if order.order_status == "Cancelled":
        return jsonify({"error": "This order was cancelled, so there is nothing to return."}), 400
    if item is None:
        return jsonify({"error": "That item isn't on this order."}), 400
    left = item.quantity - order.returned_quantity(item)
    try:
        quantity = int(data.get("quantity", 1))
    except (TypeError, ValueError):
        quantity = 0
    if not 1 <= quantity <= left:
        return jsonify({"error": f"You can return up to {left} of this item."}), 400

    items_total = sum((i.total_price for i in order.items), Decimal("0.00"))
    share = order.total / items_total if items_total else Decimal("0")
    amount = (item.total_price / item.quantity * quantity * share).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    amount = min(amount, order.total - order.refunded_total)

    member, points_back = order.member, 0
    if order.payment_method == "Credit Account" and member:
        _add_credit(member, -amount, f"Return on order {order.order_number}", order)
    if member and order.total:
        if order.points_redeemed:
            points_back = int((Decimal(order.points_redeemed) * amount / order.total).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
            member.points += points_back
        if order.points_earned:
            taken = int(Decimal(order.points_earned) * amount / order.total)
            member.points = max(0, member.points - taken)

    db.session.add(Refund(order_id=order.id, order_item_id=item.id, quantity=quantity, amount=amount,
                          method=order.payment_method or "Cash", staff_id=current_user.id))
    db.session.flush()
    if all(order.returned_quantity(i) >= i.quantity for i in order.items):
        order.payment_status = "Refunded"
    db.session.commit()

    message = REFUND_WORDS.get(order.payment_method, REFUND_WORDS["Cash"]).format(
        amount=f"{amount:.2f}", member=member.name if member else "the customer", points=points_back)
    return jsonify({"ok": True, "amount": float(amount), "message": message})

from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.services.billing.payment import bill_line_total, bill_quantity, bill_unit_price, calculate_appointment_total


@pytest.mark.parametrize(
    ("item", "unit", "quantity", "line"),
    [
        ({"name": "Consultation", "price": 500, "qty": 1}, "500", "1", "500.00"),
        ({"name": "Syrup", "price": 120, "qty": 3}, "120", "3", "360.00"),
        ({"name": "Tablets", "unit_price": 100, "quantity": 2, "amount": 200}, "100", "2", "200.00"),
        ({"name": "Dressing", "amount": 250, "quantity": 2}, "125.00", "2", "250.00"),
        ({"name": "Legacy", "amount": 80}, "80.00", "1", "80.00"),
        ({"name": "Free", "price": 0, "qty": 1}, "0", "1", "0.00"),
        ({"name": "Empty"}, "0.00", "1", "0.00"),
    ],
)
def test_every_bill_item_shape_is_priced_once(item, unit, quantity, line):
    assert bill_unit_price(item) == Decimal(unit)
    assert bill_quantity(item) == Decimal(quantity)
    assert bill_line_total(item) == Decimal(line)


def test_dashboard_items_with_quantity_are_not_double_counted():
    visit = SimpleNamespace(
        bill_items=[
            {"name": "Consultation Fee", "price": 500, "qty": 1},
            {"name": "Paracetamol", "unit_price": 30, "quantity": 4, "amount": 120},
        ]
    )
    assert calculate_appointment_total(visit) == Decimal("620.00")


def test_visit_without_bill_is_free():
    assert calculate_appointment_total(SimpleNamespace(bill_items=None)) == Decimal("0.00")

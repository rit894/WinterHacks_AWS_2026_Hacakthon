import pytest

from backend.app import database as db
from backend.app.inventory import need, reconcile, require_pickup_allowed, revised, units


@pytest.mark.parametrize("value", [-1, 0.5, True, "1"])
def test_invalid_units(value):
    with pytest.raises(ValueError):
        units(value)


def test_versions_need_and_pickup():
    assert need(0, 10, 0) == 0
    with pytest.raises(ValueError):
        need(0, 0, 0, creating=True)
    with pytest.raises(ValueError):
        need(0, 0, 1)
    with pytest.raises(db.Conflict):
        revised({"version": 2}, 1)
    with pytest.raises(db.Conflict) as error:
        require_pickup_allowed({"needsReview": True})
    assert error.value.status == 409
    require_pickup_allowed({"needsReview": False})


def test_partial_delivery_and_receipt_drift():
    bundle = db.record("BUNDLE#coat", "BUNDLE", id="coat", item="jacket", quantity=9,
                       status="in_transit", activeAssignmentId="trip", deliveredQuantity=4)
    other = db.record("BUNDLE#other", "BUNDLE", id="other", item="blanket", quantity=6,
                      status="available", deliveredQuantity=0)
    request = db.record("REQUEST#need", "REQUEST", id="need", item="jacket", shelterId="place",
                        allocated=5, delivered=4, target=9)
    assignment = db.record("ASSIGNMENT#trip", "ASSIGNMENT", id="trip", bundleId="coat",
                           item="jacket", status="in_transit", quantity=9, deliveredQuantity=4,
                           stops=[{"requestId": "need", "quantity": 9, "delivered": 4}])
    rows = [bundle, other, request, assignment, db.commitment("need", "trip", 5),
            db.receipt("trip", "need", "coat", "place", "actor", "jacket", 4)]
    totals = reconcile(rows)
    assert totals["jacket"] == {"registered": 9, "in_transit": 5, "delivered": 4}
    assert totals["blanket"]["registered"] == totals["blanket"]["available"] == 6
    for invalid in (rows[:-1], rows[:-2] + rows[-1:], rows + rows[-1:]):
        with pytest.raises(ValueError):
            reconcile(invalid)
    bundle["deliveredQuantity"] += 1
    with pytest.raises(ValueError):
        reconcile(rows)

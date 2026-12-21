"""Targeted R6 matrix gap tests and controlled-inconsistency guard tests."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from backend.app import auth, database as db, delivery, requests as req_mod
from backend.app.inventory import revised
from backend.tests.test_change_need import A, PATCH
from backend.tests.test_operations import BODY, CLAIM, VERSION, call, demo, invoke, snapshot
from backend.tests.test_reallocate import COORD, plan, stop, transit
from backend.tests.test_receive import B, receive


def test_c11_stock_and_commitments_preserved(demo):
    # Reserved assignment: demand reduction flags needsReview without changing bundle, stops, or link.
    aid = call(demo, "demo-v1", CLAIM, BODY)["id"]
    b_before = demo.get("BUNDLE#B1")
    link_before = demo.get("REQUEST#A-blanket", "ACTIVE#" + aid)
    stops_before = demo.get("ASSIGNMENT#" + aid)["stops"]
    call(demo, A, PATCH, dict(target=20, expectedVersion=2))
    assert demo.get("BUNDLE#B1") == b_before
    assert demo.get("REQUEST#A-blanket", "ACTIVE#" + aid) == link_before
    a_after = demo.get("ASSIGNMENT#" + aid)
    assert a_after["needsReview"] is True and a_after["status"] == "reserved"
    assert a_after["stops"] == stops_before and a_after["version"] == 2
    req_after = demo.get("REQUEST#A-blanket")
    assert (req_after["allocated"], req_after["delivered"]) == (50, 0)

    # In-transit assignment: demand reduction also preserves bundle, stops, and link.
    call(demo, A, PATCH, dict(target=50, expectedVersion=3))
    call(demo, "demo-v1", "/assignments/" + aid + "/cancel", dict(expectedVersion=2))
    aid2 = call(demo, "demo-v1", CLAIM, dict(BODY, expectedBundleVersion=3, expectedRequestVersion=5))["id"]
    call(demo, "demo-v1", "/assignments/" + aid2 + "/pickup", VERSION)
    b2_before = demo.get("BUNDLE#B1")
    link2_before = demo.get("REQUEST#A-blanket", "ACTIVE#" + aid2)
    call(demo, A, PATCH, dict(target=10, expectedVersion=6))
    assert demo.get("BUNDLE#B1") == b2_before
    assert demo.get("REQUEST#A-blanket", "ACTIVE#" + aid2) == link2_before
    a2_after = demo.get("ASSIGNMENT#" + aid2)
    assert a2_after["needsReview"] is True and a2_after["status"] == "in_transit" and a2_after["version"] == 3


def test_c16_inconsistent_commitments_and_direct_ownership(demo):
    aid = call(demo, "demo-v1", CLAIM, BODY)["id"]
    # Direct ownership check in requests.change_need (isolated from auth.authorize).
    foreign_user = demo.get("USER#" + B)
    with pytest.raises(auth.Forbidden):
        req_mod.change_need(demo, foreign_user, "A-blanket", dict(target=10, expectedVersion=2))

    # Inconsistent assignment status / item / missing assignment detected as Conflict.
    a_row = demo.get("ASSIGNMENT#" + aid)
    for bad_fields in ({"status": "delivered"}, {"item": "jacket"}):
        broken = revised(a_row, a_row["version"], **bad_fields)
        demo.transact([db.put(broken, a_row)])
        assert invoke(A, PATCH, dict(target=10, expectedVersion=2))[0] == 409
        restored = revised(broken, broken["version"], **{k: a_row[k] for k in bad_fields})
        demo.transact([db.put(restored, broken)])
        a_row = restored
    snapshot(demo)


def test_c17_concurrent_membership_change(demo):
    aid = call(demo, "demo-v1", CLAIM, BODY)["id"]
    user = demo.get("USER#" + A)
    # Revoke manager's shelter membership between authorization and change_need commit.
    revoked = revised(user, user["version"], shelterIds=["B"])
    ready, done = Event(), Event()

    def pause(params, **kwargs):
        if any("Put" in op and op["Put"]["Item"]["entityType"]["S"] == "REQUEST"
               for op in params["TransactItems"]):
            ready.set()
            assert done.wait(15)

    demo.client.meta.events.register("before-parameter-build.dynamodb.TransactWriteItems", pause)
    try:
        with ThreadPoolExecutor(1) as pool:
            fut = pool.submit(invoke, A, PATCH, dict(target=10, expectedVersion=2))
            assert ready.wait(15)
            demo.transact([db.put(revoked, user)])
            done.set()
            assert fut.result()[0] == 409
    finally:
        demo.client.meta.events.unregister("before-parameter-build.dynamodb.TransactWriteItems", pause)

    assert demo.get("REQUEST#A-blanket")["version"] == 2
    assert demo.get("ASSIGNMENT#" + aid)["needsReview"] is False
    assert invoke(A, PATCH, dict(target=10, expectedVersion=2))[0] == 403


def test_a09_reallocate_bad_stop_quantities(demo):
    path = transit(demo) + "/reallocate"
    for bad in (0, -1, -50, False, True, 1.5, "50"):
        call(demo, COORD, path, plan(2, stop("A", bad, 2)), status=400)


def test_a12_others_allocations_preserved(demo):
    # Two in-transit assignments both linked to B-blanket; reallocating assignment 1 preserves assignment 2.
    call(demo, B, "/requests/B-blanket", dict(target=60, expectedVersion=1))
    gift = call(demo, COORD, "/bundles", dict(pointId="C1", quantity=20, item="blanket"))
    a1 = transit(demo).split("/")[-1]
    a2 = call(demo, "demo-v2", "/bundles/" + gift["id"] + "/claim",
              dict(requestId="B-blanket", expectedBundleVersion=1, expectedRequestVersion=2))["id"]
    call(demo, "demo-v2", "/assignments/" + a2 + "/pickup", VERSION)
    link2_before = demo.get("REQUEST#B-blanket", "ACTIVE#" + a2)
    a2_before = demo.get("ASSIGNMENT#" + a2)

    # Reallocate a1: 20 to A, 30 to B (B already has 20 from a2 -> total 50 <= target 60).
    call(demo, COORD, "/assignments/" + a1 + "/reallocate",
         plan(2, stop("A", 20, 2), stop("B", 30, 3)))
    assert demo.get("REQUEST#B-blanket", "ACTIVE#" + a2) == link2_before
    assert demo.get("ASSIGNMENT#" + a2) == a2_before
    assert demo.get("REQUEST#B-blanket")["allocated"] == 50
    assert demo.get("REQUEST#A-blanket")["allocated"] == 20


def test_a13_net_deltas_and_zero_delta_guard(demo):
    path = transit(demo)
    aid = path.split("/")[-1]
    c_req = call(demo, B, "/requests", dict(shelterId="B", item="blanket", target=40, urgency="normal"))
    cid = c_req["id"]
    # Initial split: 20 A, 30 B.
    call(demo, COORD, path + "/reallocate", plan(2, stop("A", 20, 2), stop("B", 30, 1)))
    a_before = demo.get("REQUEST#A-blanket")
    link_a_before = demo.get("REQUEST#A-blanket", "ACTIVE#" + aid)
    # Reallocate keeping A at 20 (delta=0), reducing B from 30 to 10 (delta=-20), adding C at 20 (delta=+20).
    call(demo, COORD, path + "/reallocate",
         plan(3, stop("A", 20, a_before["version"]), stop("B", 10, 2),
              dict(requestId=cid, quantity=20, expectedRequestVersion=1)))
    # Zero-delta request A and its ACTIVE link must keep the exact same versions (guarded, not bumped).
    assert demo.get("REQUEST#A-blanket")["version"] == a_before["version"]
    assert demo.get("REQUEST#A-blanket", "ACTIVE#" + aid) == link_a_before
    assert demo.get("REQUEST#B-blanket")["allocated"] == 10
    assert demo.get("REQUEST#B-blanket")["version"] == 3
    assert demo.get("REQUEST#" + cid)["allocated"] == 20
    assert demo.get("REQUEST#" + cid)["version"] == 2


def test_a15_new_commitment_conditional(demo):
    path = transit(demo)
    aid = path.split("/")[-1]
    # Inject a colliding ACTIVE link for B-blanket before reallocating into B-blanket.
    blocker = db.commitment("B-blanket", aid, 10)
    demo.transact([db.put(blocker)])
    assert invoke(COORD, path + "/reallocate", plan(2, stop("A", 20, 2), stop("B", 30, 1)))[0] == 409
    assert demo.get("ASSIGNMENT#" + aid)["version"] == 2
    demo.transact([db.remove_link(blocker)])
    snapshot(demo)


def test_a16_existing_commitment_updated_once(demo):
    path = transit(demo)
    aid = path.split("/")[-1]
    link_before = demo.get("REQUEST#A-blanket", "ACTIVE#" + aid)
    assert (link_before["quantity"], link_before["version"]) == (50, 1)
    call(demo, COORD, path + "/reallocate", plan(2, stop("A", 20, 2), stop("B", 30, 1)))
    link_after = demo.get("REQUEST#A-blanket", "ACTIVE#" + aid)
    assert (link_after["quantity"], link_after["version"]) == (20, 2)
    # Removing A completely deletes the ACTIVE link.
    call(demo, B, "/requests/B-blanket", dict(target=50, expectedVersion=2))
    call(demo, COORD, path + "/reallocate", dict(plan(3, stop("B", 50, 3)), removedVersions={"A-blanket": 3}))
    assert demo.get("REQUEST#A-blanket", "ACTIVE#" + aid) is None


def test_a20_failed_reallocate_preserves_review(demo):
    path = transit(demo)
    aid = path.split("/")[-1]
    call(demo, A, PATCH, dict(target=20, expectedVersion=2))
    assert demo.get("ASSIGNMENT#" + aid)["needsReview"] is True
    before = snapshot(demo)
    # Shortage failure (B only has target 30, plan asks 31 for B) preserves needsReview=True.
    call(demo, COORD, path + "/reallocate", plan(3, stop("A", 19, 3), stop("B", 31, 1)), status=409)
    assert snapshot(demo) == before
    assert demo.get("ASSIGNMENT#" + aid)["needsReview"] is True
    # Stale version failure also preserves needsReview=True.
    call(demo, COORD, path + "/reallocate", plan(2, stop("A", 20, 3), stop("B", 30, 1)), status=409)
    assert snapshot(demo) == before
    assert demo.get("ASSIGNMENT#" + aid)["needsReview"] is True


def test_r16_split_stop_overdelivery(demo):
    path = transit(demo)
    # Split 20 to A, 30 to B (assignment total remaining is 50).
    call(demo, COORD, path + "/reallocate", plan(2, stop("A", 20, 2), stop("B", 30, 1)))
    # 21 exceeds A's stop (20) while staying well below assignment remaining (50).
    call(demo, A, path + "/receive", receive(3, 21, "A-blanket"), status=400)


def test_r04_direct_receive_ownership(demo):
    aid = transit(demo).split("/")[-1]
    foreign_user = demo.get("USER#" + B)
    with pytest.raises(auth.Forbidden):
        delivery.receive(demo, foreign_user, aid, receive(2, 5, "A-blanket"))


def test_r26_receive_replay_denied_after_shelter_revoked(demo):
    path = transit(demo)
    args = (A, path + "/receive", receive(2, 5, "A-blanket"), "scoped-replay")
    first = call(demo, *args)
    assert first["receipt"]["quantity"] == 5
    user = demo.get("USER#" + A)
    demo.transact([db.put(revised(user, user["version"], shelterIds=["B"]), user)])
    # Direct execute_once replay check (isolated from auth.authorize) must still reject revoked shelterScope.
    ctx = {"authorizer": {"jwt": {"claims": {
        "sub": A, "token_use": "access", "cognito:groups": ["shelter_manager"],
    }}}}
    with pytest.raises(auth.Forbidden):
        demo.execute_once(ctx, "receive", path.split("/")[-1], "scoped-replay",
                          receive(2, 5, "A-blanket"), lambda _: (_ for _ in ()).throw(AssertionError("re-executed")))


def test_inf_version_increment_exactly_once():
    row = db.record("PLACE#p1", "PLACE")
    skipped = {**row, "version": 3}
    with pytest.raises(ValueError, match="one version increment"):
        db.put(skipped, row)


def test_ra02_assignment_status_isolated_from_bundle(demo):
    # Controlled inconsistency: bundle is in_transit, assignment is reserved -> load() status guard must reject 409.
    aid = transit(demo).split("/")[-1]
    a_row = demo.get("ASSIGNMENT#" + aid)
    broken = revised(a_row, a_row["version"], status="reserved")
    demo.transact([db.put(broken, a_row)])
    assert invoke(COORD, "/assignments/" + aid + "/reallocate", plan(broken["version"], stop("A", 50, 2)))[0] == 409
    assert invoke(A, "/assignments/" + aid + "/receive", receive(broken["version"], 1, "A-blanket"))[0] == 409
    restored = revised(broken, broken["version"], status="in_transit")
    demo.transact([db.put(restored, broken)])
    snapshot(demo)


def test_ra03_stale_assignment_version_checked_before_body_sum(demo):
    path = transit(demo) + "/reallocate"
    # Stale expectedVersion (1 vs 2) paired with short stop sum (10 vs 50) must return 409 before 400.
    call(demo, COORD, path, plan(1, stop("A", 10, 2)), status=409)


def test_ra06_duplicate_stop_isolated_from_sum_check(demo):
    path = transit(demo) + "/reallocate"
    # Second duplicate has full remaining quantity (50), so dict-collapsed sum would equal 50 if dedup guard is absent.
    call(demo, COORD, path, plan(2, stop("A", 10, 2), stop("A", 50, 2)), status=400)


def test_ra10_affected_31_while_new_stops_30(demo):
    path = transit(demo)
    # Assignment has 1 undelivered old stop (A-blanket); replacing it with 30 new stops makes len(new|history)=30
    # while len(affected = old|new)=31, isolating len(affected) > 30 from len(history|new) > 30.
    extras = [stop(f"x{i}", 1) for i in range(29)] + [stop("B", 21, 1)]
    error = call(demo, COORD, path + "/reallocate", plan(2, *extras), status=409)
    assert error["code"] == "capacity"


def test_rc05_review_block_isolated_from_target_bound(demo):
    path = transit(demo)
    # Reduce A's target from 50 to 20 (delivered=0, allocated=50 -> needsReview=True).
    # Receiving 1 unit satisfies delivered+1 <= target (1 <= 20) and 1 <= allocated, so ONLY needsReview blocks it.
    call(demo, A, PATCH, dict(target=20, expectedVersion=2))
    call(demo, A, path + "/receive", receive(3, 1, "A-blanket"), status=409)


def test_rc06_non_outstanding_stop_checked_before_destinations(demo):
    path = transit(demo)
    aid = path.split("/")[-1]
    call(demo, A, path + "/receive", receive(2, 12, "A-blanket"))
    call(demo, B, "/requests/B-blanket", dict(target=40, expectedVersion=1))
    call(demo, COORD, path + "/reallocate", dict(plan(3, stop("B", 38, 2)), removedVersions={"A-blanket": 3}))
    # A-blanket stop is historical (remaining=0). Calling delivery.receive directly as foreign user B must hit
    # the early remaining-stop Conflict guard before reaching the shelterId Forbidden check.
    foreign = demo.get("USER#" + B)
    with pytest.raises(db.Conflict):
        delivery.receive(demo, foreign, aid, receive(4, 1, "A-blanket"))


def test_inf02_inactive_user_with_matching_sub_denied(demo):
    user = demo.get("USER#" + A)
    demo.transact([db.put(revised(user, user["version"], active=False), user)])
    assert invoke(A, "/board")[0] == 403


def test_rc08_corrupted_assignment_delivered_quantity_rejected(demo):
    # Deliberately corrupt assignment.deliveredQuantity (45 delivered of 50) while stop still shows
    # delivered=0 (remaining=50). Even though stop remaining (50) > assignment remaining (5),
    # inventory.outstanding() rejects the corrupted manifest with 409 before line 111 is reached.
    path = transit(demo)
    aid = path.split("/")[-1]
    a_row = demo.get("ASSIGNMENT#" + aid)
    broken = revised(a_row, a_row["version"], deliveredQuantity=45)
    demo.transact([db.put(broken, a_row)])
    assert invoke(A, path + "/receive", receive(broken["version"], 10, "A-blanket"))[0] == 409
    assert demo.get("ASSIGNMENT#" + aid) == broken
    restored = revised(broken, broken["version"], deliveredQuantity=0)
    demo.transact([db.put(restored, broken)])
    snapshot(demo)


@pytest.mark.parametrize("action", ["change_need", "reallocate", "receive"])
def test_r6_stale_commit_guards(demo, action):
    """Mutate every guarded record between prepare() and transact() to prove commit-time version guards."""
    path = transit(demo)
    aid = path.split("/")[-1]
    if action == "change_need":
        actor_pk = "USER#" + A
        # Reduce target below allocated (review=True) AND raise target (review=False) to exercise both Put and ConditionCheck on assignment.
        for target in (20, 60):
            targets = [
                (actor_pk, "META"),
                ("REQUEST#A-blanket", "META"),
                ("REQUEST#A-blanket", "ACTIVE#" + aid),
                ("ASSIGNMENT#" + aid, "META"),
            ]
            for pk, sk in targets:
                user = demo.get(actor_pk)
                req_v = demo.get("REQUEST#A-blanket")["version"]
                actions, _ = req_mod.change_need(demo, user, "A-blanket", dict(target=target, expectedVersion=req_v))
                old = demo.get(pk, sk)
                demo.transact([db.put(revised(old, old["version"]), old)])
                before = snapshot(demo)
                with pytest.raises(db.Conflict):
                    demo.transact([db.guard(user), *actions])
                assert snapshot(demo) == before
    elif action == "reallocate":
        actor_pk = "USER#" + COORD
        # Split first so we have an updated stop (A), a zero-delta stop (C), an added stop (B), and a removed stop in a second pass.
        c_req = call(demo, B, "/requests", dict(shelterId="B", item="blanket", target=40, urgency="normal"))
        cid = c_req["id"]
        call(demo, COORD, path + "/reallocate",
             plan(2, stop("A", 30, 2), dict(requestId=cid, quantity=20, expectedRequestVersion=1)))
        # Plan: keep C at 20 (delta=0), reduce A from 30 to 10 (delta=-20), add B at 20 (delta=+20).
        targets = [
            (actor_pk, "META"),
            ("BUNDLE#B1", "META"),
            ("ASSIGNMENT#" + aid, "META"),
            ("REQUEST#A-blanket", "META"),
            ("REQUEST#A-blanket", "ACTIVE#" + aid),
            ("REQUEST#" + cid, "META"),
            ("REQUEST#" + cid, "ACTIVE#" + aid),
            ("REQUEST#B-blanket", "META"),
        ]
        for pk, sk in targets:
            user = demo.get(actor_pk)
            av = demo.get("ASSIGNMENT#" + aid)["version"]
            va = demo.get("REQUEST#A-blanket")["version"]
            vb = demo.get("REQUEST#B-blanket")["version"]
            vc = demo.get("REQUEST#" + cid)["version"]
            body = plan(av, stop("A", 10, va), stop("B", 20, vb),
                        dict(requestId=cid, quantity=20, expectedRequestVersion=vc))
            actions, _ = delivery.reallocate(demo, user, aid, body)
            old = demo.get(pk, sk)
            demo.transact([db.put(revised(old, old["version"]), old)])
            before = snapshot(demo)
            with pytest.raises(db.Conflict):
                demo.transact([db.guard(user), *actions])
            assert snapshot(demo) == before
    else:
        actor_pk = "USER#" + A
        # Test both partial receipt (updates link) and final receipt (deletes link).
        for qty in (10, 50):
            targets = [
                (actor_pk, "META"),
                ("BUNDLE#B1", "META"),
                ("ASSIGNMENT#" + aid, "META"),
                ("REQUEST#A-blanket", "META"),
                ("REQUEST#A-blanket", "ACTIVE#" + aid),
            ]
            for pk, sk in targets:
                user = demo.get(actor_pk)
                av = demo.get("ASSIGNMENT#" + aid)["version"]
                actions, _ = delivery.receive(demo, user, aid, receive(av, qty))
                old = demo.get(pk, sk)
                demo.transact([db.put(revised(old, old["version"]), old)])
                before = snapshot(demo)
                with pytest.raises(db.Conflict):
                    demo.transact([db.guard(user), *actions])
                assert snapshot(demo) == before

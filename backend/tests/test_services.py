import math
from datetime import timedelta

import pytest


def test_gtfs_import_repeatable_and_valid(app):
    from scripts.import_gtfs import import_feed, parse_time
    from app.core.config import settings
    from app.database.db import get_conn, one
    a = import_feed(settings.gtfs_zip)
    b = import_feed(settings.gtfs_zip)
    assert a["stops"] == b["stops"] and a["trips"] == b["trips"] and a.get("errors", 0) == 0
    with get_conn() as conn:
        assert one(conn, "SELECT COUNT(*) c FROM stops")["c"] == a["stops"]
        assert one(conn, "SELECT COUNT(*) c FROM stops WHERE lat NOT BETWEEN -90 AND 90")["c"] == 0
        bad = one(conn, "SELECT COUNT(*) c FROM stop_times st LEFT JOIN stops s USING(stop_id) WHERE s.stop_id IS NULL")["c"]
        assert bad == 0
        # shape points are ordered by sequence
        seqs = [r[0] for r in conn.execute("SELECT seq FROM route_shapes WHERE shape_id=(SELECT shape_id FROM route_shapes LIMIT 1)")]
        assert seqs == sorted(seqs)
    assert parse_time("25:10:00") == 25 * 3600 + 600
    with pytest.raises(ValueError):
        parse_time("10:61:00")


def test_report_decay_weighting(app):
    from app.services.demand import _aggregate
    from app.database.db import iso, utcnow
    now = utcnow()
    fresh = {"stop_id": "S", "crowd_level": "Extreme", "passenger_count": 80, "reported_at": iso(now)}
    old = {"stop_id": "S", "crowd_level": "Low", "passenger_count": 5, "reported_at": iso(now - timedelta(minutes=60))}
    lam = math.log(2) / 15
    agg = _aggregate([fresh, old], now, lam)
    w_old = math.exp(-lam * 60)
    assert math.isclose(agg.occupancy, (1.2 + 0.35 * w_old) / (1 + w_old), rel_tol=1e-3)
    assert agg.level == "Extreme" and agg.conflicting
    assert agg.passenger_estimate > 70  # recent count dominates


def test_report_validation(app):
    from app.services import demand
    with pytest.raises(demand.ReportRejected):
        demand.submit_report(None, "12182", "Packed", None)
    with pytest.raises(demand.ReportRejected):
        demand.submit_report(None, "12182", "High", 9999)
    with pytest.raises(demand.ReportRejected):
        demand.submit_report(None, "NOPE", "High", None)


def test_queue_model():
    from app.services.queue_model import available_capacity, extra_wait_for_position, occupancy_pct, simulate_queue
    assert occupancy_pct(45, 60) == 75.0 and available_capacity(45, 60) == 15
    r = simulate_queue(initial_waiting=30, arrivals_per_headway=10, capacity=60, onboard_per_trip=40, trips=3, headway_mins=10)
    s = r["steps"]
    assert s[0]["served"] == 20 and s[0]["unserved"] == 10          # min(waiting, seats)
    assert s[1]["waiting"] == 20                                     # unserved + new arrivals
    assert r["baseline_wait_mins"] == 5.0                            # headway / 2
    assert extra_wait_for_position(1, 20, 10) == 0 and extra_wait_for_position(21, 20, 10) == 10


def test_public_endpoints_and_journeys(client):
    assert client.get("/api/health").json()["status"] == "ok"
    stop = client.get("/api/stops/12182").json()
    assert stop["name"] and stop["routes"]
    v = client.get("/api/routes/1/vehicles").json()
    assert v["geometry"] and "SIMULATED" in v["data_label"]
    j = client.get("/api/journeys", params={"origin": "12181", "destination": "7565"}).json()
    assert j["options"], "expected at least one itinerary between Pearl Layout and CBT"
    assert client.get("/api/stops/does-not-exist").status_code == 404


def test_simulation_reports_only_calculated_changes(app):
    from app.services import simulation
    same = simulation.run(simulation.Scenario())
    assert all(v == 0 for v in same["delta"].values())
    more = simulation.run(simulation.Scenario(extra_buses=1))
    assert more["delta"]["avg_wait_mins"] < 0 and more["delta"]["operating_cost_inr"] > 0
    with pytest.raises(ValueError):
        simulation.run(simulation.Scenario(demand_multiplier=50))


def test_relief_dispatch_alert_reaches_passengers(app, monkeypatch):
    from app.services import dispatch_service, network, passenger
    from app.core import security
    from tests.conftest import make_user
    # Pin to morning peak (08:00 local) so the test does not depend on the wall clock.
    peak = network.now_local().replace(hour=8, minute=0, second=0, microsecond=0)
    monkeypatch.setattr(network, "now_local", lambda: peak)
    recs = dispatch_service.recommendations()["recommendations"]
    assert recs, "expected at least one relief recommendation"
    rec = recs[0]
    op = security.get_user(make_user(roles=("operator", "passenger"))[0])
    rider_id = make_user()[0]
    dispatch_service.approve(op, rec["route_id"], rec["bus_id"])
    after = dispatch_service.recommendations()["recommendations"]
    assert not any(r["route_id"] == rec["route_id"] and r["bus_id"] == rec["bus_id"] for r in after)
    msgs = [a for a in passenger.alerts_for(rider_id) if a["kind"] == "relief_dispatch"]
    assert msgs and msgs[0]["route_id"] == rec["route_id"]


def test_operator_sees_bookings_and_can_allocate_bus(app, client):
    from app.services import dispatch_service, network, passenger
    from tests.conftest import login, make_user

    r = next(x for x in network.all_routes() if x["stop_count"] >= 2 and x["trip_count"] > 0)
    stops = network.route_stops(r["route_id"])
    rider_id, _, _ = make_user(("passenger",))
    bk = passenger.create_booking(rider_id, r["route_id"], stops[0]["stop_id"], stops[-1]["stop_id"])

    # Passenger cannot read operator bookings
    _, p_email, p_pw = make_user(("passenger",))
    login(client, p_email, p_pw)
    assert client.get("/api/operator/bookings").status_code == 403

    # Operator sees the booking and can release & manually allocate a bus
    _, o_email, o_pw = make_user(("operator",))
    csrf, _ = login(client, o_email, o_pw)
    h = {"x-csrf-token": csrf}
    res = client.get("/api/operator/bookings")
    assert res.status_code == 200
    data = res.json()
    assert any(b["booking_id"] == bk["booking_id"] for b in data["bookings"])
    free = data["available_buses"]
    if not free:
        rel_bus = dispatch_service.build_system()[0].fleet
        rid_bus = next(bid for bid, b in rel_bus.items() if b.status.value == "ReliefDispatch")
        assert client.post(f"/api/operator/buses/{rid_bus}/release", headers=h).status_code == 200
        bus_id = rid_bus
    else:
        bus_id = free[0]["bus_id"]
    assign = client.post("/api/operator/dispatch/assign",
                         json={"route_id": r["route_id"], "bus_id": bus_id}, headers=h)
    assert assign.status_code == 200 and assign.json()["status"] == "ReliefDispatch"
    alerts = passenger.alerts_for(rider_id)
    assert any(a["kind"] == "relief_dispatch" and a["route_id"] == r["route_id"] for a in alerts)


def test_demo_checkout_payment_methods_and_refund(app, passenger):
    from app.services import network
    client, csrf = passenger
    h = {"x-csrf-token": csrf}
    r = next(x for x in network.all_routes() if x["stop_count"] >= 2 and x["trip_count"] > 0)
    stops = network.route_stops(r["route_id"])
    base = {"route_id": r["route_id"], "origin_stop": stops[0]["stop_id"], "destination_stop": stops[-1]["stop_id"]}

    # Invalid payment method rejected
    assert client.post("/api/bookings", json={**base, "payment_method": "Crypto"}, headers=h).status_code == 422

    # Demo UPI payment creates Demo Paid + DEMO- reference
    b1 = client.post("/api/bookings", json={**base, "payment_method": "UPI (Demo)"}, headers=h)
    assert b1.status_code == 201
    d1 = b1.json()
    assert d1["payment_method"] == "UPI (Demo)"
    assert d1["payment_status"] == "Demo Paid"
    assert d1["payment_ref"] and d1["payment_ref"].startswith("DEMO-")

    # Cancelling a Demo Paid booking flips status to Refunded (Demo)
    canc = client.post(f"/api/bookings/{d1['booking_id']}/status", json={"status": "Cancelled"}, headers=h)
    assert canc.status_code == 200 and canc.json()["payment_status"] == "Refunded (Demo)"

    # Pay on boarding has no payment_ref
    b2 = client.post("/api/bookings", json={**base, "payment_method": "Pay on boarding"}, headers=h)
    assert b2.status_code == 201
    d2 = b2.json()
    assert d2["payment_status"] == "Pay on boarding" and d2["payment_ref"] is None

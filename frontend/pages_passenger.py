"""Passenger portal: CrowdCheck, BusPulse, RouteEscape, MissedBus, bookings and alerts."""
from __future__ import annotations

from fastapi import Request
from nicegui import run, ui

from app.services import demand, network, passenger, queue_model
from frontend.session import Ctx
from frontend.theme import bar, card, chip, crowd_badge, esc, load_color, section_title, shell
from frontend.widgets import defer, focus_stop, map_view, route_select, show_route, stop_select

MAP_ID = "passenger-map"
ALL = ("passenger", "admin")


@ui.page("/passenger", title="Passenger · TRANSITIQ")
def passenger_page(request: Request):
    ctx = Ctx(request)
    if (redirect := ctx.guard_page(*ALL)):
        return redirect
    state = {"stop": None}
    selects: list[ui.select] = []

    def set_stop(stop_id: str | None, from_map: bool = False) -> None:
        if not stop_id or stop_id == state["stop"]:
            return
        state["stop"] = stop_id
        for s in selects:
            if s.value != stop_id:
                s.set_value(stop_id)
        if not from_map:
            focus_stop(MAP_ID, stop_id)
        pulse.refresh()
        missed_routes.refresh()

    ui.on("tiq_stop", lambda e: set_stop(e.args.get("stop_id"), from_map=True))
    ui.on("tiq_route", lambda e: None)

    with shell(ctx, "/passenger"):
        with ui.row().classes("w-full items-end justify-between"):
            section_title(f"Hi {ctx.user['name'].split(' ')[0]}", "PASSENGER PORTAL")
            with ui.row().classes("gap-2"):
                chip("REAL GTFS"); chip("USER-SUBMITTED"); chip("ESTIMATED"); chip("SIMULATED")
        with ui.row().classes("w-full gap-6 items-start"):
            # ------------------------------------------------------------ left panel
            with ui.column().classes("w-full lg:w-[440px] gap-4"):
                with card("w-full p-0"):
                    with ui.tabs().props("dense align=left inline-label outside-arrows mobile-arrows").classes("w-full") as tabs:
                        t_crowd = ui.tab("CrowdCheck", icon="groups")
                        t_pulse = ui.tab("BusPulse", icon="schedule")
                        t_route = ui.tab("RouteEscape", icon="alt_route")
                        t_missed = ui.tab("MissedBus", icon="hourglass_bottom")
                        t_book = ui.tab("Bookings", icon="confirmation_number")
                        t_alert = ui.tab("Alerts", icon="notifications")
                    with ui.tab_panels(tabs, value=t_crowd, animated=True).classes("w-full bg-transparent"):
                        with ui.tab_panel(t_crowd):
                            crowd_panel(ctx, selects, set_stop)
                        with ui.tab_panel(t_pulse):
                            selects.append(stop_select("Stop", lambda e: set_stop(e.value)))
                            defer(pulse, state)
                        with ui.tab_panel(t_route):
                            route_panel(ctx)
                        with ui.tab_panel(t_missed):
                            selects.append(stop_select("Stop where you couldn't board", lambda e: set_stop(e.value)))
                            missed_routes(ctx, state)
                        with ui.tab_panel(t_book):
                            bookings(ctx)
                        with ui.tab_panel(t_alert):
                            defer(alerts, ctx)
                            ui.timer(30, alerts.refresh)
            # ------------------------------------------------------------ map
            with ui.column().classes("flex-1 min-w-[300px] w-full gap-2 lg:sticky lg:top-20"):
                map_view(MAP_ID)
                ui.label("Click any stop for details. Route chips in the popup show the route and its simulated buses.") \
                    .classes("tiq-muted text-xs")


def crowd_panel(ctx: Ctx, selects: list, set_stop) -> None:
    ui.label("Report how crowded your stop is right now.").classes("tiq-muted text-sm")
    sel = stop_select("Bus stop", lambda e: set_stop(e.value))
    selects.append(sel)
    level = ui.toggle(["Low", "Moderate", "High", "Extreme"], value="Moderate").props("spread no-caps color=blue-grey-1 text-color=dark toggle-color=primary") \
        .classes("w-full mt-2")
    count = ui.number("Passengers waiting (optional)", min=0, max=500, step=1, format="%d") \
        .props("outlined dense color=primary").classes("w-full")

    def submit() -> None:
        user = ctx.check(*ALL)
        if not user:
            return
        if not sel.value:
            ui.notify("Choose a stop first (search or click it on the map).", type="warning")
            return
        n = int(count.value) if count.value not in (None, "") else None
        try:
            demand.submit_report(user["id"], sel.value, level.value, n)
        except demand.ReportRejected as exc:
            ui.notify(str(exc), type="warning")
            return
        ui.notify(f"Thanks! {level.value} crowding reported at {network.stop_index()[sel.value]['name']}.", type="positive")
        ui.run_javascript(f"TIQ.refreshCrowd('{MAP_ID}')")
        count.set_value(None)

    ui.button("Submit crowd report", icon="send", on_click=submit).classes("tiq-btn-primary w-full mt-2").props("unelevated no-caps")
    ui.label("Reports are time-weighted: recent ones count most, and duplicates within a few minutes are ignored.") \
        .classes("tiq-muted text-xs")


@ui.refreshable
async def pulse(state: dict) -> None:
    if not state["stop"]:
        ui.label("Pick a stop to see upcoming buses.").classes("tiq-muted text-sm mt-2")
        return
    skel = ui.element("div").classes("tiq-skeleton w-full h-24 mt-2")
    data = await run.io_bound(passenger.bus_pulse, state["stop"])
    skel.delete()
    if not data["arrivals"]:
        ui.label("No more scheduled departures from this stop today.").classes("tiq-muted text-sm mt-2")
        return
    with ui.row().classes("gap-2 mt-2"):
        chip("REAL GTFS"); chip("ESTIMATED")
    for i, a in enumerate(data["arrivals"]):
        with ui.element("div").classes("tiq-card-flat p-3 w-full tiq-enter").style(f"animation-delay:{i * .04:.2f}s"):
            with ui.row().classes("w-full items-center justify-between no-wrap"):
                with ui.column().classes("gap-0"):
                    ui.label(f"{a['short_name']} · {a['time']}").classes("font-semibold")
                    ui.label(a["headsign"] or "").classes("tiq-muted text-xs")
                with ui.column().classes("items-end gap-1"):
                    ui.label("due" if a["minutes_away"] == 0 else f"{a['minutes_away']} min").classes("tiq-mono")
                    crowd_badge(a["crowd_level"])
            ui.label(f"≈ {a['estimated_seats_free']} of {a['capacity']} places free (estimated)").classes("tiq-muted text-xs mt-1")
            bar(a["occupancy_pct"], load_color(a["occupancy_pct"] / 100))
    ui.label("Times are the published timetable (no live GPS feed is available). Occupancy is estimated.") \
        .classes("tiq-muted text-xs")


def route_panel(ctx: Ctx) -> None:
    ui.label("Find a journey and compare time, waiting and crowding.").classes("tiq-muted text-sm")
    o = stop_select("From")
    d = stop_select("To")
    results = ui.column().classes("w-full gap-3 mt-2")

    async def search() -> None:
        if not ctx.check(*ALL):
            return
        if not o.value or not d.value or o.value == d.value:
            ui.notify("Choose two different stops.", type="warning")
            return
        results.clear()
        with results:
            ui.element("div").classes("tiq-skeleton w-full h-28")
        plan = await run.io_bound(passenger.plan_journey, o.value, d.value)
        results.clear()
        with results:
            if not plan["options"]:
                ui.label("No direct or one-transfer journey found between these stops.").classes("tiq-muted")
                return
            if plan["explanation"]:
                ui.html(f'<div class="tiq-alert info">{esc(plan["explanation"])}</div>', sanitize=False).classes("w-full")
            for i, opt in enumerate(plan["options"]):
                with ui.element("div").classes("tiq-card-flat p-3 w-full tiq-enter").style(
                        f"animation-delay:{i * .05:.2f}s;{'border-color:#0284c7' if i == 0 else ''}"):
                    with ui.row().classes("w-full justify-between items-center"):
                        ui.label(("Recommended · " if i == 0 else "") + ("Direct" if not opt["transfers"] else "1 transfer")) \
                            .classes("font-semibold" + (" text-sky-700" if i == 0 else ""))
                        ui.label(f"{opt['total_mins']:.0f} min").classes("tiq-mono text-lg")
                    ui.label(f"Ride {opt['ride_mins']:.0f} · wait {opt['wait_mins']:.0f} min · peak load "
                             f"{opt['peak_load_factor']:.0%}").classes("tiq-muted text-xs")
                    for leg in opt["legs"]:
                        with ui.row().classes("items-center gap-2 mt-1 no-wrap w-full"):
                            ui.button(leg["route"], on_click=lambda rid=leg["route_id"]: show_route(MAP_ID, rid)) \
                                .props("dense outline no-caps color=primary size=sm")
                            ui.label(f"{leg['from']} → {leg['to']} ({leg['stops']} stops)").classes("text-sm truncate")
                            crowd_badge(leg["crowding"])
                            if opt["transfers"]:
                                ui.button("Book", icon="confirmation_number",
                                          on_click=lambda l=leg: book(ctx, l["route_id"], l["from_stop_id"], l["to_stop_id"])) \
                                    .props("flat dense no-caps color=primary size=sm")
                    if not opt["transfers"]:
                        leg = opt["legs"][0]
                        ui.button("Book this trip", icon="confirmation_number",
                                  on_click=lambda l=leg: book(ctx, l["route_id"], l["from_stop_id"], l["to_stop_id"])) \
                            .props("flat dense no-caps color=primary").classes("mt-1")
            ui.label(plan["data_label"]).classes("tiq-muted text-xs")

    ui.button("Find routes", icon="search", on_click=search).classes("tiq-btn-primary w-full").props("unelevated no-caps")


def _pay_color(status: str | None) -> str:
    if status == "Demo Paid":
        return "green-6"
    if status == "Refunded (Demo)":
        return "grey-7"
    return "amber-8"


def show_receipt_dialog(b: dict) -> None:
    pay_method = b.get("payment_method") or "Pay on boarding"
    pay_status = b.get("payment_status") or "Pay on boarding"
    pay_ref = b.get("payment_ref")
    with ui.dialog() as dlg, card("min-w-[320px] max-w-[420px]"):
        with ui.row().classes("w-full items-center justify-between"):
            ui.label("Booking ticket & receipt").classes("tiq-section-title")
            chip("DEMO")
        ui.html('<div class="tiq-alert info mt-1">Prototype receipt — <b>no real money</b> was charged.</div>',
                sanitize=False).classes("w-full")
        with ui.element("div").classes("tiq-card-flat p-3 w-full gap-1 flex flex-col mt-1"):
            ui.label(f"Booking ID: {b['booking_id']}").classes("tiq-mono text-sm font-semibold text-sky-700")
            ui.label(f"Route: {b['short_name']}").classes("text-sm")
            ui.label(f"From: {b['origin_name']}").classes("text-sm")
            ui.label(f"To: {b['destination_name']}").classes("text-sm")
            ui.label(f"Fare: ₹{b['fare_paid']:.0f} (prototype fare)").classes("text-sm font-semibold")
            ui.label(f"Payment method: {pay_method}").classes("tiq-muted text-xs mt-1")
            with ui.row().classes("items-center gap-2"):
                ui.label("Payment status:").classes("tiq-muted text-xs")
                ui.badge(pay_status, color=_pay_color(pay_status))
            if pay_ref:
                ui.label(f"Reference: {pay_ref}").classes("tiq-mono tiq-muted text-xs")
            ui.label(f"Status: {b['status']} · {b.get('created_at', '')}").classes("tiq-muted text-xs")
        with ui.row().classes("justify-end w-full mt-2"):
            ui.button("Close", on_click=dlg.close).classes("tiq-btn-primary").props("unelevated no-caps")
    dlg.open()


def book(ctx: Ctx, route_id: str, origin: str, dest: str) -> None:
    user = ctx.check(*ALL)
    if not user:
        return
    try:
        q = passenger.quote_fare(route_id, origin, dest)
    except (ValueError, LookupError) as exc:
        ui.notify(str(exc), type="warning")
        return
    with ui.dialog() as dlg, card("min-w-[340px] max-w-[440px]"):
        with ui.row().classes("w-full items-center justify-between"):
            ui.label("Demo checkout").classes("tiq-section-title")
            chip("DEMO")
        ui.html('<div class="tiq-alert info mt-1"><b>DEMO MODE</b> — no real charge is made. '
                'Do not enter real card or banking details.</div>', sanitize=False).classes("w-full")
        with ui.element("div").classes("tiq-card-flat p-3 w-full mt-1"):
            ui.label(f"Route {q['short_name']}").classes("font-semibold")
            ui.label(f"{q['origin_name']} → {q['destination_name']}").classes("tiq-muted text-sm")
            ui.label(f"₹{q['fare_paid']:.0f}").classes("tiq-mono text-2xl text-sky-700 mt-1")
            ui.label("Prototype distance-based fare").classes("tiq-muted text-xs")

        ui.label("Choose payment option").classes("text-sm font-semibold mt-2")
        method = ui.toggle(list(passenger.PAYMENT_METHODS), value="UPI (Demo)") \
            .props("spread no-caps color=blue-grey-1 text-color=dark toggle-color=primary").classes("w-full")
        note = ui.label("").classes("tiq-muted text-xs mt-1")

        def update_note() -> None:
            if method.value == "UPI (Demo)":
                note.set_text("Simulates instant UPI approval (no UPI app opened, no money debited).")
            elif method.value == "Card (Demo)":
                note.set_text("Simulates instant card approval (demo token only — no card number required).")
            else:
                note.set_text("Reserves your booking now; pay the conductor on boarding.")

        method.on_value_change(lambda: update_note())
        update_note()

        def confirm() -> None:
            u = ctx.check(*ALL)
            if not u:
                dlg.close()
                return
            try:
                b = passenger.create_booking(u["id"], route_id, origin, dest, payment_method=method.value)
            except (ValueError, LookupError) as exc:
                ui.notify(str(exc), type="warning")
                return
            dlg.close()
            bookings.refresh()
            ui.notify(f"Booked {b['booking_id']} ({b['payment_status']}).", type="positive")
            show_receipt_dialog(b)

        with ui.row().classes("justify-end w-full gap-2 mt-3"):
            ui.button("Cancel", on_click=dlg.close).props("flat no-caps")
            ui.button("Confirm booking (Demo)", icon="check_circle", on_click=confirm) \
                .classes("tiq-btn-primary").props("unelevated no-caps")
    dlg.open()


@ui.refreshable
def missed_routes(ctx: Ctx, state: dict) -> None:
    if not state["stop"]:
        ui.label("Choose the stop where a full bus passed you.").classes("tiq-muted text-sm mt-2")
        return
    rmap = network.route_map()
    opts = {r: f"{rmap[r]['short_name']} — {rmap[r]['long_name']}" for r in network.routes_at_stop(state["stop"])}
    rsel = route_select("Bus you couldn't board", options=opts)
    out = ui.column().classes("w-full")
    queues_box = ui.column().classes("w-full gap-1 mt-3")

    def render_queues() -> None:
        queues_box.clear()
        queues = queue_model.stop_queues(state["stop"])
        if not queues:
            return
        with queues_box:
            ui.label("Riders left behind at this stop").classes("text-sm font-semibold")
            for q in queues[:6]:
                ui.label(f"{q['short_name']}: {q['waiting']} waiting · headway {q['headway_mins']} min").classes("tiq-muted text-sm")

    def report() -> None:
        user = ctx.check(*ALL)
        if not user or not rsel.value:
            ui.notify("Choose the route.", type="warning") if user else None
            return
        try:
            r = queue_model.record_missed(user["id"], state["stop"], rsel.value)
        except ValueError as exc:
            ui.notify(str(exc), type="warning")
            return
        out.clear()
        with out:
            with ui.element("div").classes("tiq-card-flat p-3 w-full tiq-enter"):
                ui.label(f"You're #{r['queue_position']} in the queue for this route").classes("font-semibold")
                ui.label(f"Headway ≈ {r['headway_mins']} min · expected free places on next bus ≈ "
                         f"{r['seats_expected_next_bus']}").classes("tiq-muted text-sm")
                ui.label(f"Estimated additional wait: {r['estimated_extra_wait_mins']} min").classes("text-lg text-amber-700")
                chip("ESTIMATED")
        render_queues()

    ui.button("I couldn't board", icon="report", on_click=report).classes("tiq-btn-primary w-full").props("unelevated no-caps")
    render_queues()


@ui.refreshable
def bookings(ctx: Ctx) -> None:
    user = ctx.user
    items = passenger.list_bookings(user["id"])
    if not items:
        ui.label("No bookings yet. Use RouteEscape to find and book a trip.").classes("tiq-muted text-sm")
        return
    nxt = {"Booked": ["Waiting", "Cancelled"], "Waiting": ["Boarded", "Cancelled"], "Boarded": ["Completed"]}

    def change(bid: str, status: str) -> None:
        u = ctx.check(*ALL)
        if not u:
            return
        try:
            passenger.change_booking_status(u["id"], bid, status)
            ui.notify(f"{bid}: {status}", type="positive")
        except (ValueError, LookupError) as exc:
            ui.notify(str(exc), type="warning")
        bookings.refresh()

    for b in items:
        pay_method = b.get("payment_method") or "Pay on boarding"
        pay_status = b.get("payment_status") or "Pay on boarding"
        with ui.element("div").classes("tiq-card-flat p-3 w-full"):
            with ui.row().classes("w-full justify-between items-center"):
                ui.label(f"{b['booking_id']} · route {b['short_name']}").classes("font-semibold")
                ui.badge(b["status"], color="primary" if b["status"] in ("Booked", "Waiting", "Boarded") else "grey-8")
            ui.label(f"{b['origin_name']} → {b['destination_name']} · ₹{b['fare_paid']:.0f}").classes("tiq-muted text-sm")
            with ui.row().classes("items-center gap-2 mt-1"):
                ui.badge(pay_status, color=_pay_color(pay_status))
                ui.label(pay_method + (f" · {b['payment_ref']}" if b.get("payment_ref") else "")).classes("tiq-muted text-xs")
            with ui.row().classes("gap-1 mt-1"):
                ui.button("Receipt", icon="receipt_long", on_click=lambda b=b: show_receipt_dialog(b)) \
                    .props("dense flat no-caps color=primary size=sm")
                for s in nxt.get(b["status"], []):
                    ui.button(s, on_click=lambda bid=b["booking_id"], s=s: change(bid, s)) \
                        .props(f"dense flat no-caps color={'red-4' if s == 'Cancelled' else 'cyan'} size=sm")


@ui.refreshable
async def alerts(ctx: Ctx) -> None:
    items = await run.io_bound(passenger.alerts_for, ctx.user["id"])
    if not items:
        ui.label("No alerts right now. Book a trip to get crowding and alternative-route alerts.").classes("tiq-muted text-sm")
    icons = {"bus_full": "warning", "high_crowding": "groups", "alternative": "alt_route", "service_delay": "schedule",
             "stop_notice": "info", "relief_dispatch": "add_road"}
    for i, a in enumerate(items):
        with ui.row().classes("tiq-card-flat p-3 w-full no-wrap items-start tiq-enter").style(f"animation-delay:{i * .05:.2f}s"):
            ui.icon(icons.get(a["kind"], "notifications")).classes("text-xl text-amber-700")
            with ui.column().classes("gap-0"):
                ui.label(a["message"]).classes("text-sm")
                ui.label(a.get("created_at") or a.get("data_label", "")).classes("tiq-muted text-xs")
    ui.button("Refresh", icon="refresh", on_click=alerts.refresh).props("flat dense no-caps color=primary")

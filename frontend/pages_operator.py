"""Operator portal: Crowd Radar, demand, smart allocation & dispatch, spacing, timetable, what-if lab, analytics."""
from __future__ import annotations

from datetime import date

from fastapi import Request
from nicegui import run, ui

from app.database.db import get_conn, iso, rows
from app.services import analytics, audit, demand, dispatch_service, network, passenger, simulation
from frontend.session import Ctx
from frontend.theme import (bar, card, chip, count_up, crowd_badge, echart_base, esc, load_color, section_title, shell,
                            stat)
from frontend.widgets import defer, map_view, route_select, show_route, stop_select

MAP_ID = "operator-map"
OPS = ("operator", "admin")
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


@ui.page("/operator", title="Operator · TRANSITIQ")
def operator_page(request: Request):
    ctx = Ctx(request)
    if (redirect := ctx.guard_page(*OPS)):
        return redirect
    with shell(ctx, "/operator"):
        with ui.row().classes("w-full items-end justify-between"):
            section_title("Network operations", "OPERATOR PORTAL")
            ui.label(network.now_local().strftime("%A %d %b · %H:%M IST")).classes("tiq-muted text-sm")
        with ui.tabs().props("dense align=left inline-label outside-arrows mobile-arrows no-caps").classes("w-full") as tabs:
            t = {k: ui.tab(k, icon=i) for k, i in [("Crowd Radar", "radar"), ("Demand", "trending_up"),
                                                   ("Allocation", "local_shipping"), ("Spacing", "straighten"),
                                                   ("Timetable", "event"), ("What-if Lab", "science"),
                                                   ("Analytics", "insights")]}
        def view_on_map(route_id: str) -> None:
            tabs.set_value(t["Crowd Radar"])
            show_route(MAP_ID, route_id)

        with ui.tab_panels(tabs, value=t["Crowd Radar"], animated=True).classes("w-full bg-transparent"):
            with ui.tab_panel(t["Crowd Radar"]).classes("p-0"):
                radar(ctx)
            with ui.tab_panel(t["Demand"]).classes("p-0"):
                demand_tab(ctx, view_on_map)
            with ui.tab_panel(t["Allocation"]).classes("p-0"):
                allocation(ctx, view_on_map)
            with ui.tab_panel(t["Spacing"]).classes("p-0"):
                spacing(ctx)
            with ui.tab_panel(t["Timetable"]).classes("p-0"):
                timetable(ctx)
            with ui.tab_panel(t["What-if Lab"]).classes("p-0"):
                lab(ctx)
            with ui.tab_panel(t["Analytics"]).classes("p-0"):
                analytics_tab(ctx)


# ----------------------------------------------------------------------------- Crowd Radar
def radar(ctx: Ctx) -> None:
    with ui.row().classes("w-full gap-6 items-start"):
        with ui.column().classes("flex-1 min-w-[300px] gap-2"):
            map_view(MAP_ID)
            ui.label("Stop colours: latest rider reports where available, otherwise estimated route load.") \
                .classes("tiq-muted text-xs")
        with ui.column().classes("w-full lg:w-[400px] gap-3"):
            defer(radar_list, ctx)


@ui.refreshable
async def radar_list(ctx: Ctx) -> None:
    with card("w-full"):
        section_title("Overcrowding alerts", label="ESTIMATED")
        skel = ui.element("div").classes("tiq-skeleton w-full h-40")
        data = await run.io_bound(passenger.crowd_overview)
        skel.delete()
        alerts = data["alerts"]
        ui.label(f"{sum(r['overcrowded'] for r in data['routes'])} of {len(data['routes'])} routes above the crowding "
                 f"threshold this hour · {len(data['stop_reports'])} stops with recent rider reports").classes("tiq-muted text-xs")
        if not alerts:
            ui.label("No route is above the crowding threshold right now.").classes("tiq-muted")
        for r in alerts[:12]:
            with ui.element("div").classes("w-full py-2 cursor-pointer").style("border-bottom:1px solid #dbe7f2") \
                    .on("click", lambda rid=r["route_id"]: show_route(MAP_ID, rid)):
                with ui.row().classes("w-full justify-between no-wrap"):
                    ui.label(r["name"]).classes("text-sm truncate")
                    ui.label(f"{r['load_factor']:.0%}" if r["load_factor"] is not None else "no bus").classes("tiq-mono text-sm")
                bar(min(100, (r["load_factor"] or 1.5) * 66), load_color(r["load_factor"]))
                ui.label(f"demand {r['demand']} · capacity {r['capacity']} · wait ≈ {r['avg_wait_mins']} min") \
                    .classes("tiq-muted text-xs")
        ui.button("Refresh", icon="refresh", on_click=radar_list.refresh).props("flat dense no-caps color=primary")
    with card("w-full"):
        section_title("Latest rider reports", label="USER-SUBMITTED")
        reps = demand.recent_reports(limit=8)
        idx = network.stop_index()
        if not reps:
            ui.label("No reports in the last 90 minutes.").classes("tiq-muted text-sm")
        for r in reps:
            with ui.row().classes("w-full justify-between items-center no-wrap"):
                ui.label(idx.get(r["stop_id"], {}).get("name", r["stop_id"])).classes("text-sm truncate")
                crowd_badge(r["crowd_level"])


# ----------------------------------------------------------------------------- Demand
def demand_tab(ctx: Ctx, view_on_map) -> None:
    with ui.row().classes("w-full gap-6 items-start"):
        with card("flex-1 min-w-[320px]"):
            section_title("Busiest routes this hour", label="ESTIMATED")
            ui.label("Estimated = 0.4 × historical (synthetic) + 0.6 × recent reports when available, plus class/event "
                     "uplift. Weights are configurable assumptions.").classes("tiq-muted text-xs")
            defer(demand_table, ctx)
        with card("w-full lg:w-[440px]"):
            section_title("Route profile & baseline")
            chart = ui.echart(_profile_option([])).classes("w-full h-64")
            info = ui.label("").classes("tiq-muted text-sm")
            base = ui.number("Operator baseline (passengers / hour)", min=0, max=100000, step=1, format="%d") \
                .props("outlined dense color=primary").classes("w-full")

            def pick(e) -> None:
                if not e.value:
                    return
                p = demand.predict_all()[e.value]
                prof = demand.predict_route_day(e.value)
                chart.options.update(_profile_option(prof))
                chart.update()
                info.set_text(f"Now: historical {p['historical']} · recent {p['recent_estimate'] or '—'} · uplift "
                              f"{p['calendar_uplift']} → estimate {p['estimated_demand']}"
                              + (" (operator override active)" if p["operator_override"] else ""))

            rsel = route_select("Route", on_change=pick)

            def save(clear: bool = False) -> None:
                user = ctx.check(*OPS)
                if not user or not rsel.value:
                    return
                val = None if clear or base.value in (None, "") else int(base.value)
                try:
                    dispatch_service.set_route_baseline(user, rsel.value, val)
                except (ValueError, LookupError) as exc:
                    ui.notify(str(exc), type="warning")
                    return
                ui.notify("Baseline cleared" if val is None else f"Baseline set to {val}", type="positive")
                pick(type("E", (), {"value": rsel.value}))
                demand_table.refresh()

            with ui.row().classes("gap-2"):
                ui.button("Set baseline", on_click=lambda: save()).classes("tiq-btn-primary").props("unelevated no-caps")
                ui.button("Clear override", on_click=lambda: save(True)).classes("tiq-btn-ghost").props("outline no-caps")
                ui.button("Show on map", icon="map", on_click=lambda: view_on_map(rsel.value) if rsel.value else ui.notify("Choose a route first.", type="warning")).classes("tiq-btn-ghost").props("outline no-caps")


def _profile_option(prof: list[dict]) -> dict:
    o = echart_base()
    o.update({"xAxis": {"type": "category", "data": [f"{p['hour']:02d}" for p in prof]},
              "yAxis": {"type": "value", "splitLine": {"lineStyle": {"color": "#e2ecf5"}}},
              "series": [{"name": "Historical demand (synthetic)", "type": "bar", "itemStyle": {"color": "#0d9488", "borderRadius": 4},
                          "data": [p["historical"] for p in prof]},
                         {"name": "Seat capacity", "type": "line", "step": "middle", "itemStyle": {"color": "#d97706"},
                          "data": [p["capacity"] for p in prof]}]})
    return o


@ui.refreshable
async def demand_table(ctx: Ctx) -> None:
    preds = await run.io_bound(demand.predict_all)
    caps = demand.route_capacities()
    rmap = network.route_map()
    top = sorted(preds.values(), key=lambda p: -p["estimated_demand"])[:25]
    ui.table(columns=[
        {"name": "route", "label": "Route", "field": "route", "align": "left"},
        {"name": "hist", "label": "Historical", "field": "hist"},
        {"name": "recent", "label": "Recent", "field": "recent"},
        {"name": "uplift", "label": "Uplift", "field": "uplift"},
        {"name": "est", "label": "Estimate", "field": "est", "sortable": True},
        {"name": "cap", "label": "Capacity", "field": "cap"},
    ], rows=[{"route": f"{rmap[p['route_id']]['short_name']} {rmap[p['route_id']]['long_name'][:34]}", "hist": p["historical"],
              "recent": p["recent_estimate"] if p["recent_estimate"] is not None else "—", "uplift": p["calendar_uplift"],
              "est": p["estimated_demand"], "cap": caps.get(p["route_id"], 0)} for p in top],
        row_key="route").props("dense flat").classes("w-full")


# ----------------------------------------------------------------------------- Allocation
def allocation(ctx: Ctx, view_on_map) -> None:
    with ui.row().classes("w-full gap-6 items-start"):
        with ui.column().classes("flex-1 min-w-[320px] gap-4"):
            defer(bookings_view, ctx, view_on_map)
            defer(recs_view, ctx, view_on_map)
        with ui.column().classes("w-full lg:w-[420px] gap-4"):
            optimize_view(ctx)
            fleet_view(ctx)


@ui.refreshable
async def bookings_view(ctx: Ctx, view_on_map) -> None:
    with card("w-full"):
        section_title("Passenger bookings", "ALLOCATION QUEUE", "USER-SUBMITTED")
        skel = ui.element("div").classes("tiq-skeleton w-full h-24")
        items = await run.io_bound(dispatch_service.active_bookings)
        free = await run.io_bound(dispatch_service.available_buses)
        skel.delete()
        ui.label(f"{len(items)} active booking(s) · {len(free)} free bus(es) ready to allocate.").classes("tiq-muted text-xs")
        if not items:
            ui.label("No active passenger bookings right now.").classes("tiq-muted mt-2 text-sm")
        for i, b in enumerate(items):
            with ui.element("div").classes("tiq-card-flat p-3 w-full mt-2 tiq-enter").style(f"animation-delay:{i * .04:.2f}s"):
                with ui.row().classes("w-full justify-between items-center no-wrap"):
                    ui.label(f"{b['booking_id']} · route {b['short_name']}").classes("font-semibold")
                    ui.badge(b["status"], color="primary")
                ui.label(f"{b['passenger_name']} ({b['passenger_email']})").classes("tiq-muted text-xs")
                ui.label(f"{b['origin_name']} → {b['destination_name']} · ₹{b['fare_paid']:.0f}").classes("text-sm")
                pay_status = b.get("payment_status") or "Pay on boarding"
                pay_method = b.get("payment_method") or "Pay on boarding"
                pay_color = "green-6" if pay_status == "Demo Paid" else "amber-8"
                with ui.row().classes("items-center gap-2 mt-1"):
                    ui.badge(pay_status, color=pay_color)
                    ui.label(pay_method + (f" · {b['payment_ref']}" if b.get("payment_ref") else "")).classes("tiq-muted text-xs")
                lf_txt = f"{b['load_factor']:.0%}" if b["load_factor"] is not None else "—"
                ui.label(f"Currently {b['buses']} bus(es) assigned · est. load {lf_txt}").classes("tiq-muted text-xs")
                with ui.row().classes("gap-2 mt-2"):
                    ui.button("Allocate bus", icon="directions_bus",
                              on_click=lambda b=b: open_allocate_dialog(ctx, b["route_id"], f"{b['short_name']} ({b['booking_id']})")) \
                        .classes("tiq-btn-primary").props("unelevated no-caps size=sm")
                    ui.button("Show route", on_click=lambda rid=b["route_id"]: view_on_map(rid)) \
                        .classes("tiq-btn-ghost").props("outline no-caps size=sm")
        ui.button("Refresh", icon="refresh", on_click=bookings_view.refresh).props("flat dense no-caps color=primary")


def open_allocate_dialog(ctx: Ctx, route_id: str, label: str) -> None:
    free = dispatch_service.available_buses()
    with get_conn() as conn:
        relief = rows(conn, "SELECT b.bus_id, b.assigned_route_id, r.short_name FROM buses b "
                            "LEFT JOIN routes r ON r.route_id=b.assigned_route_id "
                            "WHERE b.status='ReliefDispatch' ORDER BY b.bus_id")
    with ui.dialog() as dlg, card("min-w-[340px] max-w-[440px]"):
        ui.label("Allocate a bus").classes("tiq-section-title")
        ui.label(f"Route: {label}").classes("text-sm")
        if not free:
            ui.html('<div class="tiq-alert error mt-2">No buses are currently <b>Available</b> in the reserve pool. '
                    'Release a relief bus below (or run <b>Fleet rebalancing</b>) to free one up.</div>',
                    sanitize=False).classes("w-full")
            if relief:
                r_opts = {r["bus_id"]: f"{r['bus_id']} (currently on {r['short_name'] or r['assigned_route_id']})" for r in relief}
                rsel = ui.select(r_opts, value=relief[0]["bus_id"], label="Release relief bus") \
                    .props("outlined dense color=primary").classes("w-full mt-2")

                async def release_and_allocate() -> None:
                    user = ctx.check(*OPS, recent=True, next_url="/operator")
                    if not user:
                        dlg.close()
                        return
                    if not rsel.value:
                        ui.notify("Choose a relief bus first.", type="warning")
                        return
                    try:
                        await run.io_bound(dispatch_service.release_bus, user, rsel.value)
                        res = await run.io_bound(dispatch_service.manual_assign_bus, user, route_id, rsel.value)
                    except (LookupError, ValueError) as exc:
                        ui.notify(str(exc), type="warning")
                        return
                    ui.notify(f"{res['dispatched']} reassigned to {label}. "
                              f"{res['passengers_alerted']} passenger(s) with bookings alerted.", type="positive")
                    dlg.close()
                    bookings_view.refresh()
                    recs_view.refresh()
                    fleet_view.refresh()

                with ui.row().classes("justify-end w-full gap-2 mt-3"):
                    ui.button("Cancel", on_click=dlg.close).props("flat no-caps")
                    ui.button("Release & allocate", icon="swap_horiz", on_click=release_and_allocate) \
                        .classes("tiq-btn-primary").props("unelevated no-caps")
            else:
                with ui.row().classes("justify-end w-full mt-2"):
                    ui.button("Close", on_click=dlg.close).props("flat no-caps")
            dlg.open()
            return
        opts = {b["bus_id"]: f"{b['bus_id']} ({b['capacity']} seats · {b.get('depot') or 'reserve'})" for b in free}
        bsel = ui.select(opts, value=free[0]["bus_id"], label="Available bus").props("outlined dense color=primary").classes("w-full mt-2")
        ui.label("Assigns this bus as a relief dispatch and notifies passengers with bookings on the route.") \
            .classes("tiq-muted text-xs")

        async def go() -> None:
            user = ctx.check(*OPS, recent=True, next_url="/operator")
            if not user:
                dlg.close()
                return
            if not bsel.value:
                ui.notify("Choose a bus first.", type="warning")
                return
            try:
                res = await run.io_bound(dispatch_service.manual_assign_bus, user, route_id, bsel.value)
            except (LookupError, ValueError) as exc:
                ui.notify(str(exc), type="warning")
            else:
                ui.notify(f"{res['dispatched']} allocated to route {label}. "
                          f"{res['passengers_alerted']} passenger(s) with bookings alerted.", type="positive")
            dlg.close()
            bookings_view.refresh()
            recs_view.refresh()
            fleet_view.refresh()

        with ui.row().classes("justify-end w-full gap-2 mt-2"):
            ui.button("Cancel", on_click=dlg.close).props("flat no-caps")
            ui.button("Allocate", on_click=go).classes("tiq-btn-primary").props("unelevated no-caps")
    dlg.open()


@ui.refreshable
async def recs_view(ctx: Ctx, view_on_map) -> None:
    with card("w-full"):
        section_title("Relief trip recommendations", "DISPATCH ENGINE", "ESTIMATED")
        skel = ui.element("div").classes("tiq-skeleton w-full h-32")
        r = await run.io_bound(dispatch_service.recommendations)
        skel.delete()
        ui.label(f"Crowding threshold {r['thresholds']['crowding']:.0%} · free buses: {len(r['free_buses'])}. "
                 "Recommended only when net gain > 0. Nothing is dispatched without your approval.").classes("tiq-muted text-xs")
        if not r["recommendations"]:
            ui.label("No profitable relief trip right now.").classes("tiq-muted mt-2")
        for i, rec in enumerate(r["recommendations"]):
            with ui.element("div").classes("tiq-card-flat p-4 w-full mt-2 tiq-enter").style(f"animation-delay:{i * .05:.2f}s"):
                with ui.row().classes("w-full justify-between items-center"):
                    ui.label(rec["route_name"]).classes("font-semibold")
                    ui.label(f"net gain ₹{rec['net_gain']:,.0f}").classes("tiq-mono text-emerald-700")
                ui.label(f"Send {rec['bus_id']} (start: {rec.get('first_stop') or '—'}) · +{rec['extra_passengers_served']} "
                         f"passengers · wait {rec['current_wait_mins']:.1f} → {rec['new_wait_mins']:.1f} min "
                         f"(saves {rec['wait_time_saved_mins']} min)").classes("tiq-muted text-sm")
                ui.label(f"benefit ₹{rec['total_benefit']:,.0f} − trip cost ₹{rec['trip_cost']:,.0f}").classes("tiq-muted text-xs")
                with ui.row().classes("gap-2 mt-2"):
                    ui.button("Approve dispatch", icon="check",
                              on_click=lambda rec=rec: confirm_dispatch(ctx, rec)).classes("tiq-btn-primary").props("unelevated no-caps")
                    ui.button("Show route", on_click=lambda rid=rec["route_id"]: view_on_map(rid)) \
                        .classes("tiq-btn-ghost").props("outline no-caps")
        if r["fleet_shortages"]:
            ui.label(f"Fleet shortage on {len(r['fleet_shortages'])} overcrowded route(s): no free bus available.") \
                .classes("text-amber-700 text-sm mt-3")
            for s in r["fleet_shortages"][:6]:
                ui.label(f"• {s['route_name']}").classes("tiq-muted text-xs")
        ui.button("Refresh", icon="refresh", on_click=recs_view.refresh).props("flat dense no-caps color=primary")


def confirm_dispatch(ctx: Ctx, rec: dict) -> None:
    with ui.dialog() as dlg, card("min-w-[320px]"):
        ui.label("Approve relief dispatch?").classes("tiq-section-title")
        ui.label(f"{rec['bus_id']} → {rec['route_name']}").classes("text-sm")
        ui.label("The server recomputes this recommendation before dispatch; riders with bookings on the route are alerted.") \
            .classes("tiq-muted text-xs")

        async def go() -> None:
            user = ctx.check(*OPS, recent=True, next_url="/operator")
            if not user:
                dlg.close()
                return
            try:
                res = await run.io_bound(dispatch_service.approve, user, rec["route_id"], rec["bus_id"])
            except (LookupError, ValueError, PermissionError) as exc:
                ui.notify(str(exc), type="warning")
            else:
                ui.notify(f"{res['dispatched']} dispatched. New expected wait ≈ {res['new_wait_mins']} min; "
                          "alert posted to all passengers" + (f" ({res['passengers_alerted']} with bookings notified directly)."
                                                          if res['passengers_alerted'] else "."), type="positive")
            dlg.close()
            bookings_view.refresh()
            recs_view.refresh()
            fleet_view.refresh()

        with ui.row().classes("justify-end w-full gap-2 mt-2"):
            ui.button("Cancel", on_click=dlg.close).props("flat no-caps")
            ui.button("Approve", on_click=go).classes("tiq-btn-primary").props("unelevated no-caps")
    dlg.open()


def optimize_view(ctx: Ctx) -> None:
    with card("w-full"):
        section_title("Fleet rebalancing")
        ui.label("Releases buses from under-used routes (keeping ≥1 bus and staying under the crowding threshold), "
                 "then allocates free buses to the highest-load routes.").classes("tiq-muted text-xs")
        out = ui.column().classes("w-full gap-1")

        async def go(apply: bool) -> None:
            user = ctx.check(*OPS, recent=apply, next_url="/operator")
            if not user:
                return
            res = await run.io_bound(dispatch_service.optimize, user, apply)
            out.clear()
            with out:
                ui.label(("Applied: " if apply else "Preview: ") + f"{len(res['released'])} released, "
                         f"{len(res['allocated'])} allocated").classes("font-semibold text-sm")
                rmap = network.route_map()
                for a in res["allocated"][:8]:
                    ui.label(f"→ {a['bus_id']} to {rmap[a['to_route']]['short_name']}").classes("tiq-muted text-xs")
                for r in res["released"][:8]:
                    ui.label(f"← {r['bus_id']} from {rmap[r['from_route']]['short_name']}").classes("tiq-muted text-xs")
            if apply:
                bookings_view.refresh()
                fleet_view.refresh()
                recs_view.refresh()

        with ui.row().classes("gap-2"):
            ui.button("Preview", on_click=lambda: go(False)).classes("tiq-btn-ghost").props("outline no-caps")
            ui.button("Apply", on_click=lambda: go(True)).classes("tiq-btn-primary").props("unelevated no-caps")


@ui.refreshable
def fleet_view(ctx: Ctx | None = None) -> None:
    with card("w-full"):
        section_title("Fleet status", label="SYNTHETIC")
        with get_conn() as conn:
            counts = rows(conn, "SELECT status, COUNT(*) n FROM buses GROUP BY status")
            relief = rows(conn, "SELECT b.bus_id, b.assigned_route_id, r.short_name FROM buses b "
                                "LEFT JOIN routes r ON r.route_id=b.assigned_route_id "
                                "WHERE b.status='ReliefDispatch' ORDER BY b.bus_id")
        total = sum(c["n"] for c in counts) or 1
        colors = {"Assigned": "#0d9488", "ReliefDispatch": "#d97706", "Available": "#0284c7", "Maintenance": "#a78bfa",
                  "Retired": "#64748b"}
        for c in counts:
            with ui.row().classes("w-full justify-between"):
                ui.label(c["status"]).classes("text-sm")
                ui.label(str(c["n"])).classes("tiq-mono text-sm")
            bar(c["n"] / total * 100, colors.get(c["status"], "#0284c7"))
        if relief:
            ui.label("On relief duty (release to make a bus available):").classes("tiq-muted text-xs mt-2")

            def do_release(bid: str) -> None:
                if not ctx:
                    return
                user = ctx.check(*OPS, recent=True, next_url="/operator")
                if not user:
                    return
                try:
                    dispatch_service.release_bus(user, bid)
                except (LookupError, ValueError) as exc:
                    ui.notify(str(exc), type="warning")
                    return
                ui.notify(f"{bid} released back to Available pool.", type="positive")
                bookings_view.refresh()
                recs_view.refresh()
                fleet_view.refresh()

            for r in relief[:10]:
                with ui.row().classes("w-full items-center justify-between no-wrap"):
                    ui.label(f"{r['bus_id']} → {r['short_name'] or r['assigned_route_id']}").classes("tiq-muted text-xs")
                    ui.button("Release", on_click=lambda bid=r["bus_id"]: do_release(bid)) \
                        .props("flat dense no-caps color=primary size=xs")


# ----------------------------------------------------------------------------- Spacing
def spacing(ctx: Ctx) -> None:
    with card("w-full"):
        section_title("Bus Spacing Monitor", label="REAL GTFS")
        ui.label("Gaps between consecutive scheduled departures today. Bunching = gap ≤ 35% of the average; "
                 "long gap = ≥ 1.8× the average.").classes("tiq-muted text-xs")
        chart = ui.echart(_gap_option([])).classes("w-full h-72")
        out = ui.column().classes("w-full gap-1")

        def pick(e) -> None:
            if not e.value or not ctx.check(*OPS):
                return
            h = analytics.headway_monitor(e.value)
            chart.options.update(_gap_option(h["gaps"]))
            chart.update()
            out.clear()
            with out:
                ui.label(f"{h['departures']} departures today · average gap {h.get('mean_gap_mins', '—')} min") \
                    .classes("font-semibold text-sm")
                for i in h["issues"][:10]:
                    ui.label(f"{'⚠ Bunching' if i['type'] == 'bunching' else '⏳ Long gap'} {i['after']}–{i['before']}: "
                             f"{i['detail']}").classes("text-sm " + ("text-orange-700" if i["type"] == "bunching" else "text-amber-700"))
                if h["recommendation"]:
                    ui.html(f'<div class="tiq-alert info">{esc(h["recommendation"])}</div>', sanitize=False).classes("w-full mt-2")

        route_select("Route", on_change=pick)


def _gap_option(gaps: list[dict]) -> dict:
    o = echart_base()
    mean = sum(g["gap_mins"] for g in gaps) / len(gaps) if gaps else 0
    o.update({"xAxis": {"type": "category", "data": [g["after"] for g in gaps]},
              "yAxis": {"type": "value", "name": "min", "splitLine": {"lineStyle": {"color": "#e2ecf5"}}},
              "series": [{"type": "bar", "name": "Gap to next departure",
                          "data": [{"value": round(g["gap_mins"], 1), "itemStyle": {
                              "color": "#f97316" if g["gap_mins"] <= max(2, .35 * mean) else
                              "#d97706" if g["gap_mins"] >= 1.8 * mean and g["gap_mins"] >= 20 else "#0d9488",
                              "borderRadius": 3}} for g in gaps],
                          "markLine": {"data": [{"yAxis": round(mean, 1), "name": "average"}], "lineStyle": {"color": "#0284c7"}}}]})
    return o


# ----------------------------------------------------------------------------- Timetable intelligence
def timetable(ctx: Ctx) -> None:
    with ui.row().classes("w-full gap-6 items-start"):
        with card("flex-1 min-w-[300px]"):
            section_title("Class schedules")
            ui.label("Students are assumed to travel in the hour before class starts and when it ends.").classes("tiq-muted text-xs")
            inst = ui.input("Institution").props("outlined dense color=primary maxlength=120").classes("w-full")
            stop = stop_select("Nearest bus stop")
            day = ui.select({i: d for i, d in enumerate(DAYS)}, value=0, label="Day").props("outlined dense color=primary").classes("w-full")
            with ui.row().classes("w-full no-wrap gap-2"):
                st = ui.input("Start (HH:MM)", value="09:00").props("outlined dense color=primary").classes("flex-1")
                en = ui.input("End (HH:MM)", value="16:00").props("outlined dense color=primary").classes("flex-1")
            n = ui.number("Expected students", min=1, max=20000, value=300, format="%d").props("outlined dense color=primary").classes("w-full")

            def add_class() -> None:
                user = ctx.check(*OPS)
                if not user:
                    return
                from app.schemas.api import ClassScheduleIn
                try:
                    body = ClassScheduleIn(institution=inst.value or "", stop_id=stop.value or "", day_of_week=day.value,
                                           start_time=st.value, end_time=en.value, expected_students=int(n.value or 0))
                    if body.end_time <= body.start_time:
                        raise ValueError("End time must be after start time")
                except Exception as exc:  # pydantic ValidationError or ValueError
                    ui.notify(f"Check the form: {str(exc).splitlines()[0]}", type="warning")
                    return
                with get_conn() as conn:
                    conn.execute("INSERT INTO class_schedules (institution, stop_id, day_of_week, start_time, end_time, "
                                 "expected_students, created_by, created_at) VALUES (?,?,?,?,?,?,?,?)",
                                 (body.institution, body.stop_id, body.day_of_week, body.start_time, body.end_time,
                                  body.expected_students, user["id"], iso()))
                audit.log(user, "class_schedule.create", body.stop_id, body.model_dump())
                ui.notify("Class schedule added — demand forecast updated.", type="positive")
                tt_lists.refresh()

            ui.button("Add class schedule", on_click=add_class).classes("tiq-btn-primary w-full").props("unelevated no-caps")
        with card("flex-1 min-w-[300px]"):
            section_title("Special events")
            ui.label("40% of attendees are assumed to use the bus, arriving the hour before and leaving at the end.") \
                .classes("tiq-muted text-xs")
            name = ui.input("Event name").props("outlined dense color=primary maxlength=120").classes("w-full")
            estop = stop_select("Nearest bus stop")
            edate = ui.input("Date (YYYY-MM-DD)", value=date.today().isoformat()).props("outlined dense color=primary").classes("w-full")
            with ui.row().classes("w-full no-wrap gap-2"):
                es = ui.input("Start", value="18:00").props("outlined dense color=primary").classes("flex-1")
                ee = ui.input("End", value="21:00").props("outlined dense color=primary").classes("flex-1")
            att = ui.number("Expected attendance", min=1, max=200000, value=2000, format="%d").props("outlined dense color=primary").classes("w-full")

            def add_event() -> None:
                user = ctx.check(*OPS)
                if not user:
                    return
                from app.schemas.api import EventIn
                try:
                    body = EventIn(name=name.value or "", stop_id=estop.value or "", event_date=edate.value,
                                   start_time=es.value, end_time=ee.value, expected_attendance=int(att.value or 0))
                    date.fromisoformat(body.event_date)
                    if body.end_time <= body.start_time:
                        raise ValueError("End time must be after start time")
                except Exception as exc:
                    ui.notify(f"Check the form: {str(exc).splitlines()[0]}", type="warning")
                    return
                with get_conn() as conn:
                    conn.execute("INSERT INTO special_events (name, stop_id, event_date, start_time, end_time, "
                                 "expected_attendance, created_by, created_at) VALUES (?,?,?,?,?,?,?,?)",
                                 (body.name, body.stop_id, body.event_date, body.start_time, body.end_time,
                                  body.expected_attendance, user["id"], iso()))
                audit.log(user, "event.create", body.stop_id, body.model_dump())
                ui.notify("Event added — demand forecast updated.", type="positive")
                tt_lists.refresh()

            ui.button("Add event", on_click=add_event).classes("tiq-btn-primary w-full").props("unelevated no-caps")
    tt_lists()
    alert_form(ctx)


@ui.refreshable
def tt_lists() -> None:
    with get_conn() as conn:
        classes = rows(conn, "SELECT c.*, s.name stop_name FROM class_schedules c JOIN stops s USING(stop_id) ORDER BY c.id DESC LIMIT 20")
        events = rows(conn, "SELECT e.*, s.name stop_name FROM special_events e JOIN stops s USING(stop_id) ORDER BY e.event_date DESC LIMIT 20")
    with card("w-full"):
        section_title("Scheduled demand drivers")
        if not classes and not events:
            ui.label("None yet.").classes("tiq-muted text-sm")
        for c in classes:
            ui.label(f"📚 {c['institution']} · {DAYS[c['day_of_week']]} {c['start_time']}–{c['end_time']} · "
                     f"{c['expected_students']} students @ {c['stop_name']}").classes("text-sm")
        for e in events:
            ui.label(f"🎟 {e['name']} · {e['event_date']} {e['start_time']}–{e['end_time']} · "
                     f"{e['expected_attendance']} attendees @ {e['stop_name']}").classes("text-sm")


def alert_form(ctx: Ctx) -> None:
    with card("w-full"):
        section_title("Passenger notice")
        ui.label("Broadcast a service delay or stop notice to all passengers.").classes("tiq-muted text-xs")
        kind = ui.toggle({"service_delay": "Service delay", "stop_notice": "Stop notice"}, value="service_delay") \
            .props("no-caps color=blue-grey-1 text-color=dark toggle-color=primary")
        msg = ui.input("Message").props("outlined dense color=primary maxlength=300 counter").classes("w-full")

        def send() -> None:
            user = ctx.check(*OPS)
            if not user:
                return
            try:
                passenger.broadcast_alert(kind.value, msg.value or "", None, None)
            except ValueError as exc:
                ui.notify(str(exc), type="warning")
                return
            audit.log(user, "alert.broadcast", None, {"kind": kind.value})
            ui.notify("Notice sent to passengers.", type="positive")
            msg.set_value("")

        ui.button("Send notice", icon="campaign", on_click=send).classes("tiq-btn-primary").props("unelevated no-caps")


# ----------------------------------------------------------------------------- What-if lab
METRICS = [("avg_wait_mins", "Avg wait (min)", 2, True), ("passengers_served", "Passengers served", 0, False),
           ("unserved_passengers", "Unserved", 0, True), ("overcrowded_routes", "Overcrowded routes", 0, True),
           ("occupancy_pct", "Occupancy %", 1, None), ("fleet_utilisation_pct", "Seat utilisation %", 1, False),
           ("operating_cost_inr", "Operating cost ₹/h", 0, True), ("buses_in_service", "Buses", 0, None)]


def lab(ctx: Ctx) -> None:
    with ui.row().classes("w-full gap-6 items-start"):
        with card("w-full lg:w-[380px]"):
            section_title("Scenario", "WHAT-IF SIMULATION LAB", "SIMULATED")
            routes = ui.select(_route_opts(), multiple=True, label="Routes (empty = whole network)", with_input=True) \
                .props("outlined dense use-chips color=primary").classes("w-full")
            ui.label("Passenger demand ×").classes("text-sm mt-2")
            dm = ui.slider(min=0.5, max=2.5, step=0.05, value=1.0).props("label-always color=primary")
            ui.label("Extra buses per route").classes("text-sm mt-2")
            eb = ui.slider(min=-3, max=5, step=1, value=0).props("label-always color=primary markers")
            ui.label("Bus capacity").classes("text-sm mt-2")
            cap = ui.slider(min=30, max=120, step=5, value=60).props("label-always color=primary")
            use_int = ui.switch("Set departure interval instead of fleet").props("color=primary")
            ui.label("Departure interval (min)").classes("text-sm").bind_visibility_from(use_int, "value")
            iv = ui.slider(min=5, max=60, step=1, value=15).props("label-always color=primary").bind_visibility_from(use_int, "value")

            async def go() -> None:
                user = ctx.check(*OPS)
                if not user:
                    return
                sc = simulation.Scenario(float(dm.value), int(eb.value), int(cap.value),
                                         float(iv.value) if use_int.value else None, tuple(routes.value or ()))
                try:
                    res = await run.io_bound(simulation.run, sc, user)
                except ValueError as exc:
                    ui.notify(str(exc), type="warning")
                    return
                render_result(res)

            ui.button("Run simulation", icon="play_arrow", on_click=go).classes("tiq-btn-primary w-full mt-3").props("unelevated no-caps")
        result_box = ui.column().classes("flex-1 min-w-[320px] gap-4")
        with result_box:
            with card("w-full"):
                ui.label("Set a scenario and run it to compare against the current plan.").classes("tiq-muted")

        def render_result(res: dict) -> None:
            b, p = res["baseline"], res["proposed"]
            result_box.clear()
            with result_box:
                with card("w-full"):
                    section_title("Before vs after", label="SIMULATED")
                    with ui.element("div").classes("grid w-full gap-3 mt-2").style("grid-template-columns:repeat(auto-fill,minmax(190px,1fr))"):
                        for key, label, dec, lower_better in METRICS:
                            d = p[key] - b[key]
                            good = None if lower_better is None or d == 0 else ((d < 0) == lower_better)
                            color = "#64748b" if good is None else "#059669" if good else "#dc2626"
                            with ui.element("div").classes("tiq-card-flat p-3 tiq-enter"):
                                ui.label(label).classes("tiq-muted text-xs")
                                ui.label(f"{b[key]:,.{dec}f} → {p[key]:,.{dec}f}").classes("tiq-mono text-base")
                                ui.label(f"{'+' if d > 0 else ''}{d:,.{dec}f}").classes("tiq-mono text-sm").style(f"color:{color}")
                    ui.label("Green/red only reflects what this simulation calculated, using the dispatch engine's wait-time "
                             "formula and a queue model.").classes("tiq-muted text-xs mt-2")
                with card("w-full"):
                    o = echart_base()
                    keys = [("passengers_served", "Served"), ("unserved_passengers", "Unserved"), ("seat_capacity", "Seats")]
                    o.update({"xAxis": {"type": "category", "data": [k[1] for k in keys]},
                              "yAxis": {"type": "value", "splitLine": {"lineStyle": {"color": "#e2ecf5"}}},
                              "series": [{"name": "Current", "type": "bar", "data": [b[k] for k, _ in keys], "itemStyle": {"color": "#475569", "borderRadius": 4}},
                                         {"name": "Scenario", "type": "bar", "data": [p[k] for k, _ in keys], "itemStyle": {"color": "#0284c7", "borderRadius": 4}}]})
                    ui.echart(o).classes("w-full h-72")


def _route_opts() -> dict[str, str]:
    return {r["route_id"]: f"{r['short_name']}" for r in network.all_routes() if r["trip_count"]}


# ----------------------------------------------------------------------------- Analytics
def analytics_tab(ctx: Ctx) -> None:
    defer(analytics_view, ctx)


@ui.refreshable
async def analytics_view(ctx: Ctx) -> None:
    skel = ui.element("div").classes("tiq-skeleton w-full h-32")
    s = await run.io_bound(analytics.summary)
    hourly = await run.io_bound(analytics.hourly_profile)
    top = await run.io_bound(analytics.top_routes, 10)
    skel.delete()
    with ui.row().classes("w-full items-center justify-between"):
        ui.label(f"Current service hour: {s['hour']}").classes("tiq-muted text-sm")
        chip("ESTIMATED")
    with ui.row().classes("w-full gap-4"):
        stat("Passenger demand", s["total_demand"], sub="this hour", icon="groups", delay=0)
        stat("Passengers served", s["passengers_served"], icon="how_to_reg", delay=.04)
        stat("Unserved", s["unserved_passengers"], icon="person_off", delay=.08)
        stat("Avg wait", s["avg_wait_mins"], " min", icon="schedule", decimals=1, delay=.12)
    with ui.row().classes("w-full gap-4"):
        stat("Overcrowded routes", s["overcrowded_routes"], sub=f"of {s['routes']}", icon="warning", delay=.16)
        stat("Seat utilisation", s["fleet_utilisation_pct"], "%", icon="event_seat", decimals=1, delay=.2)
        stat("Demand satisfaction", s["demand_satisfaction_pct"], "%", icon="verified", decimals=1, delay=.24)
        stat("Operating cost", s["operating_cost_inr"], sub="₹ per hour (assumed)", icon="payments", delay=.28)
    count_up()
    with ui.row().classes("w-full gap-6 items-start"):
        with card("flex-1 min-w-[320px]"):
            section_title("Demand vs seat capacity today", label="SYNTHETIC")
            o = echart_base()
            o.update({"xAxis": {"type": "category", "data": [h["hour"] for h in hourly]},
                      "yAxis": [{"type": "value", "splitLine": {"lineStyle": {"color": "#e2ecf5"}}},
                                {"type": "value", "name": "trips", "splitLine": {"show": False}}],
                      "series": [{"name": "Demand", "type": "line", "smooth": True, "areaStyle": {"opacity": .15},
                                  "itemStyle": {"color": "#0284c7"}, "data": [h["demand"] for h in hourly]},
                                 {"name": "Seat capacity", "type": "line", "itemStyle": {"color": "#d97706"},
                                  "lineStyle": {"type": "dashed"}, "data": [h["seat_capacity"] for h in hourly]},
                                 {"name": "Scheduled trips (GTFS)", "type": "bar", "yAxisIndex": 1,
                                  "itemStyle": {"color": "rgba(20,184,166,.35)"}, "data": [h["scheduled_trips"] for h in hourly]}]})
            ui.echart(o).classes("w-full h-80")
        with card("w-full lg:w-[420px]"):
            section_title("Highest-load routes")
            for r in top:
                with ui.row().classes("w-full justify-between no-wrap"):
                    ui.label(r["name"]).classes("text-sm truncate")
                    ui.label(f"{r['load_factor']:.0%}" if r["load_factor"] is not None else "—").classes("tiq-mono text-sm")
                bar(min(100, (r["load_factor"] or 0) * 66), load_color(r["load_factor"]))
            ui.label(f"Fleet in service: {s['fleet_in_service_pct']}% · relief dispatches: {s['relief_dispatches']} · "
                     f"riders queued after missing a bus: {s['queued_missed_passengers']} · reports (24h): {s['reports_24h']}") \
                .classes("tiq-muted text-xs mt-2")
    ui.button("Refresh", icon="refresh", on_click=analytics_view.refresh).props("flat dense no-caps color=primary")

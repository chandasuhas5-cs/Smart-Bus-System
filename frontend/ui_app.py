"""TRANSITIQ frontend (Snowpak-inspired crisp daylight layout), mounted on the FastAPI app."""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Request
from nicegui import app as ng_app
from nicegui import ui

from app.core.config import settings
from frontend import pages_admin, pages_auth, pages_operator, pages_passenger  # noqa: F401  (register pages)
from frontend.session import Ctx
from frontend.theme import card, chip, esc, shell
from frontend.widgets import map_view, show_route, stop_select

STATIC = Path(__file__).with_name("static")
HERO_MAP_ID = "hero-map"


@ui.page("/", title="TRANSITIQ — Smart Transit for Twin Cities")
def landing(request: Request):
    from app.database.db import get_conn, one, rows
    from app.services import network
    ctx = Ctx(request)
    with get_conn() as conn:
        counts = one(conn, "SELECT (SELECT COUNT(*) FROM stops) stops, (SELECT COUNT(*) FROM routes) routes, "
                           "(SELECT COUNT(*) FROM trips) trips, (SELECT COUNT(*) FROM route_shapes) pts, "
                           "(SELECT COUNT(*) FROM demand_reports) reports")
        fares = {r["route_id"]: r["ticket_fare"] for r in rows(conn, "SELECT route_id, ticket_fare FROM route_operations")}
    trips_today = sum(network.trips_per_hour(network.service_day()).values())
    top_routes = sorted((r for r in network.all_routes() if r["trip_count"] > 0),
                        key=lambda r: -r["trip_count"])[:5]

    with shell(ctx, "/", full_bleed=True):
        # ------------------------------------------------------------ Announcement ribbon
        ui.html('<div class="tiq-ribbon">Hubballi–Dharwad Twin Cities &nbsp;·&nbsp; '
                'Real HDBRTS GTFS Network &nbsp;·&nbsp; Predict Demand, Prevent Crowding, Book with Demo Checkout</div>',
                sanitize=False).classes("w-full")

        # ------------------------------------------------------------ Full-bleed atmospheric Hero
        with ui.element("section").classes("tiq-hero-band"):
            with ui.element("div").classes("tiq-hero-inner"):
                # Left editorial headline & trust strip
                with ui.element("div").classes("tiq-hero-copy tiq-enter"):
                    ui.html('<span class="tiq-hero-eyebrow">'
                            '<span class="tiq-live-dot"></span> Hubballi–Dharwad · Live Timetable</span>',
                            sanitize=False)
                    ui.html('<h1 class="tiq-hero-title">Smart Transit<br><span>Twin Cities</span><br>Simplified</h1>',
                            sanitize=False)
                    ui.label("Real HDBRTS bus routes paired with rider crowd reports, explainable demand forecasts, "
                             "and operator-approved relief buses — all in one bright workspace.") \
                        .classes("tiq-hero-sub")
                    ui.html(f'<div class="tiq-trust-strip">'
                            f'<span class="tiq-trust-pill">★ REAL GTFS</span>'
                            f'<span><b>{counts["stops"]:,}</b> stops</span>'
                            f'<span>·</span><span><b>{counts["routes"]:,}</b> routes</span>'
                            f'<span>·</span><span><b>{trips_today:,}</b> trips today</span></div>',
                            sanitize=False)

                # Right floating white trip planner card (signature Snowpak card)
                with ui.element("div").classes("tiq-planner-card tiq-enter").style("animation-delay:.08s"):
                    ui.label("Plan Your Ride Today!").classes("text-lg font-extrabold text-center w-full") \
                        .style("color:#0f172a;letter-spacing:-0.02em")
                    active_tab = {"mode": "route"}
                    tab_buttons: dict[str, ui.html] = {}
                    tabs_meta = [
                        ("route", "alt_route", "Routes"),
                        ("crowd", "groups", "Crowding"),
                        ("pulse", "schedule", "Arrivals"),
                        ("book", "confirmation_number", "Book"),
                    ]

                    def go_passenger(_=None) -> None:
                        ui.navigate.to("/passenger" if ctx.has("passenger") else "/login")

                    with ui.element("div").classes("tiq-icon-tabs"):
                        for key, icon, lbl in tabs_meta:
                            el = ui.html(
                                f'<button type="button" class="tiq-icon-tab {"active" if key == "route" else ""}">'
                                f'<span class="circle"><span class="material-icons" style="font-size:20px">{icon}</span></span>'
                                f'<span>{lbl}</span></button>', sanitize=False)
                            tab_buttons[key] = el

                            def pick_tab(_=None, k=key) -> None:
                                active_tab["mode"] = k
                                for tk, tel in tab_buttons.items():
                                    tel.set_content(
                                        f'<button type="button" class="tiq-icon-tab {"active" if tk == k else ""}">'
                                        f'<span class="circle"><span class="material-icons" style="font-size:20px">'
                                        f'{dict((x[0], x[1]) for x in tabs_meta)[tk]}</span></span>'
                                        f'<span>{dict((x[0], x[2]) for x in tabs_meta)[tk]}</span></button>')

                            el.on("click", pick_tab)

                    with ui.column().classes("w-full gap-2.5"):
                        stop_select("From stop (search Hubballi / Dharwad)")
                        stop_select("To stop (destination)")
                        ui.button("SEARCH ROUTES", on_click=go_passenger) \
                            .classes("tiq-btn-dark w-full mt-1").props("unelevated size=md")
                        with ui.row().classes("w-full justify-between items-center mt-1"):
                            ui.link("Passenger portal →", "/passenger" if ctx.has("passenger") else "/login") \
                                .classes("text-xs font-bold text-sky-700")
                            ui.link("Operator sign-in →", "/operator-login") \
                                .classes("text-xs font-semibold text-slate-600")

        # ------------------------------------------------------------ Main content container
        with ui.column().classes("tiq-page gap-10").style("padding-top:12px"):
            # Quick KPI strip
            with ui.row().classes("w-full gap-4"):
                for i, (label, value, sub, icon) in enumerate([
                    ("Bus stops", counts["stops"], "published GTFS feed", "location_on"),
                    ("Active routes", counts["routes"], "patterns & directions", "route"),
                    ("Scheduled trips", trips_today, "active service calendar", "departure_board"),
                    ("Crowd reports", counts["reports"], "submitted by riders", "groups"),
                ]):
                    with card("flex-1 min-w-[190px]", 0.04 * i):
                        with ui.row().classes("w-full items-center justify-between"):
                            ui.label(label).classes("tiq-muted text-xs font-bold uppercase").style("letter-spacing:.06em")
                            ui.html(f'<span class="material-icons" style="font-size:18px;color:#0284c7;background:#e0f2fe;padding:6px;border-radius:9px">{icon}</span>',
                                    sanitize=False)
                        ui.html(f'<div class="tiq-stat-value" data-count-to="{value}">{value:,}</div>', sanitize=False)
                        ui.label(sub).classes("tiq-muted text-xs")
            ui.timer(0.3, lambda: ui.run_javascript("TIQ.countUp()"), once=True)

            # -------------------------------------------------------- Split-Screen Routes + Map (Snowpak signature!)
            with ui.column().classes("w-full gap-3"):
                with ui.row().classes("w-full items-end justify-between flex-wrap gap-2"):
                    with ui.column().classes("gap-0"):
                        ui.label("EXPLORE THE NETWORK").classes("tiq-kicker")
                        ui.label("Busiest Twin-City Corridors").classes("text-2xl font-extrabold").style("color:#0f172a;letter-spacing:-0.02em")
                    with ui.row().classes("gap-2"):
                        chip("REAL GTFS"); chip("SIMULATED"); chip("ESTIMATED")

                with ui.row().classes("w-full gap-6 items-start"):
                    # Left: horizontal route cards
                    with ui.column().classes("w-full lg:w-[48%] gap-3"):
                        for i, r in enumerate(top_routes):
                            fare = fares.get(r["route_id"], 20.0)
                            thumb_cls = f"tiq-route-thumb alt{i % 4}"
                            with ui.element("div").classes("tiq-route-row-card w-full tiq-enter").style(f"animation-delay:{i * .05:.2f}s"):
                                ui.html(f'<div class="{thumb_cls}"><span>{esc(r["short_name"])}</span>'
                                        f'<span style="font-size:10px;opacity:.9;font-weight:600">BUS</span></div>',
                                        sanitize=False)
                                with ui.column().classes("flex-1 min-w-[140px] gap-0.5"):
                                    ui.label(r["long_name"] or r["short_name"]).classes("font-bold text-sm truncate").style("color:#0f172a")
                                    with ui.row().classes("items-center gap-2"):
                                        ui.html(f'<span class="tiq-crowd Low">{r["trip_count"]} trips</span>', sanitize=False)
                                        ui.label(f"{r['stop_count']} stops").classes("tiq-muted text-xs font-medium")
                                    ui.label(f"Est. fare from ₹{fare:.0f}").classes("text-xs font-semibold").style("color:#0f172a")
                                ui.button("VIEW ROUTE ›",
                                          on_click=lambda rid=r["route_id"]: show_route(HERO_MAP_ID, rid)) \
                                    .classes("tiq-btn-primary").props("unelevated no-caps size=sm")
                        ui.button("Plan a custom journey", icon="alt_route",
                                  on_click=lambda: ui.navigate.to("/passenger" if ctx.has("passenger") else "/login")) \
                            .classes("tiq-btn-ghost w-full").props("outline no-caps")

                    # Right: bright full-color map
                    with ui.column().classes("flex-1 min-w-[300px] w-full gap-2"):
                        map_view(HERO_MAP_ID, mode="preview", css="tiq-hero-map")
                        with ui.row().classes("items-center gap-2"):
                            ui.html('<span class="tiq-live-dot"></span>', sanitize=False)
                            ui.label("Click any route card to highlight its path and schedule-based simulated buses on OpenStreetMap.") \
                                .classes("tiq-muted text-xs")

            # -------------------------------------------------------- Featured 4-card strip (Snowpak package cards)
            with ui.column().classes("w-full gap-3"):
                with ui.column().classes("gap-0 w-full items-center text-center"):
                    ui.label("BUILT FOR RIDERS & OPERATORS").classes("tiq-kicker")
                    ui.label("Everything You Need to Move Smarter").classes("text-2xl font-extrabold").style("color:#0f172a;letter-spacing:-0.02em")
                features = [
                    ("POPULAR", "CrowdCheck", "Two-tap Low → Extreme crowd reports at any of 2,332 real stops.", "groups", "USER-SUBMITTED", "2 taps"),
                    ("TIMETABLE", "BusPulse", "Next scheduled departures with estimated free seats and occupancy.", "schedule", "REAL GTFS", "Live calc"),
                    ("PLANNER", "RouteEscape", "Compares direct and 1-transfer journeys by time, wait & crowding.", "alt_route", "DEMO CHECKOUT", "₹10–₹45"),
                    ("OPERATIONS", "Smart Dispatch", "Heap-based allocation & relief trips — always approved by operators.", "local_shipping", "OPERATOR", "Human-in-loop"),
                ]
                with ui.element("div").classes("grid w-full gap-5 mt-2").style("grid-template-columns:repeat(auto-fill,minmax(250px,1fr))"):
                    for i, (pill, title, text, icon, tag, callout) in enumerate(features):
                        with ui.element("div").classes("tiq-feature-card tiq-enter").style(f"animation-delay:{i * .05:.2f}s"):
                            with ui.element("div").classes(f"tiq-feature-banner b{i}"):
                                ui.html(f'<span class="pill">{pill}</span>', sanitize=False)
                                ui.html(f'<span class="material-icons" style="font-size:38px;opacity:.92">{icon}</span>', sanitize=False)
                            with ui.column().classes("p-4 flex-1 justify-between gap-2"):
                                with ui.column().classes("gap-1"):
                                    ui.label(title).classes("font-extrabold text-base").style("color:#0f172a")
                                    ui.label(text).classes("tiq-muted text-xs leading-relaxed")
                                with ui.row().classes("w-full items-center justify-between pt-2").style("border-top:1px solid #e2ecf5"):
                                    ui.label(callout).classes("font-extrabold text-sm").style("color:#0284c7")
                                    ui.label(tag).classes("text-[10px] font-bold tracking-wider").style("color:#64748b")

            # -------------------------------------------------------- Advisory / CTA Band (Snowpak bottom banner)
            with ui.element("section").classes("tiq-advisory-band"):
                ui.label("Ready to ride or manage the fleet?").classes("text-2xl font-extrabold").style("color:#0f172a;letter-spacing:-0.02em")
                ui.label("Passengers get crowding alerts, route planning & demo checkout. Operators manage allocations, demand & relief dispatch.") \
                    .classes("tiq-muted text-sm mt-2 max-w-xl mx-auto")
                with ui.row().classes("justify-center gap-3 mt-5"):
                    ui.button("Passenger sign-in", icon="directions_bus",
                              on_click=lambda: ui.navigate.to("/passenger" if ctx.has("passenger") else "/login")) \
                        .classes("tiq-btn-dark").props("unelevated no-caps size=md")
                    ui.button("Operator sign-in", icon="insights",
                              on_click=lambda: ui.navigate.to("/operator" if ctx.has("operator", "admin") else "/operator-login")) \
                        .classes("tiq-btn-primary").props("unelevated no-caps size=md")
                with ui.row().classes("justify-center gap-6 mt-6 opacity-80 flex-wrap"):
                    for partner in ("OpenStreetMap", "HDBRTS GTFS", "Reclaim Chennai", "FastAPI + NiceGUI", "Argon2id"):
                        ui.label(partner).classes("text-xs font-extrabold tracking-wider uppercase").style("color:#475569")


@ui.page("/forbidden", title="TRANSITIQ — Not permitted")
def forbidden(request: Request):
    with shell(Ctx(request)):
        with card("max-w-lg mx-auto mt-10"):
            ui.label("You don't have access to that area").classes("tiq-section-title")
            ui.label("Please sign in with an account that has permission for this portal.") \
                .classes("tiq-muted text-sm")
            ui.button("Back to home", on_click=lambda: ui.navigate.to("/")).classes("tiq-btn-dark mt-3").props("unelevated no-caps")


def mount(api: FastAPI) -> None:
    ng_app.add_static_files("/tiq-static", str(STATIC))
    ui.run_with(api, title="TRANSITIQ", dark=False, storage_secret=settings.storage_secret, favicon="🚌",
                show_welcome_message=False, reconnect_timeout=10.0)

"""TRANSITIQ daylight design system (Snowpak-inspired crisp white + sky blue + obsidian CTAs)."""
from __future__ import annotations

import html
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from nicegui import ui

from frontend.session import Ctx

_STATIC = Path(__file__).with_name("static")
_V = int(max(f.stat().st_mtime for f in _STATIC.iterdir()))  # cache-busting version

HEAD = f"""
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@500;600&display=swap" rel="stylesheet">
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" crossorigin="">
<link rel="stylesheet" href="https://unpkg.com/leaflet.markercluster@1.5.3/dist/MarkerCluster.css" crossorigin="">
<link rel="stylesheet" href="https://unpkg.com/leaflet.markercluster@1.5.3/dist/MarkerCluster.Default.css" crossorigin="">
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js" crossorigin=""></script>
<script src="https://unpkg.com/leaflet.markercluster@1.5.3/dist/leaflet.markercluster.js" crossorigin=""></script>
<link rel="stylesheet" href="/tiq-static/transitiq.css?v={_V}">
<script src="/tiq-static/transitmap.js?v={_V}"></script>
<meta name="color-scheme" content="light">
"""

LABELS = {"REAL GTFS": "real", "SIMULATED": "sim", "ESTIMATED": "est", "USER-SUBMITTED": "user", "SYNTHETIC": "syn", "DEMO": "sim"}
CROWD_COLORS = {"Low": "#059669", "Moderate": "#d97706", "High": "#ea580c", "Extreme": "#dc2626"}
CHART_TEXT = "#475569"


def esc(s: object) -> str:
    return html.escape(str(s if s is not None else ""))


def chip(label: str) -> ui.html:
    cls = LABELS.get(label.split(" ")[0] if label not in LABELS else label, "syn")
    for k, v in LABELS.items():
        if label.startswith(k):
            cls = v
    return ui.html(f'<span class="tiq-chip {cls}">{esc(label)}</span>', sanitize=False)


def crowd_badge(level: str | None) -> ui.html:
    lvl = level if level in CROWD_COLORS else "Low"
    return ui.html(f'<span class="tiq-crowd {lvl}">{esc(level or "Unknown")}</span>', sanitize=False)


def card(classes: str = "", delay: float = 0) -> ui.card:
    c = ui.card().classes(f"tiq-card tiq-enter p-5 {classes}").props("flat")
    if delay:
        c.style(f"animation-delay:{delay:.2f}s")
    return c


def section_title(text: str, kicker: str | None = None, label: str | None = None) -> None:
    with ui.column().classes("gap-0"):
        if kicker:
            ui.label(kicker).classes("tiq-kicker")
        with ui.row().classes("items-center gap-2"):
            ui.label(text).classes("tiq-section-title")
            if label:
                chip(label)


def stat(label: str, value: float | int | str, suffix: str = "", sub: str | None = None, icon: str | None = None,
         decimals: int = 0, data_label: str | None = None, delay: float = 0) -> None:
    with card("min-w-[180px] flex-1", delay):
        with ui.row().classes("items-center justify-between w-full"):
            ui.label(label).classes("tiq-muted text-sm font-semibold")
            if icon:
                ui.html(f'<span class="material-icons" style="font-size:20px;color:#0284c7;background:#e0f2fe;padding:7px;border-radius:10px">{esc(icon)}</span>', sanitize=False)
        if isinstance(value, (int, float)):
            ui.html(f'<div class="tiq-stat-value" data-count-to="{value}" data-dec="{decimals}" data-suffix="{esc(suffix)}">'
                    f'{value:,.{decimals}f}{esc(suffix)}</div>', sanitize=False)
        else:
            ui.label(str(value)).classes("tiq-stat-value")
        with ui.row().classes("items-center gap-2"):
            if sub:
                ui.label(sub).classes("tiq-muted text-xs")
            if data_label:
                chip(data_label)


def count_up() -> None:
    ui.run_javascript("window.TIQ && TIQ.countUp()")


def bar(pct: float, color: str = "#0284c7") -> None:
    w = max(0.0, min(100.0, pct))
    ui.html(f'<div class="tiq-bar"><span style="width:{w:.1f}%;background:{color}"></span></div>', sanitize=False).classes("w-full")


def load_color(lf: float | None) -> str:
    if lf is None:
        return "#0284c7"
    return CROWD_COLORS["Extreme"] if lf > 1.05 else CROWD_COLORS["High"] if lf > 0.9 else \
        CROWD_COLORS["Moderate"] if lf > 0.6 else CROWD_COLORS["Low"]


def echart_base() -> dict:
    return {"backgroundColor": "transparent", "textStyle": {"color": CHART_TEXT, "fontFamily": "Plus Jakarta Sans, Inter"},
            "grid": {"left": 48, "right": 18, "top": 40, "bottom": 34},
            "tooltip": {"trigger": "axis", "backgroundColor": "#ffffff", "borderColor": "#dbe7f2", "textStyle": {"color": "#0f172a"}},
            "legend": {"textStyle": {"color": CHART_TEXT}, "top": 0},
            "animationDuration": 700}


NAV = {
    "passenger": [("/passenger", "Passenger")],
    "operator": [("/operator", "Operator")],
    "admin": [("/admin", "Admin")],
}


def _apply_base() -> None:
    ui.add_head_html(HEAD)
    ui.colors(primary="#0284c7", secondary="#0d9488", accent="#0f172a", positive="#059669",
              negative="#dc2626", warning="#d97706", info="#0284c7", dark="#0f172a", dark_page="#f1f6fb")
    ui.query("body").classes("tiq-page-fade")


def _header(ctx: Ctx, active: str = "") -> None:
    with ui.header().classes("tiq-header px-5 py-2.5 items-center justify-between"):
        with ui.row().classes("items-center gap-6 no-wrap"):
            ui.html('<a href="/" class="tiq-brand text-lg">'
                    '<span class="tiq-brand-mark"><span class="material-icons" style="font-size:18px">directions_bus</span></span>'
                    '<span>TRANSIT<b>IQ</b></span></a>', sanitize=False)
            links = [("/", "Home")]
            if ctx.user:
                for role in ("passenger", "operator", "admin"):
                    if role in ctx.user["roles"]:
                        links += NAV[role]
            ui.html('<nav class="tiq-nav">' + "".join(
                f'<a href="{h}" class="{"active" if h == active else ""}">{esc(t)}</a>' for h, t in links) + "</nav>",
                sanitize=False)
        with ui.row().classes("items-center gap-3 no-wrap"):
            if ctx.user:
                ui.label(ctx.user["name"]).classes("tiq-muted text-sm font-semibold hidden md:block")
                with ui.button(icon="account_circle").props("flat round color=primary"):
                    with ui.menu().classes("tiq-card"):
                        ui.label(ctx.user["email"]).classes("px-4 pt-3 text-sm font-semibold")
                        ui.label("Roles: " + ", ".join(ctx.user["roles"])).classes("px-4 pb-1 text-xs tiq-muted")
                        for h, t in links[1:]:
                            ui.menu_item(t, on_click=lambda h=h: ui.navigate.to(h))
                        ui.html(f'<form method="post" action="/auth/logout" class="px-4 pb-3 pt-2">'
                                f'<input type="hidden" name="csrf_token" value="{esc(ctx.csrf)}">'
                                f'<button class="tiq-btn-ghost px-3 py-1.5 text-sm cursor-pointer" style="width:100%">'
                                f'Sign out</button></form>', sanitize=False)
            else:
                ui.button("Operator", on_click=lambda: ui.navigate.to("/operator-login")) \
                    .classes("tiq-btn-ghost hidden sm:inline-flex").props("flat no-caps size=sm")
                ui.button("Passenger sign-in", on_click=lambda: ui.navigate.to("/login")) \
                    .classes("tiq-btn-dark").props("unelevated no-caps")


@contextmanager
def shell(ctx: Ctx, active: str = "", full_bleed: bool = False) -> Iterator[None]:
    _apply_base()
    _header(ctx, active)
    if full_bleed:
        with ui.column().classes("w-full gap-0 p-0"):
            yield
    else:
        with ui.column().classes("tiq-page gap-6"):
            yield
    footer()


def footer() -> None:
    ui.html("""
    <footer style="background:#ffffff;border-top:1px solid #dbe7f2;margin-top:32px">
      <div class="tiq-page" style="padding-top:28px;padding-bottom:32px;font-size:13px;color:#5b7088;display:flex;flex-wrap:wrap;gap:28px;justify-content:space-between;align-items:flex-start">
        <div style="max-width:300px">
          <span class="tiq-brand" style="font-size:16px">
            <span class="tiq-brand-mark" style="width:26px;height:26px"><span class="material-icons" style="font-size:15px">directions_bus</span></span>
            <span>TRANSIT<b>IQ</b></span>
          </span>
          <div style="margin-top:8px;line-height:1.5">Predict Demand. Prevent Crowding. Move Smarter across Hubballi&ndash;Dharwad.</div>
        </div>
        <div style="max-width:660px;line-height:1.6">
          Map tiles &copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> contributors.
          Routes, stops and timetables: Hubballi&ndash;Dharwad (HDBRTS) GTFS published by
          <a href="https://github.com/reclaimchennai/India_GTFS" target="_blank" rel="noopener">Reclaim Chennai / India_GTFS</a>.
          Demand, fleet and occupancy figures are synthetic or estimated; bus positions are simulated from the timetable.
          This is an independent prototype, not an official HDBRTS service.
        </div>
      </div>
    </footer>""", sanitize=False).classes("w-full")

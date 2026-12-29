"""Sign-in, registration, password reset, admin MFA and re-authentication screens.
Credentials are posted by native HTML forms straight to the /auth endpoints (never through the UI websocket)."""
from __future__ import annotations

import segno
from fastapi import Request
from fastapi.responses import RedirectResponse
from nicegui import ui

from app.core import security
from app.core.config import settings
from frontend.session import Ctx
from frontend.theme import card, esc, shell

GOOGLE_SVG = ('<svg width="18" height="18" viewBox="0 0 48 48" aria-hidden="true"><path fill="#FFC107" d="M43.6 20.5H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.4-.4-3.5z"/><path fill="#FF3D00" d="m6.3 14.7 6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z"/><path fill="#4CAF50" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-7.9l-6.5 5C9.5 39.6 16.2 44 24 44z"/><path fill="#1976D2" d="M43.6 20.5H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C37 39.2 44 34 44 24c0-1.3-.1-2.4-.4-3.5z"/></svg>')
MS_SVG = ('<svg width="18" height="18" viewBox="0 0 23 23" aria-hidden="true"><path fill="#f25022" d="M1 1h10v10H1z"/>'
          '<path fill="#7fba00" d="M12 1h10v10H12z"/><path fill="#00a4ef" d="M1 12h10v10H1z"/><path fill="#ffb900" d="M12 12h10v10H12z"/></svg>')


def _messages(request: Request) -> None:
    err, info = request.query_params.get("error"), request.query_params.get("info")
    if err:
        ui.html(f'<div class="tiq-alert error" role="alert">{esc(err[:200])}</div>', sanitize=False).classes("w-full")
    if info:
        ui.html(f'<div class="tiq-alert info" role="status">{esc(info[:200])}</div>', sanitize=False).classes("w-full")


def _auth_card(title: str, subtitle: str):
    c = card("w-full max-w-md mx-auto mt-4 p-7")
    with c:
        ui.html('<span class="tiq-kicker" style="margin-bottom:2px">TRANSITIQ · SECURE ACCESS</span>', sanitize=False)
        ui.label(title).classes("tiq-display text-2xl font-extrabold")
        ui.label(subtitle).classes("tiq-muted text-sm")
    return c


@ui.page("/login", title="Sign in · TRANSITIQ")
def login_page(request: Request):
    ctx = Ctx(request)
    operator = request.query_params.get("as") == "operator"
    if operator:
        return RedirectResponse("/operator-login", 303)
    if ctx.session and not security.needs_mfa(ctx.session) and ctx.has("passenger"):
        return RedirectResponse("/passenger", 303)
    with shell(ctx, full_bleed=True):
        with ui.element("div").classes("tiq-auth-backdrop"):
            with _auth_card("Passenger sign-in", "Students, commuters and all passengers welcome."):
                if ctx.session and not ctx.has("passenger"):
                    ui.html(f'<div class="tiq-alert info" role="status">Signed in as <b>{esc(ctx.user["email"])}</b> '
                            f'({esc(", ".join(ctx.user["roles"]))}). Sign in with a passenger account below to switch.</div>',
                            sanitize=False).classes("w-full")
                _messages(request)
                g, m = settings.google_enabled(), settings.microsoft_enabled()
                provider_links = []
                if g:
                    provider_links.append(f'<a class="tiq-provider" href="/auth/login/google">{GOOGLE_SVG}<span>Continue with Google</span></a>')
                if m:
                    provider_links.append(f'<a class="tiq-provider" href="/auth/login/microsoft">{MS_SVG}<span>Continue with Microsoft</span></a>')
                if provider_links:
                    ui.html('<div class="flex flex-col gap-3 mt-4">' + "".join(provider_links) + '</div>',
                            sanitize=False).classes("w-full")
                if settings.enable_local_login:
                    divider = ('''<div style="display:flex;align-items:center;gap:10px;margin:18px 0 2px;color:#5b7088;font-size:12px">
                      <span style="flex:1;height:1px;background:#dbe7f2"></span>or use a TRANSITIQ account<span style="flex:1;height:1px;background:#dbe7f2"></span></div>'''
                               if provider_links else "")
                    ui.html(f'''{divider}
                      <form class="tiq-form" method="post" action="/auth/local/login" autocomplete="on">
                        <label for="email">Email</label><input id="email" name="email" type="email" required maxlength="254" autocomplete="username">
                        <label for="password">Password</label><input id="password" name="password" type="password" required maxlength="256" autocomplete="current-password">
                        <button type="submit">Sign in</button>
                      </form>''', sanitize=False).classes("w-full")
                    with ui.row().classes("justify-between w-full text-sm mt-2"):
                        ui.link("Create passenger account", "/register").classes("text-sky-700 font-semibold")
                        ui.link("Forgot password?", "/forgot").classes("text-sky-700 font-semibold")
                    with ui.row().classes("justify-center w-full text-xs mt-1"):
                        ui.link("Operator sign-in →", "/operator-login").classes("tiq-muted font-semibold")


@ui.page("/operator-login", title="Operator sign-in · TRANSITIQ")
def operator_login_page(request: Request):
    ctx = Ctx(request)
    if ctx.session and not security.needs_mfa(ctx.session) and ctx.has("operator", "admin"):
        return RedirectResponse("/operator", 303)
    unlocked = security.verify_operator_gate_token(request.cookies.get(security.OPERATOR_GATE_COOKIE))
    with shell(ctx, full_bleed=True):
        with ui.element("div").classes("tiq-auth-backdrop"):
            if not settings.operator_access_key:
                with _auth_card("Operator sign-in", "Operator access key is not configured on this server."):
                    _messages(request)
                    ui.label("Set OPERATOR_ACCESS_KEY in .env and restart the server.").classes("tiq-muted text-sm")
                    ui.link("← Back to passenger sign-in", "/login").classes("text-sky-700 font-semibold text-sm mt-2")
                return
            if not unlocked:
                with _auth_card("Operator access", "Enter the operator access key to continue to sign-in or account creation."):
                    if ctx.session and not ctx.has("operator", "admin"):
                        ui.html(f'<div class="tiq-alert info" role="status">Signed in as <b>{esc(ctx.user["email"])}</b> '
                                f'(passenger). Unlock below to switch to an operator account.</div>',
                                sanitize=False).classes("w-full")
                    _messages(request)
                    ui.html('''<form class="tiq-form" method="post" action="/auth/operator/unlock" autocomplete="off">
                        <label for="op-key">Operator access key</label>
                        <input id="op-key" name="key" type="password" inputmode="numeric" required maxlength="64" placeholder="Enter key" autofocus>
                        <button type="submit">Unlock operator sign-in</button>
                      </form>''', sanitize=False).classes("w-full")
                    ui.link("← Passenger sign-in", "/login").classes("text-sky-700 font-semibold text-sm mt-2")
                return
            with _auth_card("Operator portal access", "Access verified. Sign in with your operator account or create a new one."):
                _messages(request)
                with ui.tabs().props("dense spread no-caps").classes("w-full mt-2") as tabs:
                    t_signin = ui.tab("Sign in", icon="login")
                    t_create = ui.tab("Create account", icon="person_add")
                with ui.tab_panels(tabs, value=t_signin, animated=True).classes("w-full bg-transparent"):
                    with ui.tab_panel(t_signin).classes("px-0 pt-2"):
                        ui.html('''<form class="tiq-form" method="post" action="/auth/local/login" autocomplete="on">
                            <input type="hidden" name="return_to" value="/operator-login">
                            <label for="op-email">Email</label><input id="op-email" name="email" type="email" required maxlength="254" autocomplete="username">
                            <label for="op-password">Password</label><input id="op-password" name="password" type="password" required maxlength="256" autocomplete="current-password">
                            <button type="submit">Sign in as operator</button>
                          </form>''', sanitize=False).classes("w-full")
                        with ui.row().classes("justify-end w-full text-sm mt-2"):
                            ui.link("Forgot password?", "/forgot").classes("text-sky-700 font-semibold")
                    with ui.tab_panel(t_create).classes("px-0 pt-2"):
                        ui.label("Creates a separate operator-only account (does not include passenger access). Use 12+ characters for a strong password.") \
                            .classes("tiq-muted text-xs")
                        ui.html('''<form class="tiq-form" method="post" action="/auth/local/register-operator">
                            <label for="op-name">Name</label><input id="op-name" name="name" required maxlength="80" autocomplete="name">
                            <label for="op-reg-email">Email</label><input id="op-reg-email" name="email" type="email" required maxlength="254" autocomplete="email">
                            <label for="op-reg-password">Password</label><input id="op-reg-password" name="password" type="password" required minlength="8" maxlength="128" autocomplete="new-password">
                            <button type="submit">Create operator account</button>
                          </form>''', sanitize=False).classes("w-full")
                with ui.row().classes("justify-between items-center w-full text-xs mt-3"):
                    ui.link("← Passenger sign-in", "/login").classes("tiq-muted")
                    ui.html('<form method="post" action="/auth/operator/lock">'
                            '<button type="submit" style="background:none;border:0;color:#5b7088;cursor:pointer;text-decoration:underline;font-weight:600">'
                            'Lock key gate</button></form>', sanitize=False)


@ui.page("/register", title="Create account · TRANSITIQ")
def register_page(request: Request):
    ctx = Ctx(request)
    with shell(ctx, full_bleed=True):
        with ui.element("div").classes("tiq-auth-backdrop"):
            with _auth_card("Create a passenger account", "Use 12+ characters for a strong password. Common passwords are rejected."):
                _messages(request)
                ui.html('''<form class="tiq-form" method="post" action="/auth/local/register">
                    <label for="name">Name</label><input id="name" name="name" required maxlength="80" autocomplete="name">
                    <label for="email">Email</label><input id="email" name="email" type="email" required maxlength="254" autocomplete="email">
                    <label for="password">Password</label><input id="password" name="password" type="password" required minlength="8" maxlength="128" autocomplete="new-password">
                    <button type="submit">Create account</button></form>''', sanitize=False).classes("w-full")
                ui.link("Already registered? Sign in", "/login").classes("text-sky-700 font-semibold text-sm")


@ui.page("/forgot", title="Reset password · TRANSITIQ")
def forgot_page(request: Request):
    with shell(Ctx(request), full_bleed=True):
        with ui.element("div").classes("tiq-auth-backdrop"):
            with _auth_card("Reset your password", "We'll send a reset link if an account exists. We never reveal whether it does."):
                _messages(request)
                ui.html('''<form class="tiq-form" method="post" action="/auth/password/forgot">
                    <label for="email">Email</label><input id="email" name="email" type="email" required maxlength="254">
                    <button type="submit">Send reset link</button></form>''', sanitize=False).classes("w-full")


@ui.page("/reset", title="Choose a new password · TRANSITIQ")
def reset_page(request: Request):
    token = request.query_params.get("token", "")[:100]
    with shell(Ctx(request), full_bleed=True):
        with ui.element("div").classes("tiq-auth-backdrop"):
            with _auth_card("Choose a new password", "Links expire after 30 minutes and work once."):
                _messages(request)
                ui.html(f'''<form class="tiq-form" method="post" action="/auth/password/reset">
                    <input type="hidden" name="token" value="{esc(token)}">
                    <label for="password">New password</label><input id="password" name="password" type="password" required minlength="8" maxlength="128" autocomplete="new-password">
                    <button type="submit">Update password</button></form>''', sanitize=False).classes("w-full")


@ui.page("/mfa", title="Verify · TRANSITIQ")
def mfa_page(request: Request):
    ctx = Ctx(request)
    if not ctx.session:
        return RedirectResponse("/login", 303)
    if "admin" not in ctx.user["roles"] or ctx.session["mfa_verified"]:
        return RedirectResponse("/admin" if "admin" in ctx.user["roles"] else "/passenger", 303)
    enrolled = bool(ctx.user["mfa_enabled"])
    with shell(ctx, full_bleed=True):
        with ui.element("div").classes("tiq-auth-backdrop"):
            with _auth_card("Administrator verification",
                            "Enter the 6-digit code from your authenticator app." if enrolled
                            else "Administrators must use multi-factor authentication. Scan this code with an authenticator app."):
                _messages(request)
                if not enrolled:
                    secret = security.start_totp_enrollment(ctx.user["id"])
                    uri = security.totp_uri(secret, ctx.user["email"])
                    svg = segno.make(uri, error="m").svg_inline(scale=5, dark="#0f172a", light="#ffffff")
                    ui.html(f'<div style="display:flex;justify-content:center;margin-top:12px">{svg}</div>', sanitize=False).classes("w-full")
                    ui.label("Can't scan? Enter this key manually:").classes("tiq-muted text-xs")
                    ui.label(secret).classes("tiq-mono text-sm break-all")
                ui.html(f'''<form class="tiq-form" method="post" action="/auth/mfa/verify">
                    <input type="hidden" name="csrf_token" value="{esc(ctx.csrf)}">
                    <label for="code">6-digit code</label><input id="code" name="code" inputmode="numeric" pattern="[0-9 ]{{6,7}}" required maxlength="7" autocomplete="one-time-code">
                    <button type="submit">Verify</button></form>''', sanitize=False).classes("w-full")


@ui.page("/reauth", title="Confirm it's you · TRANSITIQ")
def reauth_page(request: Request):
    ctx = Ctx(request)
    if not ctx.session:
        return RedirectResponse("/login", 303)
    nxt = request.query_params.get("next", "/operator")
    nxt = nxt if nxt.startswith("/") and not nxt.startswith("//") else "/operator"
    u = ctx.user
    with shell(ctx, full_bleed=True):
        with ui.element("div").classes("tiq-auth-backdrop"):
            with _auth_card("Confirm it's you", "Sensitive actions (dispatch, fleet and settings changes) need a recent sign-in."):
                _messages(request)
                if u["mfa_enabled"]:
                    field = ('<label for="code">Authenticator code</label><input id="code" name="code" inputmode="numeric" '
                             'required maxlength="7" autocomplete="one-time-code">')
                elif u["provider"] == "local":
                    field = ('<label for="password">Password</label><input id="password" name="password" type="password" '
                             'required maxlength="256" autocomplete="current-password">')
                else:
                    ui.label(f"Sign in again with {u['provider'].title()} to continue.").classes("tiq-muted")
                    ui.html(f'<a class="tiq-provider mt-3" href="/auth/login/{esc(u["provider"])}">Continue with '
                            f'{esc(u["provider"].title())}</a>', sanitize=False).classes("w-full")
                    return
                ui.html(f'''<form class="tiq-form" method="post" action="/auth/reauth">
                    <input type="hidden" name="csrf_token" value="{esc(ctx.csrf)}"><input type="hidden" name="next" value="{esc(nxt)}">
                    {field}<button type="submit">Confirm</button></form>''', sanitize=False).classes("w-full")

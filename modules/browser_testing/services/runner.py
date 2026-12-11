"""Playwright browser-sample runner (sync API, small controlled samples only).

Workflow: open Odoo web login page → optionally log in with a web identity →
navigate given paths → collect navigation/DOMContentLoaded/LCP timings,
failed requests, JS exceptions and console errors → screenshot evidence.
A JS exception or failed login marks the result FAIL (detection, not hiding).
"""
import time
from pathlib import Path

from django.conf import settings

from modules.audit_logs.services.audit import record_audit
from modules.browser_testing.models import BrowserTestResult
from modules.odoo_connections.services.credentials import decrypt_credential

SUPPORTED_BROWSERS = ("chromium", "firefox", "webkit")
LOGIN_SELECTORS = ["input[name='login']", "#login", "input[name='username']", "input[type='email']"]
PASSWORD_SELECTORS = ["input[name='password']", "#password", "input[type='password']"]
SUBMIT_SELECTORS = ["button[type='submit']", "input[type='submit']", "button.btn-primary", ".btn-primary"]


def _playwright_run(*, base_url, login_path, identity, browser_name, headless,
                    timeout_ms, navigate_paths, screenshot_path):
    """Execute the browser workflow. Returns a result dict (no DB writes here)."""
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
    from playwright.sync_api import sync_playwright

    result = {
        "http_status": None, "final_url": "", "page_title": "",
        "login_attempted": bool(identity), "login_ok": False,
        "navigation_ms": None, "dom_content_loaded_ms": None, "lcp_ms": None,
        "failed_requests": [], "js_exceptions": [], "console_errors": [],
        "status": "error", "error_message": "",
    }
    login_url = base_url.rstrip("/") + "/" + login_path.lstrip("/")
    started = time.perf_counter()
    with sync_playwright() as playwright:
        browser_type = getattr(playwright, browser_name)
        browser = browser_type.launch(headless=headless, args=["--no-sandbox"])
        try:
            page = browser.new_page(viewport={"width": 1280, "height": 800})

            def _on_request_failed(request):
                if len(result["failed_requests"]) < 20:
                    result["failed_requests"].append(
                        {"url": request.url[:300], "error": (request.failure or "")[:300]})

            def _on_page_error(error):
                if len(result["js_exceptions"]) < 20:
                    result["js_exceptions"].append(str(error)[:500])

            def _on_console(message):
                if message.type == "error" and len(result["console_errors"]) < 20:
                    result["console_errors"].append(message.text[:500])

            page.on("requestfailed", _on_request_failed)
            page.on("pageerror", _on_page_error)
            page.on("console", _on_console)
            try:
                response = page.goto(login_url, wait_until="load", timeout=timeout_ms)
                result["http_status"] = response.status if response else None
                result["final_url"] = page.url
                result["page_title"] = page.title() or ""
                try:
                    page.wait_for_load_state("networkidle", timeout=min(timeout_ms, 10000))
                except Exception:
                    pass
                timings = page.evaluate("""() => {
                    const nav = performance.getEntriesByType('navigation')[0] || {};
                    const t = performance.timing || {};
                    const epochStart = t.navigationStart || 0;
                    return {
                        navigation: nav.duration || (t.loadEventEnd && epochStart ? t.loadEventEnd - epochStart : null),
                        dcl: (t.domContentLoadedEventEnd && epochStart) ? t.domContentLoadedEventEnd - epochStart
                             : (nav.domContentLoadedEventEnd || null)
                    };
                }""")
                def _clean_ms(value):
                    try:
                        value = float(value)
                    except (TypeError, ValueError):
                        return None
                    return value if 0 <= value < 600000 else None

                result["navigation_ms"] = _clean_ms(timings.get("navigation"))
                result["dom_content_loaded_ms"] = _clean_ms(timings.get("dcl"))
                try:
                    lcp = page.evaluate("""() => new Promise((resolve) => {
                        let value = null;
                        try {
                            const obs = new PerformanceObserver((list) => {
                                for (const e of list.getEntries()) {
                                    value = e.renderTime || e.startTime;
                                }
                            });
                            obs.observe({type: 'largest-contentful-paint', buffered: true});
                        } catch (err) { resolve(null); return; }
                        setTimeout(() => resolve(value), 800);
                    })""")
                    result["lcp_ms"] = lcp
                except Exception:
                    result["lcp_ms"] = None

                if identity:
                    filled_user = filled_pw = False
                    for selector in LOGIN_SELECTORS:
                        try:
                            page.fill(selector, identity["identifier"], timeout=3000)
                            filled_user = True
                            break
                        except Exception:
                            continue
                    for selector in PASSWORD_SELECTORS:
                        try:
                            page.fill(selector, identity["password"], timeout=3000)
                            filled_pw = True
                            break
                        except Exception:
                            continue
                    if filled_user and filled_pw:
                        clicked = False
                        for selector in SUBMIT_SELECTORS:
                            try:
                                page.click(selector, timeout=3000)
                                clicked = True
                                break
                            except Exception:
                                continue
                        if clicked:
                            try:
                                page.wait_for_load_state("networkidle", timeout=10000)
                            except Exception:
                                pass
                            result["final_url"] = page.url
                            result["login_ok"] = "/web/login" not in page.url
                    else:
                        result["error_message"] = "Login form fields not found on the login page."

                for path in navigate_paths or []:
                    target = base_url.rstrip("/") + "/" + path.lstrip("/")
                    try:
                        nav_resp = page.goto(target, wait_until="load", timeout=timeout_ms)
                        if nav_resp and nav_resp.status >= 400 and len(result["failed_requests"]) < 20:
                            result["failed_requests"].append(
                                {"url": target, "error": f"HTTP {nav_resp.status}"})
                    except Exception as exc:
                        if len(result["failed_requests"]) < 20:
                            result["failed_requests"].append({"url": target, "error": str(exc)[:300]})
                try:
                    Path(screenshot_path).parent.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(screenshot_path), full_page=True)
                except Exception:
                    pass
            except PlaywrightTimeoutError as exc:
                result["error_message"] = f"Navigation timeout: {exc}"[:500]
            except Exception as exc:
                result["error_message"] = f"{type(exc).__name__}: {exc}"[:500]
        finally:
            browser.close()
    result["duration_ms"] = round((time.perf_counter() - started) * 1000, 1)
    # Verdict: page must load, login (when attempted) must leave the login page,
    # and any JS exception is a failure (detected, surfaced — not hidden).
    if result["error_message"] and not result["http_status"]:
        result["status"] = "error"
    elif result["http_status"] == 200 and (not identity or result["login_ok"]) and not result["js_exceptions"]:
        result["status"] = "passed"
    else:
        result["status"] = "failed"
    return result


def run_browser_test(actor, environment, *, test_user=None, browser_name="chromium",
                     headless=True, attempt_login=False, navigate_paths=None,
                     login_path="/web/login", screenshot=True, request=None, runner=None):
    """Run one browser sample and persist a BrowserTestResult (returned)."""
    if browser_name not in SUPPORTED_BROWSERS:
        raise ValueError(f"Unsupported browser '{browser_name}'. Choose from {SUPPORTED_BROWSERS}.")
    identity = None
    if attempt_login:
        if test_user is not None:
            identity = {
                "identifier": test_user.username or test_user.employee_code,
                "password": decrypt_credential(test_user.credential_encrypted),
            }
        else:
            from modules.odoo_connections.models import OdooConnection

            connection = (OdooConnection.objects.filter(
                environment=environment, auth_type="web_session", is_active=True, is_deleted=False)
                .order_by("-is_default").first())
            if connection is not None and connection.probe_username:
                identity = {
                    "identifier": connection.probe_username,
                    "password": decrypt_credential(connection.credential_encrypted),
                }
            else:
                raise ValueError(
                    "Login attempted but no web identity available: pass a web_session test user "
                    "or configure a web_session connection probe on this environment.")

    result_id = None
    screenshot_rel = ""
    runner_fn = runner or _playwright_run
    if screenshot:
        import uuid

        result_id = uuid.uuid4()
        screenshot_rel = f"browser_screenshots/{result_id}.png"
    screenshot_abs = str(Path(settings.MEDIA_ROOT) / screenshot_rel) if screenshot_rel else "/dev/null"
    raw = runner_fn(
        base_url=environment.base_url, login_path=login_path, identity=identity,
        browser_name=browser_name, headless=headless, timeout_ms=30000,
        navigate_paths=navigate_paths or ["/web"], screenshot_path=screenshot_abs)
    row = BrowserTestResult.objects.create(
        environment=environment, test_user=test_user, browser=browser_name, headless=headless,
        url=environment.base_url.rstrip("/") + "/" + login_path.lstrip("/"),
        final_url=raw.get("final_url", ""), page_title=raw.get("page_title", ""),
        http_status=raw.get("http_status"), status=raw.get("status", "error"),
        login_attempted=raw.get("login_attempted", False), login_ok=raw.get("login_ok", False),
        navigation_ms=raw.get("navigation_ms"), dom_content_loaded_ms=raw.get("dom_content_loaded_ms"),
        lcp_ms=raw.get("lcp_ms"), duration_ms=raw.get("duration_ms"),
        failed_requests=raw.get("failed_requests", []), js_exceptions=raw.get("js_exceptions", []),
        console_errors=raw.get("console_errors", []),
        screenshot_path=screenshot_rel if Path(screenshot_abs).exists() else "",
        error_message=raw.get("error_message", ""), created_by=actor)
    record_audit(actor, "browser_test.executed", "browser_testing.BrowserTestResult", row.pk,
                 f"Browser {browser_name} vs {environment.name}: {row.status} "
                 f"http={row.http_status} js_errors={len(row.js_exceptions)}",
                 request=request)
    return row

#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_webui_assets.py
# Testing: pytest tests/unit/test_webui_assets.py
# Frameworks: ruff, pytest
"""Statische Vertragstests für die WebUI-Assets und das Nginx-Gateway."""

import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
WEBUI_ROOT = PROJECT_ROOT / "services" / "webui"
OTLP_LOCATION = r"location ~ ^/otel/v1/(?:traces|metrics|logs)$ {"
OTLP_CATCH_ALL = "location ~ ^/otel/ {"
REQUIRED_DOM_IDS = {
    "top-calculator-pane",
    "bottom-records-pane",
    "operand-a",
    "operator",
    "operand-b",
    "calculate-btn",
    "current-result",
    "error-banner",
    "records-body",
    "records-empty",
}


def read_webui_asset(relative_path: str) -> str:
    """Liest ein versioniertes WebUI-Asset als UTF-8-Text.

    Args:
        relative_path: Pfad des Assets relativ zum WebUI-Serviceverzeichnis.

    Returns:
        Vollständiger Textinhalt des Assets.
    """
    return (WEBUI_ROOT / relative_path).read_text(encoding="utf-8")


def test_html_exposes_all_required_dom_ids() -> None:
    """Prüft die stabilen Selektoren für Bedienung, Ergebnis und Datensätze."""
    html = read_webui_asset("static/index.html")
    dom_ids = set(re.findall(r'\bid="([^"]+)"', html))

    assert dom_ids >= REQUIRED_DOM_IDS
    assert html.index('id="top-calculator-pane"') < html.index('id="bottom-records-pane"')


def test_operator_options_and_vertical_pane_layout_match_contract() -> None:
    """Prüft die vier Operatoren und die horizontale Trennung auf allen Breiten."""
    html = read_webui_asset("static/index.html")
    styles = read_webui_asset("static/styles.css")
    operator_match = re.search(
        r'<select\b[^>]*\bid="operator"[^>]*>(.*?)</select>',
        html,
        re.DOTALL,
    )

    assert operator_match is not None
    assert re.findall(r'<option\b[^>]*\bvalue="([^"]+)"', operator_match.group(1)) == [
        "+",
        "-",
        "*",
        "/",
    ]

    workspace_rules = re.findall(r"\.workspace\s*\{([^}]*)\}", styles)
    assert workspace_rules
    assert any("flex-direction: column" in rule for rule in workspace_rules)
    assert all("flex-direction: row" not in rule for rule in workspace_rules)
    assert re.search(r"#top-calculator-pane\s*\{[^}]*border-bottom:", styles, re.DOTALL)


def test_app_guards_zero_divisor_and_renders_calculation_records() -> None:
    """Prüft Validierung, Ergebnisdarstellung und die begrenzte Datensatzliste."""
    app = read_webui_asset("static/app.js")

    assert "Null ist als Divisor nicht erlaubt." in app
    assert "event.preventDefault()" in app
    assert 'operator.value === "/"' in app
    assert "Number(normalizeDecimal(operandB.value)) === 0" in app
    assert 'tracedFetch("/api/calculate"' in app
    assert 'tracedFetch(\n        "/api/' in app
    assert "currentResult.textContent = String(data.result)" in app
    assert "await loadRecentRecords(calcCtx)" in app
    assert 'withInteractionSpan("ui.calculate"' in app
    assert "void loadRecentRecords(readInitialPageTraceContext())" in app
    assert "data.items.slice(0, 10)" in app
    assert 'row.className = "record-row"' in app
    assert "item.created_at" in app
    assert 'document.addEventListener("DOMContentLoaded"' in app


def test_browser_tracer_creates_and_propagates_w3c_trace_context() -> None:
    """Prüft Zufalls-IDs, das W3C-Format und die Header-Weitergabe."""
    tracer = read_webui_asset("static/otel-browser.js")

    assert "export function createTraceContext(parentContext = null)" in tracer
    assert "parentContext?.traceId" in tracer
    assert "parentContext?.parentSpanId" in tracer
    assert "export async function tracedFetch(" in tracer
    assert "export function readInitialPageTraceContext(doc = document)" in tracer
    assert "export async function withInteractionSpan(name, fn, parentContext = null)" in tracer
    assert "span.parentSpanId = parentSpanId" in tracer
    assert "crypto.getRandomValues" in tracer
    assert "randomHex(16)" in tracer
    assert "randomHex(8)" in tracer
    assert "00-${traceId}-${spanId}-01" in tracer
    assert 'headers.set("traceparent", context.traceparent)' in tracer


def test_browser_tracer_exports_nonblocking_standard_otlp_json() -> None:
    """Prüft den OTLP-Client-Span und die isolierte Telemetrie-Fehlerbehandlung."""
    tracer = read_webui_asset("static/otel-browser.js")

    for required_token in (
        "resourceSpans",
        "scopeSpans",
        "service.name",
        "calculator-webui-browser",
        "traceId",
        "spanId",
        "parentSpanId",
        "startTimeUnixNano",
        "endTimeUnixNano",
        "kind = 3",
        'fetch("/otel/v1/traces"',
        'method: "POST"',
        '"Content-Type": "application/json"',
        "void exportBrowserSpans(",
        ".catch(() => undefined)",
    ):
        assert required_token in tracer

    assert "BigInt(Date.now()) * 1_000_000n" in tracer
    assert ".toString()" in tracer


def test_browser_tracer_batches_interaction_spans_in_one_request() -> None:
    """Prüft OTLP-Batching und OTel-Semantikattribute des Browser-Tracers."""
    tracer = read_webui_asset("static/otel-browser.js")

    for required_token in (
        "pendingSpans",
        "...pendingSpans",
        "http.request.method",
        "url.path",
        "http.response.status_code",
        "status: { code:",
    ):
        assert required_token in tracer


def test_nginx_loads_otel_and_defines_read_only_runtime_settings() -> None:
    """Prüft OTel-Modul, Prozesspfade und Ratenbegrenzung des Gateways."""
    config = read_webui_asset("nginx.conf")

    for required_directive in (
        "load_module modules/ngx_http_otel_module.so;",
        "pid /tmp/nginx.pid;",
        "client_body_temp_path /tmp/client_body;",
        "proxy_temp_path /tmp/proxy;",
        "fastcgi_temp_path /tmp/fastcgi;",
        "uwsgi_temp_path /tmp/uwsgi;",
        "scgi_temp_path /tmp/scgi;",
        "server_tokens off;",
        "limit_req_zone $binary_remote_addr zone=otel_limit:1m rate=30r/s;",
        "limit_req_zone $binary_remote_addr zone=api_limit:1m rate=30r/s;",
        "otel_exporter {",
        "endpoint frontend:4317;",
        "otel_service_name calculator-webui-nginx;",
        "otel_trace on;",
        "otel_trace_context propagate;",
    ):
        assert required_directive in config


def test_nginx_serves_webui_only_over_tls() -> None:
    """Prüft den einzigen TLS-Listener samt Zertifikatspfaden und Protokollversionen."""
    config = read_webui_asset("nginx.conf")

    assert "listen 8080 ssl;" in config
    assert "ssl_certificate /etc/nginx/tls/server.crt;" in config
    assert "ssl_certificate_key /etc/nginx/tls/server.key;" in config
    assert "ssl_protocols TLSv1.2 TLSv1.3;" in config
    assert re.search(r"listen\s+8080\s*;", config) is None, (
        "Nginx darf die WebUI nicht unverschlüsselt auf 8080 anbieten"
    )


def test_html_exposes_otel_traceparent_meta_placeholder() -> None:
    """Prüft den leeren Meta-Platzhalter, den Nginx pro Request befüllt."""
    html = read_webui_asset("static/index.html")
    head = html.split("</head>", 1)[0]

    assert '<meta name="otel-traceparent" content="">' in head


def test_nginx_injects_initial_traceparent_and_skips_static_assets() -> None:
    """Prüft Initial-Contact-Handoff, Sub-Filter und ungetracte Statik."""
    config = read_webui_asset("nginx.conf")

    assert 'sub_filter \'<meta name="otel-traceparent" content="">\'' in config
    assert (
        '\'<meta name="otel-traceparent" content="00-$otel_trace_id-$otel_span_id-01">\'' in config
    )
    assert "sub_filter_once on;" in config

    static_block = extract_location_block(
        config,
        r"location ~* \.(?:css|js|mjs|ico|svg|png|woff2?)$ {",
    )
    assert "otel_trace off;" in static_block
    assert "otel_trace_context ignore;" in static_block
    assert "try_files $uri =404;" in static_block
    assert "add_header" not in static_block

    root_block = extract_location_block(config, "location / {")
    assert "sub_filter" in root_block
    assert "add_header" not in root_block


def test_nginx_prevents_stale_html_and_static_asset_caching() -> None:
    """Prüft Cache-Control-Map, zentrale Header und deaktivierte Revalidierung."""
    config = read_webui_asset("nginx.conf")

    cache_map = extract_location_block(config, "map $uri $webui_cache_control {")
    assert '"/" "no-store, no-cache, must-revalidate";' in cache_map
    assert '"/index.html" "no-store, no-cache, must-revalidate";' in cache_map
    assert '~*\\.(?:css|js|mjs|ico|svg|png|woff2?)$ "no-cache";' in cache_map
    assert 'default "";' in cache_map
    assert "map $uri $webui_cache_control" in config.split("server {", 1)[0]

    assert config.count("add_header Cache-Control $webui_cache_control always;") == 1
    server_block = extract_location_block(config, "server {")
    assert "add_header Cache-Control $webui_cache_control always;" in server_block

    security_headers = (
        'add_header X-Content-Type-Options "nosniff" always;',
        'add_header X-Frame-Options "DENY" always;',
        'add_header Referrer-Policy "no-referrer" always;',
        'add_header Permissions-Policy "camera=(), microphone=(), geolocation=()" always;',
        "add_header Content-Security-Policy \"default-src 'self'; script-src 'self'; "
        "style-src 'self'; img-src 'self' data:; connect-src 'self'; font-src 'self'; "
        "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'\" always;",
    )
    for security_header in security_headers:
        assert config.count(security_header) == 1
        assert security_header in server_block

    for location_header in re.findall(r"(?m)^\s*location\b[^{]*\{", config):
        assert "add_header" not in extract_location_block(config, location_header)

    root_block = extract_location_block(config, "location / {")
    assert "etag off;" in root_block
    assert "if_modified_since off;" in root_block


def test_nginx_disables_tracing_for_healthz() -> None:
    """Prüft, dass der Liveness-Endpunkt weder Span noch Kontext erzeugt."""
    config = read_webui_asset("nginx.conf")
    block = extract_location_block(config, "location = /healthz {")

    assert "otel_trace off;" in block
    assert "otel_trace_context ignore;" in block


def test_nginx_hardens_api_and_exact_otlp_proxy_routes() -> None:
    """Prüft Proxy-Ziele, Methodenschutz, Größenlimit und Trace-Header."""
    config = read_webui_asset("nginx.conf")
    api_block = extract_location_block(config, "location /api/ {")

    for required_directive in (
        "limit_req zone=api_limit burst=60 nodelay;",
        "limit_req_status 429;",
        "proxy_pass http://frontend:8000/api/;",
        "proxy_set_header Host $host;",
        'proxy_set_header Connection "";',
    ):
        assert required_directive in api_block

    # `otel_trace_context propagate` übernimmt Extraktion und Injektion; manuelle
    # Header würden doppelte `traceparent`-Werte erzeugen.
    assert "proxy_set_header traceparent" not in api_block
    assert "proxy_set_header tracestate" not in api_block

    otlp_block = extract_location_block(config, OTLP_LOCATION)
    for required_directive in (
        "limit_except POST { deny all; }",
        "client_max_body_size 256k;",
        "limit_req zone=otel_limit burst=60 nodelay;",
        "proxy_pass http://frontend:8000;",
    ):
        assert required_directive in otlp_block


def test_nginx_overwrites_forwarded_for_with_direct_peer() -> None:
    """Prüft, dass der Proxy die Client-Adresse setzt statt sie durchzureichen."""
    config = read_webui_asset("nginx.conf")
    directive = "proxy_set_header X-Forwarded-For $remote_addr;"

    for location_header in ("location /api/ {", OTLP_LOCATION):
        block = extract_location_block(config, location_header)
        assert directive in block, f"{directive!r} fehlt in {location_header!r}"


def test_browser_exports_otlp_metrics_and_logs() -> None:
    """Prüft die OTLP/HTTP-JSON-Exporte für Browser-Metriken und -Logs."""
    tracer = read_webui_asset("static/otel-browser.js")

    for required_token in (
        "export function exportBrowserMetric(name, value, attributes = [])",
        "resourceMetrics",
        "scopeMetrics",
        "asDouble",
        "timeUnixNano",
        "gauge",
        "export function exportBrowserLog(",
        "resourceLogs",
        "scopeLogs",
        "severityNumber",
        "severityText",
        "stringValue: bodyText",
        "logRecord.traceId",
        "logRecord.spanId",
        'fetch("/otel/v1/metrics"',
        'fetch("/otel/v1/logs"',
    ):
        assert required_token in tracer

    assert "webui.interaction.duration_ms" in tracer
    assert 'exportBrowserLog(\n      "INFO",' in tracer


def test_nginx_exposes_otlp_metrics_and_logs_routes() -> None:
    """Prüft die ungetracten Proxy-Routen für Metriken und Logs."""
    config = read_webui_asset("nginx.conf")
    block = extract_location_block(config, OTLP_LOCATION)

    for required_directive in (
        "otel_trace off;",
        "otel_trace_context ignore;",
        "limit_except POST { deny all; }",
        "client_max_body_size 256k;",
        "limit_req zone=otel_limit burst=60 nodelay;",
        "proxy_pass http://frontend:8000;",
    ):
        assert required_directive in block


def extract_location_block(config: str, location_header: str) -> str:
    """Schneidet einen Nginx-Location-Block anhand der öffnenden Klammer aus.

    Args:
        config: Vollständiger Inhalt der nginx.conf.
        location_header: Location-Kopfzeile inklusive öffnender Klammer.

    Returns:
        Text des Blocks von der Kopfzeile bis zur zugehörigen Schlussklammer.
    """
    start = config.index(location_header)
    depth = 0
    for index in range(start, len(config)):
        char = config[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return config[start : index + 1]
    raise AssertionError(f"Location-Block {location_header!r} ist nicht geschlossen")


def test_nginx_disables_spans_for_otlp_ingest_route() -> None:
    """Prüft, dass der OTLP-Ingest keine eigenen Nginx-Spans erzeugt oder weitergibt."""
    config = read_webui_asset("nginx.conf")
    block = extract_location_block(config, OTLP_LOCATION)

    assert "otel_trace off;" in block
    assert "otel_trace_context ignore;" in block
    assert "proxy_set_header traceparent" not in block
    assert "proxy_set_header tracestate" not in block

    for required_directive in (
        "limit_except POST { deny all; }",
        "client_max_body_size 256k;",
        "limit_req zone=otel_limit burst=60 nodelay;",
        "proxy_set_header Host $host;",
        'proxy_set_header Connection "";',
        "proxy_pass http://frontend:8000;",
    ):
        assert required_directive in block


def test_nginx_catch_all_otel_prefix_returns_404_without_tracing() -> None:
    """Prüft den Catch-all, damit kein /otel/**-URI in location / fällt."""
    config = read_webui_asset("nginx.conf")
    block = extract_location_block(config, OTLP_CATCH_ALL)

    assert "otel_trace off;" in block
    assert "otel_trace_context ignore;" in block
    assert "return 404;" in block
    # Die Signalpfade müssen vor dem Catch-all stehen, sonst greift dieser zuerst.
    assert config.index(OTLP_LOCATION) < config.index(OTLP_CATCH_ALL)


def test_containerfile_uses_pinned_unprivileged_otel_image() -> None:
    """Prüft das gepinnte Basis-Image und den vollständigen Asset-Copy-Schritt."""
    containerfile = read_webui_asset("Containerfile")

    assert "FROM docker.io/nginxinc/nginx-unprivileged:1.27.5-alpine-otel" in containerfile
    assert "COPY nginx.conf /etc/nginx/nginx.conf" in containerfile
    assert "COPY static/ /usr/share/nginx/html/" in containerfile
    assert "USER 101" in containerfile


LOGIN_DOM_IDS = {
    "login-view",
    "login-form",
    "login-username",
    "login-password",
    "login-error",
    "app-view",
    "current-user",
    "logout-btn",
}


def opening_tag_for_id(markup: str, element_id: str) -> str:
    """Liefert das öffnende Tag des Elements mit der angegebenen ID.

    Args:
        markup: Vollständiger HTML-Text.
        element_id: Wert des gesuchten ``id``-Attributs.

    Returns:
        Öffnendes Tag inklusive aller Attribute.
    """
    match = re.search(
        rf'<[a-zA-Z][a-zA-Z0-9-]*\b[^>]*\bid="{re.escape(element_id)}"[^>]*>',
        markup,
    )
    assert match is not None, f"Element mit id={element_id!r} fehlt"
    return match.group(0)


def test_html_exposes_login_and_app_views() -> None:
    """Prüft die SPA-Ansichten für Anmeldung und Rechner."""
    html = read_webui_asset("static/index.html")
    dom_ids = set(re.findall(r'\bid="([^"]+)"', html))

    assert dom_ids >= LOGIN_DOM_IDS


def test_login_view_is_initial_and_app_view_starts_hidden() -> None:
    """Prüft die Startsichtbarkeit: Login sichtbar, Rechner verborgen."""
    html = read_webui_asset("static/index.html")

    assert re.search(r"\bhidden\b", opening_tag_for_id(html, "login-view")) is None
    assert re.search(r"\bhidden\b", opening_tag_for_id(html, "app-view")) is not None


def test_login_form_labels_inputs_and_masks_password() -> None:
    """Prüft Formular, Labels und Passwort-Maskierung der Anmeldung."""
    html = read_webui_asset("static/index.html")

    assert re.search(r'<form\b[^>]*\bid="login-form"', html)
    for field_id in ("login-username", "login-password"):
        assert re.search(rf'<label\b[^>]*\bfor="{field_id}"', html), field_id
    assert 'type="password"' in opening_tag_for_id(html, "login-password")


def _section_span(markup: str, element_id: str) -> tuple[int, int]:
    """Liefert Anfang und Ende des ``<section id=...>``-Elements.

    Args:
        markup: Vollständiger HTML-Text.
        element_id: Wert des gesuchten ``id``-Attributs.

    Returns:
        Tupel aus Startposition des öffnenden Tags und Endposition nach dem
        zugehörigen Schluss-Tag.
    """
    start = markup.index(f'<section id="{element_id}"')
    depth = 0
    for tag in re.finditer(r"<section\b|</section>", markup[start:]):
        if tag.group(0) == "</section>":
            depth -= 1
            if depth == 0:
                return start, start + tag.end()
        else:
            depth += 1
    raise AssertionError(f"Section {element_id!r} ist nicht geschlossen")


def test_project_name_is_always_visible_in_page_shell() -> None:
    """Prüft den Projektnamen "Python" dauerhaft sichtbar außerhalb der Ansichten."""
    html = read_webui_asset("static/index.html")

    badge = re.search(
        r"<(?P<tag>[a-zA-Z][a-zA-Z0-9-]*)\b(?P<attrs>[^>]*\bid=\"project-name\"[^>]*)>"
        r"(?P<text>.*?)</(?P=tag)>",
        html,
        re.DOTALL,
    )
    assert badge is not None, "Element mit id=project-name fehlt"
    assert badge.group("text").strip() == "Python"
    assert re.search(r"\bhidden\b", badge.group("attrs")) is None, (
        "Projekt-Badge darf nicht versteckt sein"
    )

    page_shell = re.search(r'class="[^"]*\bpage-shell\b[^"]*"', html)
    assert page_shell is not None, ".page-shell fehlt"
    assert badge.start() > page_shell.start(), "Projekt-Badge muss in .page-shell stehen"
    for view_id in ("login-view", "app-view"):
        view_start, view_end = _section_span(html, view_id)
        assert not view_start <= badge.start() < view_end, (
            f"Projekt-Badge darf nicht in #{view_id} stehen"
        )


def test_app_js_bootstraps_session_and_authenticates() -> None:
    """Prüft Session-Initialisierung sowie Login- und Logout-Aufrufe."""
    app = read_webui_asset("static/app.js")

    for endpoint in ("/api/session", "/api/login", "/api/logout"):
        assert endpoint in app, endpoint
    assert re.search(r"\busername\b", app)
    assert re.search(r"\bpassword\b", app)


def test_app_js_reads_csrf_cookie_and_sends_csrf_header() -> None:
    """Prüft Double-Submit: CSRF-Cookie lesen und als Header senden."""
    app = read_webui_asset("static/app.js")

    assert "calc_csrf" in app
    assert "document.cookie" in app
    assert "X-CSRF-Token" in app


def test_app_js_handles_unauthorized_responses() -> None:
    """Prüft die Rückleitung zur Anmeldung bei 401."""
    app = read_webui_asset("static/app.js")

    assert re.search(r"status\s*===?\s*401", app), "keine 401-Behandlung gefunden"


def test_app_js_wires_login_and_app_view_elements() -> None:
    """Prüft, dass das Skript beide Ansichten und ihre Bedienelemente kennt."""
    app = read_webui_asset("static/app.js")

    for element_id in (
        "login-view",
        "app-view",
        "login-form",
        "login-error",
        "current-user",
        "logout-btn",
    ):
        assert element_id in app, element_id


def test_styles_define_login_or_app_view_layout() -> None:
    """Prüft, dass die neuen Ansichten im Stylesheet berücksichtigt sind."""
    styles = read_webui_asset("static/styles.css")

    assert re.search(r"#login-view|#app-view|\.login-", styles)


def test_calculator_js_no_longer_claims_login_free_access() -> None:
    """Prüft, dass das Rechner-JS keine login-freie Bedienung mehr behauptet."""
    app = read_webui_asset("static/app.js")

    for marker in ("kein Login", "ohne Login", "keine Anmeldung", "no login"):
        assert marker not in app, marker
    assert "/api/session" in app

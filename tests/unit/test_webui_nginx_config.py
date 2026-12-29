#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_webui_nginx_config.py
# Testing: pytest tests/unit/test_webui_nginx_config.py
# Frameworks: ruff, pytest

"""Vertragstests für services/webui/nginx.conf (TASK-62, RED vor Implementierung).

Statische Text-/Regex-Assertions gemäß Spezifikation, docs/security.md,
docs/observability.md und docs/projekt-start/webui.ok: TLS-Server 8080,
stub_status 8081, OTel-Exporter/Relay, Rate-Limit-Zonen, Security-Header nur
serverweit, Cache-Map, sub_filter-traceparent und die gehärteten OTLP-Locations.
"""

from __future__ import annotations

import re
from typing import Final

import pytest

from tests.unit.webui_contract_helpers import (
    fehlende_token,
    finde_bloecke,
    lies_webui_datei,
)

CONF_PFAD: Final[str] = "services/webui/nginx.conf"
OTLP_SIGNALE: Final[tuple[str, ...]] = ("traces", "metrics", "logs")
PROXY_HEADER: Final[tuple[str, ...]] = (
    "proxy_http_version 1.1;",
    "proxy_set_header Host $host;",
    'proxy_set_header Connection "";',
    "proxy_set_header X-Forwarded-For $remote_addr;",
    "proxy_set_header X-Forwarded-Proto $scheme;",
)
CSP_DIREKTIVEN: Final[tuple[str, ...]] = (
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self'",
    "img-src 'self' data:",
    "connect-src 'self'",
    "font-src 'self'",
    "object-src 'none'",
    "base-uri 'none'",
    "frame-ancestors 'none'",
    "form-action 'self'",
)


def _server_mit(conf: str, listen_token: str) -> str:
    """Liefert den Rumpf des Server-Blocks mit dem gegebenen listen-Token."""
    for _, rumpf in finde_bloecke(conf, r"server\s*"):
        if listen_token in rumpf:
            return rumpf
    pytest.fail(f"Kein Server-Block mit '{listen_token}' gefunden.")


def _location_raempfe(conf: str, kopf_muster: str) -> list[str]:
    """Liefert die Rümpfe aller Locations, deren Kopf auf das Regex passt."""
    return [
        rumpf
        for kopf, rumpf in finde_bloecke(conf, r"location\s+[^{]+")
        if re.fullmatch(kopf_muster, kopf)
    ]


def _einzige_location(conf: str, kopf_muster: str) -> str:
    """Liefert genau einen Location-Rumpf; fehlt er, scheitert der Test."""
    raempfe = _location_raempfe(conf, kopf_muster)
    if not raempfe:
        pytest.fail(f"Location '{kopf_muster}' fehlt in nginx.conf.")
    return raempfe[0]


def test_nginx_grundgeruest() -> None:
    """OTel-Modul, /tmp-Pfade, server_tokens off und Container-Logs sind gesetzt."""
    conf = lies_webui_datei(CONF_PFAD)
    fehlend = fehlende_token(
        conf,
        (
            "load_module modules/ngx_http_otel_module.so;",
            "pid /tmp/nginx.pid;",
            "server_tokens off;",
            "/dev/stdout",
            "/dev/stderr",
        ),
    )
    assert not fehlend, f"Grundgerüst unvollständig: {fehlend}"
    assert re.search(r"\w+_temp_path\s+/tmp/", conf), "Temp-Pfade liegen nicht unter /tmp."


def test_nginx_otel_exporter_und_tracing() -> None:
    """Exporter zeigt auf frontend:4317; Service-Name und Propagate sind gesetzt."""
    conf = lies_webui_datei(CONF_PFAD)
    exporter = finde_bloecke(conf, r"otel_exporter[^{]*")
    assert exporter, "otel_exporter-Block fehlt."
    assert any("endpoint frontend:4317" in rumpf for _, rumpf in exporter)
    fehlend = fehlende_token(
        conf,
        (
            "otel_service_name calculator-webui-nginx;",
            "otel_trace on;",
            "otel_trace_context propagate;",
        ),
    )
    assert not fehlend, f"OTel-Konfiguration unvollständig: {fehlend}"


def test_nginx_tls_server() -> None:
    """Der Hauptserver lauscht mit TLS auf 8080 und nutzt TLSv1.2/1.3."""
    conf = lies_webui_datei(CONF_PFAD)
    rumpf = _server_mit(conf, "listen 8080 ssl;")
    assert re.search(r"ssl_certificate\s+[^;]+\.crt;", rumpf)
    assert re.search(r"ssl_certificate_key\s+[^;]+\.key;", rumpf)
    assert "ssl_protocols TLSv1.2 TLSv1.3;" in rumpf


def test_nginx_stub_status_server() -> None:
    """Port 8081 liefert nur /stub_status, sonst 404, ohne Tracing."""
    conf = lies_webui_datei(CONF_PFAD)
    rumpf = _server_mit(conf, "listen 8081;")
    assert "otel_trace off;" in rumpf
    assert "return 404;" in rumpf
    status = _einzige_location(rumpf, r"location\s+=\s+/stub_status")
    assert "stub_status;" in status


def test_nginx_rate_limit_zonen() -> None:
    """Getrennte Zonen api_limit und otel_limit mit je 30r/s existieren."""
    conf = lies_webui_datei(CONF_PFAD)
    fehlend = fehlende_token(
        conf,
        (
            "limit_req_zone $binary_remote_addr zone=api_limit:1m rate=30r/s;",
            "limit_req_zone $binary_remote_addr zone=otel_limit:1m rate=30r/s;",
        ),
    )
    assert not fehlend, f"Rate-Limit-Zonen fehlen: {fehlend}"


def test_nginx_api_location() -> None:
    """/api/ proxyt zum Frontend, mit Limit 429 und den Forwarded-Headern."""
    conf = lies_webui_datei(CONF_PFAD)
    rumpf = _einzige_location(conf, r"location\s+(=\s+)?/api/")
    fehlend = fehlende_token(
        rumpf,
        (
            "proxy_pass http://frontend:8000/api/;",
            "limit_req zone=api_limit burst=60 nodelay;",
            "limit_req_status 429;",
            *PROXY_HEADER,
        ),
    )
    assert not fehlend, f"/api/-Location unvollständig: {fehlend}"


@pytest.mark.parametrize("signal", OTLP_SIGNALE)
def test_nginx_otlp_locations(signal: str) -> None:
    """Jeder OTLP-Pfad: nur POST, 256k, otel_limit, ohne Tracing, zum Frontend."""
    conf = lies_webui_datei(CONF_PFAD)
    rumpf = _einzige_location(
        conf, rf"location\s+(=\s+/otel/v1/{signal}|~\s*\^/otel/v1/{signal}\$?)"
    )
    fehlend = fehlende_token(
        rumpf,
        (
            "otel_trace off;",
            "otel_trace_context ignore;",
            "client_max_body_size 256k;",
            "limit_req zone=otel_limit burst=60 nodelay;",
            "limit_req_status 429;",
            "proxy_pass http://frontend:8000;",
            *PROXY_HEADER,
        ),
    )
    assert not fehlend, f"OTLP-Location {signal} unvollständig: {fehlend}"
    assert re.search(r"limit_except\s+POST\s*\{[^}]*deny\s+all;", rumpf)


def test_nginx_auth_pfad_verboten() -> None:
    """/auth/ ist am Gateway nicht erreichbar (404, ohne Tracing)."""
    conf = lies_webui_datei(CONF_PFAD)
    rumpf = _einzige_location(conf, r"location\s+\^~\s+/auth/")
    fehlend = fehlende_token(
        rumpf, ("return 404;", "otel_trace off;", "otel_trace_context ignore;")
    )
    assert not fehlend, f"/auth/-Location unvollständig: {fehlend}"


def test_nginx_otel_catchall_nach_otlp() -> None:
    """Sonstige /otel/-Pfade liefern 404 — der Catchall steht nach den OTLP-Locations."""
    conf = lies_webui_datei(CONF_PFAD)
    catchall = re.search(r"location\s+~\s+\^/otel/\s*\{", conf)
    assert catchall is not None, "otel-Catchall-Location fehlt."
    rumpf = _einzige_location(conf, r"location\s+~\s+\^/otel/")
    assert "return 404;" in rumpf
    for signal in OTLP_SIGNALE:
        otlp = re.search(rf"location\s+[=~]+\s*\^?/otel/v1/{signal}", conf)
        assert otlp is not None and otlp.start() < catchall.start(), (
            f"Catchall steht vor der OTLP-Location {signal}."
        )


def test_nginx_healthz() -> None:
    """/healthz antwortet lokal mit 200 ok, ohne Log und Tracing."""
    conf = lies_webui_datei(CONF_PFAD)
    rumpf = _einzige_location(conf, r"location\s+=\s+/healthz")
    fehlend = fehlende_token(
        rumpf,
        ("otel_trace off;", "otel_trace_context ignore;", "access_log off;", 'return 200 "ok\\n";'),
    )
    assert not fehlend, f"/healthz-Location unvollständig: {fehlend}"


def test_nginx_root_location_sub_filter() -> None:
    """location / injiziert den traceparent per sub_filter und deaktiviert Caching-Validator."""
    conf = lies_webui_datei(CONF_PFAD)
    rumpf = _einzige_location(conf, r"location\s+/")
    fehlend = fehlende_token(
        rumpf,
        (
            "etag off;",
            "if_modified_since off;",
            "sub_filter_once on;",
            "try_files $uri $uri/ =404;",
            '\'<meta name="otel-traceparent" content="">\'',
            'content="00-$otel_trace_id-$otel_span_id-01"',
        ),
    )
    assert not fehlend, f"location / unvollständig: {fehlend}"
    assert "sub_filter" in rumpf


def test_nginx_static_assets_und_root() -> None:
    """Statische Assets: try_files =404 ohne Tracing; root/index im TLS-Server."""
    conf = lies_webui_datei(CONF_PFAD)
    server = _server_mit(conf, "listen 8080 ssl;")
    fehlend = fehlende_token(server, ("root /usr/share/nginx/html;", "index index.html;"))
    assert not fehlend, f"root/index fehlen: {fehlend}"
    assets = [
        rumpf for kopf, rumpf in finde_bloecke(conf, r"location\s+[^{]+") if "/static/" in kopf
    ]
    assert assets, "Location für /static/ fehlt."
    for rumpf in assets:
        fehlend = fehlende_token(
            rumpf, ("try_files $uri =404;", "otel_trace off;", "otel_trace_context ignore;")
        )
        assert not fehlend, f"/static/-Location unvollständig: {fehlend}"


def test_nginx_security_header_nur_serverweit() -> None:
    """Security-Header stehen im Server-Block; keine add_header in Locations."""
    conf = lies_webui_datei(CONF_PFAD)
    server = _server_mit(conf, "listen 8080 ssl;")
    fehlend = fehlende_token(
        server,
        (
            'X-Content-Type-Options "nosniff"',
            'X-Frame-Options "DENY"',
            'Referrer-Policy "no-referrer"',
            "Permissions-Policy",
            *CSP_DIREKTIVEN,
        ),
    )
    assert not fehlend, f"Security-Header fehlen: {fehlend}"
    for kopf, rumpf in finde_bloecke(server, r"location\s+[^{]+"):
        assert "add_header" not in rumpf, f"add_header in {kopf} verboten."


def test_nginx_cache_control_map() -> None:
    """Cache-Control kommt aus einer map: no-store/no-cache, leer für api/otel."""
    conf = lies_webui_datei(CONF_PFAD)
    maps = finde_bloecke(conf, r"map\s+\$\w+\s+\$\w+\s*")
    assert maps, "map-Direktive für Cache-Control fehlt."
    passende = [
        rumpf
        for _, rumpf in maps
        if re.search(r"no-store|no-cache", rumpf) and "api" in rumpf and "otel" in rumpf
    ]
    assert passende and '""' in passende[0], (
        "map ohne no-store/no-cache bzw. Leerwert für api/otel."
    )
    assert re.search(r"add_header\s+Cache-Control\s+\$", conf), (
        "Cache-Control nutzt keine Variable."
    )


def test_nginx_keine_manuellen_trace_header() -> None:
    """traceparent/tracestate werden nicht manuell gesetzt (otel_trace_context propagiert)."""
    conf = lies_webui_datei(CONF_PFAD)
    assert not re.search(r"proxy_set_header\s+trace(parent|state)\b", conf)


def test_nginx_keine_rohen_ip_adressen() -> None:
    """Die Konfiguration nennt keine rohen IPv4-Adressen (nur Dienstnamen)."""
    conf = lies_webui_datei(CONF_PFAD)
    assert not re.search(r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b", conf)

"use strict";

/* Best-Effort-Browser-Telemetrie (TASK-62): OTLP/HTTP an das Frontend-Gateway.
   Jeder Export fängt Fehler ab (catch) und blockiert die UI nie. */

function zufallsHex(laenge) {
  const bytes = new Uint8Array(laenge);
  crypto.getRandomValues(bytes);
  let hex = "";
  for (const byte of bytes) {
    hex += byte.toString(16).padStart(2, "0");
  }
  return hex;
}

function neuesTraceparent() {
  const traceId = zufallsHex(16);
  const spanId = zufallsHex(8);
  return "00-" + traceId + "-" + spanId + "-01";
}

function aktuellesTraceparent() {
  const meta = document.querySelector('meta[name="otel-traceparent"]');
  const vorhanden = meta && meta.content ? meta.content : "";
  return vorhanden || neuesTraceparent();
}

function tracedFetch(url, optionen) {
  const opt = optionen || {};
  const kopf = { traceparent: aktuellesTraceparent(), ...(opt.headers || {}) };
  return fetch(url, { ...opt, headers: kopf });
}

function serviceAttribut() {
  return {
    key: "service.name",
    value: { stringValue: "calculator-webui-browser" },
  };
}

function httpAttribute(name, wert) {
  return { key: name, value: wert };
}

function baueSpan(record) {
  const traceparent = record.traceparent;
  return {
    traceId: traceparent.split("-")[1] || "",
    spanId: traceparent.split("-")[2] || "",
    name: "http.request",
    kind: 2,
    startTimeUnixNano: String(record.startzeit),
    endTimeUnixNano: String(record.endzeit),
    attributes: [
      httpAttribute("http.request.method", { stringValue: record.methode }),
      httpAttribute("url.path", { stringValue: record.pfad }),
      httpAttribute("http.response.status_code", { intValue: record.status }),
    ],
    status: { code: 1 },
  };
}

function exportiereTraces(records) {
  const payload = {
    resourceSpans: [
      {
        resource: { attributes: [serviceAttribut()] },
        scopeSpans: [
          {
            scope: { name: "calculator-webui-browser" },
            spans: records.map(baueSpan),
          },
        ],
      },
    ],
  };
  fetch("/otel/v1/traces", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  }).catch(function () {});
}

function exportiereMetrik(dauerMs) {
  const datenpunkt = {
    timeUnixNano: String(Date.now() * 1000000),
    asDouble: dauerMs,
  };
  const payload = {
    resourceMetrics: [
      {
        resource: { attributes: [serviceAttribut()] },
        scopeMetrics: [
          {
            metrics: [
              {
                name: "webui.interaction.duration_ms",
                unit: "ms",
                sum: {
                  dataPoints: [datenpunkt],
                  aggregationTemporality: 2,
                  isMonotonic: false,
                },
              },
            ],
          },
        ],
      },
    ],
  };
  fetch("/otel/v1/metrics", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  }).catch(function () {});
}

function exportiereLogs() {
  const traceparent = aktuellesTraceparent();
  const teile = traceparent.split("-");
  const logRecord = {
    timeUnixNano: String(Date.now() * 1000000),
    severityNumber: 9,
    body: { stringValue: "browser-log" },
    traceId: teile[1] || "",
    spanId: teile[2] || "",
  };
  const payload = {
    resourceLogs: [
      {
        resource: { attributes: [serviceAttribut()] },
        scopeLogs: [
          {
            scope: { name: "calculator-webui-browser" },
            logRecords: [logRecord],
          },
        ],
      },
    ],
  };
  fetch("/otel/v1/logs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  }).catch(function () {});
}

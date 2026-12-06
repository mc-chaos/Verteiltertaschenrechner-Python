const SERVICE_NAME = "calculator-webui-browser";
const TRACEPARENT_PATTERN = /^([0-9a-f]{2})-([0-9a-f]{32})-([0-9a-f]{16})-([0-9a-f]{2})$/;
const ZERO_TRACE_ID = "0".repeat(32);
const ZERO_SPAN_ID = "0".repeat(16);

function randomHex(byteLength) {
  const bytes = new Uint8Array(byteLength);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

function unixNanoNow() {
  return (BigInt(Date.now()) * 1_000_000n).toString();
}

export function createTraceContext(parentContext = null) {
  const traceId = parentContext?.traceId || randomHex(16);
  const spanId = randomHex(8);
  const parentSpanId = parentContext?.parentSpanId || "";
  const traceparent = `00-${traceId}-${spanId}-01`;
  return { traceId, spanId, parentSpanId, traceparent };
}

export function readInitialPageTraceContext(doc = document) {
  const meta = doc.querySelector('meta[name="otel-traceparent"]');
  const content = (meta?.getAttribute("content") || "").trim().toLowerCase();
  if (!content) {
    return null;
  }

  const match = TRACEPARENT_PATTERN.exec(content);
  if (!match) {
    return null;
  }

  const [, version, traceId, spanId] = match;
  if (version === "ff" || traceId === ZERO_TRACE_ID || spanId === ZERO_SPAN_ID) {
    return null;
  }

  return { traceId, parentSpanId: spanId };
}

function buildBrowserSpan(
  { traceId, spanId, parentSpanId },
  name,
  startTimeUnixNano,
  endTimeUnixNano,
  kind = 3,
  options = {},
) {
  const span = {
    traceId,
    spanId,
    name,
    kind,
    startTimeUnixNano,
    endTimeUnixNano,
    attributes: options.attributes || [],
    droppedAttributesCount: 0,
    events: [],
    droppedEventsCount: 0,
    links: [],
    droppedLinksCount: 0,
    status: options.status || {},
  };
  if (parentSpanId) {
    span.parentSpanId = parentSpanId;
  }
  return span;
}

async function exportBrowserSpans(traceparent, spans) {
  const body = JSON.stringify({
    resourceSpans: [
      {
        resource: {
          attributes: [
            {
              key: "service.name",
              value: { stringValue: SERVICE_NAME },
            },
          ],
        },
        scopeSpans: [
          {
            scope: { name: SERVICE_NAME },
            spans,
          },
        ],
      },
    ],
  });

  const response = await fetch("/otel/v1/traces", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      traceparent,
    },
    body,
    keepalive: true,
  });

  if (!response.ok) {
    throw new Error("Der Browser-Span wurde nicht angenommen.");
  }
}

async function exportBrowserSpan(
  context,
  name,
  startTimeUnixNano,
  endTimeUnixNano,
  kind = 3,
) {
  await exportBrowserSpans(
    context.traceparent,
    [buildBrowserSpan(context, name, startTimeUnixNano, endTimeUnixNano, kind)],
  );
}

export function exportBrowserMetric(name, value, attributes = []) {
  const body = JSON.stringify({
    resourceMetrics: [
      {
        resource: {
          attributes: [
            {
              key: "service.name",
              value: { stringValue: SERVICE_NAME },
            },
          ],
        },
        scopeMetrics: [
          {
            scope: { name: SERVICE_NAME },
            metrics: [
              {
                name,
                unit: "ms",
                gauge: {
                  dataPoints: [
                    {
                      asDouble: value,
                      timeUnixNano: unixNanoNow(),
                      attributes,
                    },
                  ],
                },
              },
            ],
          },
        ],
      },
    ],
  });

  return fetch("/otel/v1/metrics", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body,
    keepalive: true,
  }).catch(() => undefined);
}

export function exportBrowserLog(
  severityText,
  severityNumber,
  bodyText,
  traceContext = null,
) {
  const logRecord = {
    timeUnixNano: unixNanoNow(),
    severityNumber,
    severityText,
    body: { stringValue: bodyText },
  };
  if (traceContext?.traceId) {
    logRecord.traceId = traceContext.traceId;
  }
  if (traceContext?.spanId) {
    logRecord.spanId = traceContext.spanId;
  }

  const body = JSON.stringify({
    resourceLogs: [
      {
        resource: {
          attributes: [
            {
              key: "service.name",
              value: { stringValue: SERVICE_NAME },
            },
          ],
        },
        scopeLogs: [
          {
            scope: { name: SERVICE_NAME },
            logRecords: [logRecord],
          },
        ],
      },
    ],
  });

  return fetch("/otel/v1/logs", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body,
    keepalive: true,
  }).catch(() => undefined);
}

function describeRequest(input, options) {
  const method = (
    options.method || (typeof input === "object" && input?.method) || "GET"
  ).toUpperCase();
  let path = "";
  try {
    const url = new URL(typeof input === "string" ? input : input.url, "http://localhost");
    path = url.pathname;
  } catch {
    path = typeof input === "string" ? input : "";
  }
  return { method, path };
}

function httpAttributes(method, path) {
  return [
    { key: "http.request.method", value: { stringValue: method } },
    { key: "url.path", value: { stringValue: path } },
  ];
}

function statusCodeAttribute(status) {
  return { key: "http.response.status_code", value: { intValue: String(status) } };
}

export async function withInteractionSpan(name, fn, parentContext = null) {
  const context = createTraceContext(parentContext);
  const startTimeUnixNano = unixNanoNow();
  const pendingSpans = [];
  const interactionContext = {
    traceId: context.traceId,
    parentSpanId: context.spanId,
    pendingSpans,
  };

  try {
    return await fn(interactionContext);
  } finally {
    const endTimeUnixNano = unixNanoNow();
    const interactionSpan = buildBrowserSpan(
      context,
      name,
      startTimeUnixNano,
      endTimeUnixNano,
      1,
    );
    void exportBrowserSpans(context.traceparent, [interactionSpan, ...pendingSpans]).catch(
      () => undefined,
    );

    const durationMs =
      Number(BigInt(endTimeUnixNano) - BigInt(startTimeUnixNano)) / 1_000_000;
    void exportBrowserMetric("webui.interaction.duration_ms", durationMs, [
      { key: "interaction.name", value: { stringValue: name } },
    ]);
    void exportBrowserLog(
      "INFO",
      9,
      `Interaktion ${name} abgeschlossen`,
      { traceId: context.traceId, spanId: context.spanId },
    );
  }
}

export async function tracedFetch(
  input,
  options = {},
  spanName = "webui.request",
  parentContext = null,
) {
  const context = createTraceContext(parentContext);
  const headers = new Headers(options.headers);
  headers.set("traceparent", context.traceparent);
  const startTimeUnixNano = unixNanoNow();
  const { method, path } = describeRequest(input, options);
  const attributes = httpAttributes(method, path);
  let response = null;

  try {
    response = await fetch(input, { ...options, headers });
    attributes.push(statusCodeAttribute(response.status));
    return response;
  } finally {
    const endTimeUnixNano = unixNanoNow();
    const span = buildBrowserSpan(
      context,
      spanName,
      startTimeUnixNano,
      endTimeUnixNano,
      3,
      {
        attributes,
        status: { code: response && response.ok ? 1 : 2 },
      },
    );

    if (parentContext?.pendingSpans) {
      parentContext.pendingSpans.push(span);
    } else {
      void exportBrowserSpans(context.traceparent, [span]).catch(() => undefined);
    }
  }
}

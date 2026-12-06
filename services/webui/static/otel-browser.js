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

async function exportBrowserSpan(
  { traceId, spanId, parentSpanId, traceparent },
  name,
  startTimeUnixNano,
  endTimeUnixNano,
  kind = 3,
) {
  const span = {
    traceId,
    spanId,
    name,
    kind,
    startTimeUnixNano,
    endTimeUnixNano,
    attributes: [],
    droppedAttributesCount: 0,
    events: [],
    droppedEventsCount: 0,
    links: [],
    droppedLinksCount: 0,
    status: {},
  };
  if (parentSpanId) {
    span.parentSpanId = parentSpanId;
  }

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
            spans: [span],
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

export async function withInteractionSpan(name, fn, parentContext = null) {
  const context = createTraceContext(parentContext);
  const startTimeUnixNano = unixNanoNow();

  try {
    return await fn({ traceId: context.traceId, parentSpanId: context.spanId });
  } finally {
    const endTimeUnixNano = unixNanoNow();
    void exportBrowserSpan(
      context,
      name,
      startTimeUnixNano,
      endTimeUnixNano,
      1,
    ).catch(() => undefined);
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

  try {
    return await fetch(input, { ...options, headers });
  } finally {
    const endTimeUnixNano = unixNanoNow();
    void exportBrowserSpan(
      context,
      spanName,
      startTimeUnixNano,
      endTimeUnixNano,
    ).catch(() => undefined);
  }
}

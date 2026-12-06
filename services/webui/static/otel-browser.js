const SERVICE_NAME = "calculator-webui-browser";

function randomHex(byteLength) {
  const bytes = new Uint8Array(byteLength);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

function unixNanoNow() {
  return (BigInt(Date.now()) * 1_000_000n).toString();
}

export function createTraceContext() {
  const traceId = randomHex(16);
  const spanId = randomHex(8);
  const traceparent = `00-${traceId}-${spanId}-01`;
  return { traceId, spanId, traceparent };
}

async function exportBrowserSpan(
  { traceId, spanId, traceparent },
  name,
  startTimeUnixNano,
  endTimeUnixNano,
) {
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
            spans: [
              {
                traceId,
                spanId,
                name,
                kind: 3,
                startTimeUnixNano,
                endTimeUnixNano,
                attributes: [],
                droppedAttributesCount: 0,
                events: [],
                droppedEventsCount: 0,
                links: [],
                droppedLinksCount: 0,
                status: {},
              },
            ],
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

export async function tracedFetch(input, options = {}, spanName = "webui.request") {
  const { traceId, spanId, traceparent } = createTraceContext();
  const headers = new Headers(options.headers);
  headers.set("traceparent", traceparent);
  const startTimeUnixNano = unixNanoNow();

  try {
    return await fetch(input, { ...options, headers });
  } finally {
    const endTimeUnixNano = unixNanoNow();
    void exportBrowserSpan(
      { traceId, spanId, traceparent },
      spanName,
      startTimeUnixNano,
      endTimeUnixNano,
    ).catch(() => undefined);
  }
}

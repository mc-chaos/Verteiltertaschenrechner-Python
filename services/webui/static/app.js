import {
  exportBrowserLog,
  readInitialPageTraceContext,
  tracedFetch,
  withInteractionSpan,
} from "/otel-browser.js";

const ZERO_DIVISOR_MESSAGE = "Null ist als Divisor nicht erlaubt.";
const DECIMAL_PATTERN = /^[+-]?(?:\d+(?:\.\d{1,10})?|\.\d{1,10})$/;
const MAX_ABSOLUTE_OPERAND = 1e12;

const calculatorForm = document.getElementById("calculator-form");
const operandA = document.getElementById("operand-a");
const operator = document.getElementById("operator");
const operandB = document.getElementById("operand-b");
const calculateButton = document.getElementById("calculate-btn");
const calculateLabel = document.getElementById("calculate-label");
const currentResult = document.getElementById("current-result");
const errorBanner = document.getElementById("error-banner");
const recordsBody = document.getElementById("records-body");
const recordsEmpty = document.getElementById("records-empty");

let isLoading = false;

function normalizeDecimal(value) {
  return value.trim().replace(",", ".");
}

function showError(message) {
  errorBanner.textContent = message;
  errorBanner.hidden = false;
}

function clearError() {
  errorBanner.textContent = "";
  errorBanner.hidden = true;
}

function isZeroDivision() {
  return (
    operator.value === "/" &&
    operandB.value.trim() !== "" &&
    Number(normalizeDecimal(operandB.value)) === 0
  );
}

function updateZeroDivisionGuard() {
  const blocked = isZeroDivision();
  calculateButton.disabled = blocked || isLoading;
  operandB.setAttribute("aria-invalid", String(blocked));

  if (blocked) {
    showError(ZERO_DIVISOR_MESSAGE);
  } else if (errorBanner.textContent === ZERO_DIVISOR_MESSAGE) {
    clearError();
  }

  return blocked;
}

function validateOperand(input, label) {
  const normalized = normalizeDecimal(input.value);

  if (!DECIMAL_PATTERN.test(normalized)) {
    input.setAttribute("aria-invalid", "true");
    input.focus();
    showError(`${label} muss eine Dezimalzahl mit höchstens zehn Nachkommastellen sein.`);
    return null;
  }

  const numericValue = Number(normalized);
  if (!Number.isFinite(numericValue) || Math.abs(numericValue) > MAX_ABSOLUTE_OPERAND) {
    input.setAttribute("aria-invalid", "true");
    input.focus();
    showError(`${label} muss zwischen −1 Billion und +1 Billion liegen.`);
    return null;
  }

  input.setAttribute("aria-invalid", "false");
  return normalized;
}

function setLoading(loading) {
  isLoading = loading;
  calculateButton.setAttribute("aria-busy", String(loading));
  calculateLabel.textContent = loading ? "Berechnung läuft …" : "Berechnen";
  updateZeroDivisionGuard();
}

function apiErrorMessage(payload, fallback) {
  if (payload && typeof payload.detail === "string") {
    return payload.detail;
  }
  return fallback;
}

function formatTimestamp(timestamp) {
  const date = new Date(timestamp);
  if (Number.isNaN(date.getTime())) {
    return "Zeitpunkt unbekannt";
  }

  return new Intl.DateTimeFormat("de-DE", {
    dateStyle: "short",
    timeStyle: "medium",
  }).format(date);
}

function renderRecord(item, index) {
  const row = document.createElement("li");
  row.className = "record-row";

  const recordIndex = document.createElement("span");
  recordIndex.className = "record-index";
  recordIndex.textContent = String(index + 1).padStart(2, "0");

  const timestamp = document.createElement("time");
  timestamp.className = "record-time";
  timestamp.dateTime = item.created_at;
  timestamp.textContent = formatTimestamp(item.created_at);

  const expression = document.createElement("span");
  expression.className = "record-expression";
  expression.textContent = `${item.operand_a} ${item.operator} ${item.operand_b}`;

  const result = document.createElement("strong");
  result.className = "record-result";
  result.textContent = `= ${item.result}`;

  row.append(recordIndex, timestamp, expression, result);
  return row;
}

async function loadRecentRecords(parentContext = null) {
  recordsBody.setAttribute("aria-busy", "true");
  if (recordsBody.childElementCount === 0) {
    recordsEmpty.textContent = "Berechnungen werden geladen …";
    recordsEmpty.hidden = false;
  }

  try {
    const response = await tracedFetch(
        "/api/history",
        { method: "GET" },
        "records.load",
        parentContext,
    );
    let data = null;
    try {
      data = await response.json();
    } catch {
      data = null;
    }

    if (!response.ok || !data || !Array.isArray(data.items)) {
      throw new Error("Ungültige Antwort beim Laden der Berechnungen.");
    }

    const rows = data.items.slice(0, 10).map(renderRecord);
    recordsBody.replaceChildren(...rows);
    recordsEmpty.hidden = rows.length > 0;
    recordsEmpty.textContent = "Noch keine Berechnungen vorhanden.";
  } catch {
    if (recordsBody.childElementCount === 0) {
      recordsEmpty.textContent = "Berechnungen sind momentan nicht verfügbar.";
      recordsEmpty.hidden = false;
    }
    showError("Die letzten Berechnungen konnten nicht geladen werden.");
  } finally {
    recordsBody.setAttribute("aria-busy", "false");
  }
}

calculatorForm.addEventListener("submit", async (event) => {
  event.preventDefault();

  if (isLoading) {
    return;
  }

  if (updateZeroDivisionGuard()) {
    operandB.focus();
    return;
  }

  const normalizedA = validateOperand(operandA, "Der erste Wert");
  if (normalizedA === null) {
    return;
  }
  const normalizedB = validateOperand(operandB, "Der zweite Wert");
  if (normalizedB === null) {
    return;
  }

  clearError();
  setLoading(true);

  try {
    await withInteractionSpan("ui.calculate", async (calcCtx) => {
      const response = await tracedFetch("/api/calculate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          operand_a: normalizedA,
          operator: operator.value,
          operand_b: normalizedB,
        }),
      }, "calculator.calculate", calcCtx);

      let data = null;
      try {
        data = await response.json();
      } catch {
        data = null;
      }

      if (!response.ok) {
        const message = apiErrorMessage(data, "Die Berechnung konnte nicht ausgeführt werden.");
        showError(message);
        void exportBrowserLog("WARN", 13, message, {
          traceId: calcCtx.traceId,
          spanId: calcCtx.parentSpanId,
        });
        return;
      }
      if (!data || data.result === undefined || data.result === null) {
        const message = "Die Berechnung hat kein gültiges Ergebnis geliefert.";
        showError(message);
        void exportBrowserLog("WARN", 13, message, {
          traceId: calcCtx.traceId,
          spanId: calcCtx.parentSpanId,
        });
        return;
      }

      currentResult.textContent = String(data.result);
      await loadRecentRecords(calcCtx);
    });
  } catch {
    const message = "Der Rechendienst ist momentan nicht erreichbar.";
    showError(message);
    void exportBrowserLog("WARN", 13, message);
  } finally {
    setLoading(false);
  }
});

operandA.addEventListener("input", () => {
  operandA.setAttribute("aria-invalid", "false");
});

operandB.addEventListener("input", updateZeroDivisionGuard);
operator.addEventListener("change", updateZeroDivisionGuard);

document.addEventListener("DOMContentLoaded", () => {
  updateZeroDivisionGuard();
  void loadRecentRecords(readInitialPageTraceContext());
});

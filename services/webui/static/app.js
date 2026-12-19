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
const loginView = document.getElementById("login-view");
const appView = document.getElementById("app-view");
const loginForm = document.getElementById("login-form");
const loginUsername = document.getElementById("login-username");
const loginPassword = document.getElementById("login-password");
const loginError = document.getElementById("login-error");
const currentUser = document.getElementById("current-user");
const logoutButton = document.getElementById("logout-btn");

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

function readCookie(name) {
  const prefix = `${name}=`;
  for (const entry of document.cookie.split(";")) {
    const cookie = entry.trim();
    if (cookie.startsWith(prefix)) {
      return decodeURIComponent(cookie.slice(prefix.length));
    }
  }
  return "";
}

function csrfHeaders() {
  const token = readCookie("calc_csrf");
  return token ? { "X-CSRF-Token": token } : {};
}

function showLoginError(message) {
  loginError.textContent = message;
  loginError.hidden = false;
}

function showLoginView() {
  loginView.hidden = false;
  appView.hidden = true;
  loginPassword.value = "";
  loginError.textContent = "";
  loginError.hidden = true;
}

function showAppView(user) {
  currentUser.textContent = `${user.name} · ${user.role}`;
  loginView.hidden = true;
  appView.hidden = false;
  void loadRecentRecords(readInitialPageTraceContext());
}

async function initializeSession() {
  try {
    const response = await tracedFetch(
      "/api/session",
      { method: "GET" },
      "session.load",
      readInitialPageTraceContext(),
    );

    if (response.status === 401) {
      showLoginView();
      return;
    }

    let data = null;
    try {
      data = await response.json();
    } catch {
      data = null;
    }

    if (!response.ok || !data || !data.user) {
      showLoginView();
      return;
    }

    showAppView(data.user);
  } catch {
    showLoginView();
  }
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

function nonEmptyString(value) {
  return typeof value === "string" && value.trim() !== "" ? value : "";
}

function validationEntryMessage(entry) {
  if (typeof entry === "string") {
    return entry.trim();
  }
  if (!entry || typeof entry !== "object") {
    return "";
  }

  const loc = Array.isArray(entry.loc)
    ? entry.loc
      .filter((part) => part !== "body" && part !== "query")
      .map((part) => String(part))
    : [];
  const fieldPath = loc.join(".");
  const message = nonEmptyString(entry.msg);

  if (fieldPath !== "" && message !== "") {
    return `${fieldPath}: ${message}`;
  }
  return message !== "" ? message : fieldPath;
}

function apiErrorMessage(payload, fallback) {
  if (!payload || typeof payload !== "object") {
    return fallback;
  }

  const detail = payload.detail;
  const detailText = nonEmptyString(detail);
  if (detailText !== "") {
    return detailText;
  }

  if (Array.isArray(detail)) {
    const messages = detail.map(validationEntryMessage).filter((message) => message !== "");
    if (messages.length > 0) {
      return messages.join("; ");
    }
  }

  const error = payload.error;
  if (error && typeof error === "object") {
    const errorDetail = nonEmptyString(error.detail);
    if (errorDetail !== "") {
      return errorDetail;
    }
    const errorMessage = nonEmptyString(error.message);
    if (errorMessage !== "") {
      return errorMessage;
    }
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

    if (response.status === 401) {
      showLoginView();
      return;
    }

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
        headers: { "Content-Type": "application/json", ...csrfHeaders() },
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

      if (response.status === 401) {
        showLoginView();
        return;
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

loginForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  loginError.textContent = "";
  loginError.hidden = true;

  const username = loginUsername.value.trim();
  const password = loginPassword.value;
  if (username === "" || password === "") {
    showLoginError("Bitte Benutzername und Passwort eingeben.");
    return;
  }

  try {
    const response = await tracedFetch("/api/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }),
    }, "session.login", readInitialPageTraceContext());

    let data = null;
    try {
      data = await response.json();
    } catch {
      data = null;
    }

    if (response.status === 401) {
      showLoginError("Anmeldung fehlgeschlagen. Bitte Benutzername und Passwort prüfen.");
      return;
    }
    if (response.status === 429) {
      const retryAfter = response.headers.get("Retry-After");
      showLoginError(
        retryAfter
          ? `Zu viele Anmeldeversuche. Bitte in ${retryAfter} Sekunden erneut versuchen.`
          : "Zu viele Anmeldeversuche. Bitte später erneut versuchen.",
      );
      return;
    }
    if (!response.ok || !data || !data.user) {
      showLoginError(apiErrorMessage(data, "Die Anmeldung ist fehlgeschlagen."));
      return;
    }

    loginPassword.value = "";
    showAppView(data.user);
  } catch {
    showLoginError("Der Anmeldedienst ist momentan nicht erreichbar.");
  }
});

logoutButton.addEventListener("click", async () => {
  logoutButton.disabled = true;
  try {
    await tracedFetch("/api/logout", {
      method: "POST",
      headers: csrfHeaders(),
    }, "session.logout", readInitialPageTraceContext());
  } catch {
    // Ohne Serverbestätigung bleibt nur die lokale Rückkehr zur Anmeldung.
  } finally {
    logoutButton.disabled = false;
    currentUser.textContent = "";
    showLoginView();
  }
});

document.addEventListener("DOMContentLoaded", () => {
  updateZeroDivisionGuard();
  void initializeSession();
});

"use strict";

/* Vertrag der Browser-API des Frontend-BFF (TASK-62). */
const SESSION_ENDPOINT = "/api/session";
const LOGIN_ENDPOINT = "/api/login";
const LOGOUT_ENDPOINT = "/api/logout";
const CALCULATE_ENDPOINT = "/api/calculate";
const HISTORY_ENDPOINT = "/api/history";
const ADMIN_USERS_ENDPOINT = "/api/admin/users";

const ZEIT_FORMAT = new Intl.DateTimeFormat("de-DE", {
  dateStyle: "medium",
  timeStyle: "short",
});

function liesCsrfToken() {
  const kuchen = document.cookie.split(";");
  for (const roh of kuchen) {
    const teile = roh.trim().split("=");
    if (teile[0] === "calc_csrf") {
      return decodeURIComponent(teile[1] || "");
    }
  }
  return "";
}

async function apiFetch(url, optionen) {
  const opt = optionen || {};
  const kopf = { ...(opt.headers || {}) };
  if (opt.method && opt.method !== "GET") {
    kopf["X-CSRF-Token"] = liesCsrfToken();
  }
  if (opt.body) {
    kopf["Content-Type"] = "application/json";
  }
  return tracedFetch(url, { ...opt, headers: kopf });
}

function fehlerText(status) {
  switch (status) {
    case 401:
      return "Nicht angemeldet.";
    case 403:
      return "Zugriff verweigert.";
    case 422:
      return "Ungültige Eingabe.";
    case 429:
      return "Zu viele Anfragen. Bitte erneut versuchen.";
    case 502:
      return "Der Dienst ist nicht erreichbar.";
    case 503:
      return "Der Dienst ist derzeit überlastet.";
    case 504:
      return "Zeitüberschreitung. Bitte erneut versuchen.";
    default:
      return "Unerwarteter Fehler.";
  }
}

function leseRetryAfter(antwort) {
  const wert = antwort.headers.get("retry-after");
  if (wert) {
    const sekunden = Number.parseInt(wert, 10);
    if (!Number.isNaN(sekunden)) {
      return sekunden;
    }
  }
  return null;
}

function zeigeFehler(element, meldung) {
  element.textContent = meldung;
}

function normalisiereOperand(wert) {
  return wert.replace(",", ".");
}

function istNull(wert) {
  const normalisiert = normalisiereOperand(wert).trim();
  if (normalisiert === "") {
    return false;
  }
  return Number(normalisiert) === 0;
}

function liesMetaTraceparent() {
  const meta = document.querySelector('meta[name="otel-traceparent"]');
  return meta && meta.content ? meta.content : "";
}

function exportiereBrowserTelemetrie(methode, pfad, status, startzeit) {
  const endzeit = Date.now();
  exportiereMetrik(endzeit - startzeit);
  exportiereTraces([
    {
      traceparent: liesMetaTraceparent(),
      methode: methode,
      pfad: pfad,
      status: status,
      startzeit: startzeit * 1000000,
      endzeit: endzeit * 1000000,
    },
  ]);
  exportiereLogs();
}

function zeigeAnmeldung() {
  document.getElementById("login-view").hidden = false;
  document.getElementById("app-view").hidden = true;
  document.getElementById("admin-view").hidden = true;
}

function zeigeApp(nutzer) {
  document.getElementById("login-view").hidden = true;
  document.getElementById("app-view").hidden = false;
  document.getElementById("current-user").textContent =
    "Angemeldet als " + nutzer.name;
  if (nutzer.role === "admin") {
    document.getElementById("admin-view").hidden = false;
    ladeAdminNutzer();
  } else {
    document.getElementById("admin-view").hidden = true;
  }
  ladeVerlauf();
}

function erzeugeRecordZeile(record) {
  const zeile = document.createElement("li");
  zeile.className = "record-row";

  const zeit = document.createElement("time");
  zeit.className = "record-time";
  zeit.dateTime = record.created_at;
  zeit.textContent = ZEIT_FORMAT.format(new Date(record.created_at));

  const ausdruck = document.createElement("span");
  ausdruck.className = "record-expression";
  ausdruck.textContent =
    record.operand_a + " " + record.operator + " " + record.operand_b;

  const ergebnis = document.createElement("span");
  ergebnis.className = "record-result";
  ergebnis.textContent = record.result;

  zeile.append(zeit, ausdruck, ergebnis);
  return zeile;
}

async function ladeSession() {
  const antwort = await apiFetch(SESSION_ENDPOINT);
  if (antwort.status === 401) {
    zeigeAnmeldung();
    return;
  }
  if (!antwort.ok) {
    zeigeFehler(
      document.getElementById("login-error"),
      fehlerText(antwort.status),
    );
    return;
  }
  const daten = await antwort.json();
  zeigeApp(daten.user);
}

async function ladeVerlauf() {
  const antwort = await apiFetch(HISTORY_ENDPOINT);
  const koerper = document.getElementById("records-body");
  const leer = document.getElementById("records-empty");
  if (!antwort.ok) {
    zeigeFehler(document.getElementById("error-banner"), fehlerText(antwort.status));
    koerper.replaceChildren();
    leer.hidden = true;
    return;
  }
  const daten = await antwort.json();
  koerper.replaceChildren();
  if (daten.items.length === 0) {
    leer.hidden = false;
    return;
  }
  leer.hidden = true;
  for (const record of daten.items) {
    koerper.appendChild(erzeugeRecordZeile(record));
  }
}

async function ladeAdminNutzer() {
  const antwort = await apiFetch(ADMIN_USERS_ENDPOINT);
  const liste = document.getElementById("admin-user-list");
  if (!antwort.ok) {
    zeigeFehler(document.getElementById("admin-error"), fehlerText(antwort.status));
    liste.replaceChildren();
    return;
  }
  const daten = await antwort.json();
  liste.replaceChildren();
  for (const nutzer of daten.items) {
    const zeile = document.createElement("li");
    const name = document.createElement("span");
    name.textContent = nutzer.username;

    const rolle = document.createElement("select");
    const rolleUser = document.createElement("option");
    rolleUser.value = "user";
    rolleUser.textContent = "user";
    const rolleAdmin = document.createElement("option");
    rolleAdmin.value = "admin";
    rolleAdmin.textContent = "admin";
    rolle.append(rolleUser, rolleAdmin);
    rolle.value = nutzer.role;
    rolle.addEventListener("change", function () {
      ladeAdminNutzerUmschalten(nutzer, nutzer.disabled, rolle.value);
    });

    const umschalten = document.createElement("button");
    umschalten.type = "button";
    umschalten.textContent = nutzer.disabled ? "Aktivieren" : "Deaktivieren";
    umschalten.addEventListener("click", function () {
      ladeAdminNutzerUmschalten(nutzer, !nutzer.disabled, rolle.value);
    });

    const loeschen = document.createElement("button");
    loeschen.type = "button";
    loeschen.textContent = "Löschen";
    loeschen.addEventListener("click", function () {
      loescheAdminNutzer(nutzer);
    });

    zeile.append(name, rolle, umschalten, loeschen);
    liste.appendChild(zeile);
  }
}

async function sendeLogin(ereignis) {
  ereignis.preventDefault();
  const fehler = document.getElementById("login-error");
  const name = document.getElementById("login-username").value;
  const pw = document.getElementById("login-password").value;
  const antwort = await apiFetch(LOGIN_ENDPOINT, {
    method: "POST",
    body: JSON.stringify({ username: name, password: pw }),
  });
  if (!antwort.ok) {
    zeigeFehler(fehler, "Anmeldung fehlgeschlagen.");
    return;
  }
  await ladeSession();
}

async function sendeLogout() {
  await apiFetch(LOGOUT_ENDPOINT, { method: "POST" });
  zeigeAnmeldung();
}

function pruefeNullDivisor() {
  const operandB = document.getElementById("operand-b");
  const operator = document.getElementById("operator").value;
  const knopf = document.getElementById("calculate-btn");
  const banner = document.getElementById("error-banner");
  const divisionDurchNull = operator === "/" && istNull(operandB.value);
  if (divisionDurchNull) {
    operandB.setAttribute("aria-invalid", "true");
    knopf.disabled = true;
    zeigeFehler(banner, "Null ist als Divisor nicht erlaubt.");
  } else {
    operandB.removeAttribute("aria-invalid");
    knopf.disabled = false;
    if (banner.textContent === "Null ist als Divisor nicht erlaubt.") {
      banner.textContent = "";
    }
  }
}

async function sendeBerechnung(ereignis) {
  ereignis.preventDefault();
  const banner = document.getElementById("error-banner");
  const operandB = document.getElementById("operand-b");
  const operator = document.getElementById("operator").value;
  const startzeit = Date.now();
  banner.textContent = "";
  operandB.removeAttribute("aria-invalid");
  if (operator === "/" && istNull(operandB.value)) {
    operandB.setAttribute("aria-invalid", "true");
    zeigeFehler(banner, "Null ist als Divisor nicht erlaubt.");
    return;
  }

  const knopf = document.getElementById("calculate-btn");
  knopf.disabled = true;
  knopf.setAttribute("aria-busy", "true");
  try {
    const a = normalisiereOperand(document.getElementById("operand-a").value);
    const b = normalisiereOperand(operandB.value);
    const antwort = await apiFetch(CALCULATE_ENDPOINT, {
      method: "POST",
      body: JSON.stringify({ operand_a: a, operator: operator, operand_b: b }),
    });
    exportiereBrowserTelemetrie("POST", CALCULATE_ENDPOINT, antwort.status, startzeit);
    if (!antwort.ok) {
      const wartezeit = leseRetryAfter(antwort);
      const meldung =
        antwort.status === 429 || antwort.status === 503
          ? fehlerText(antwort.status) +
            (wartezeit !== null ? " Retry-After " + wartezeit + "s." : "")
          : fehlerText(antwort.status);
      zeigeFehler(banner, meldung);
      return;
    }
    const daten = await antwort.json();
    document.getElementById("current-result").textContent = daten.result;
    banner.textContent = "";
    await ladeVerlauf();
  } finally {
    knopf.disabled = false;
    knopf.removeAttribute("aria-busy");
    pruefeNullDivisor();
  }
}

async function sendeAdminNutzer(ereignis) {
  ereignis.preventDefault();
  const fehler = document.getElementById("admin-error");
  const name = document.getElementById("admin-username").value;
  const pw = document.getElementById("admin-password").value;
  const rolle = document.getElementById("admin-role").value;
  const antwort = await apiFetch(ADMIN_USERS_ENDPOINT, {
    method: "POST",
    body: JSON.stringify({ username: name, password: pw, role: rolle }),
  });
  if (!antwort.ok) {
    zeigeFehler(fehler, fehlerText(antwort.status));
    return;
  }
  fehler.textContent = "";
  await ladeAdminNutzer();
}

async function ladeAdminNutzerUmschalten(nutzer, deaktiviert, rolle) {
  const antwort = await apiFetch(`/api/admin/users/${nutzer.id}`, {
    method: "PATCH",
    body: JSON.stringify({ disabled: deaktiviert, role: rolle }),
  });
  if (!antwort.ok) {
    zeigeFehler(document.getElementById("admin-error"), fehlerText(antwort.status));
    return;
  }
  await ladeAdminNutzer();
}

async function loescheAdminNutzer(nutzer) {
  const antwort = await apiFetch(`/api/admin/users/${nutzer.id}`, {
    method: "DELETE",
  });
  if (!antwort.ok) {
    zeigeFehler(document.getElementById("admin-error"), fehlerText(antwort.status));
    return;
  }
  await ladeAdminNutzer();
}

document.getElementById("login-form").addEventListener("submit", sendeLogin);
document.getElementById("logout-btn").addEventListener("click", sendeLogout);
document
  .getElementById("calculator-form")
  .addEventListener("submit", sendeBerechnung);
document
  .getElementById("admin-user-form")
  .addEventListener("submit", sendeAdminNutzer);
document.getElementById("operand-b").addEventListener("input", pruefeNullDivisor);
document.getElementById("operator").addEventListener("change", pruefeNullDivisor);

ladeSession();

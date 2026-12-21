*** Settings ***
Documentation     Gemeinsame Sessions, Zugangsdaten und API-Helfer für die
...               Robot-Auth-Suite gegen den laufenden Stack.
...
...               Die Basis-URL stammt aus ``WEBUI_PORT`` (Default 8110) und
...               wird über ``CALC_E2E_BASE_URL`` überschrieben, die
...               Zugangsdaten der Seed-Nutzer aus denselben Umgebungsvariablen
...               wie die Playwright-E2E-Suite. Es ist keine Ausführung ohne
...               gesetztes Gate (``CALC_RUN_ROBOT=1``) vorgesehen.
Library           Collections
Library           OperatingSystem
Library           RequestsLibrary

*** Variables ***
${DEFAULT_WEBUI_PORT}    8110
${GATE_VARIABLE}         CALC_RUN_ROBOT
${GATE_VALUE}            1
${SESSION_COOKIE}        calc_session
${CSRF_COOKIE}           calc_csrf
${CSRF_HEADER}           X-CSRF-Token
${DEFAULT_USER_A}        user1
${DEFAULT_USER_B}        user2
${ANONYMOUS_ALIAS}       anonymous
${USER_A_ALIAS}          user_a
${USER_B_ALIAS}          user_b

*** Keywords ***
Require Running Stack
    [Documentation]    Überspringt den Test, wenn das Ausführungs-Gate fehlt.
    ${gate}=    Get Environment Variable    ${GATE_VARIABLE}    ${EMPTY}
    Skip If    $gate != '${GATE_VALUE}'
    ...    ${GATE_VARIABLE}=${GATE_VALUE} ist nicht gesetzt; die Auth-Suite läuft nur gegen den laufenden Stack.

Resolve Base Url
    [Documentation]    Liefert ``CALC_E2E_BASE_URL`` oder ``https://localhost:$WEBUI_PORT``.
    ${override}=    Get Environment Variable    CALC_E2E_BASE_URL    ${EMPTY}
    IF    $override
        RETURN    ${override}
    END
    ${port}=    Get Environment Variable    WEBUI_PORT    ${DEFAULT_WEBUI_PORT}
    RETURN    https://localhost:${port}

Open Anonymous Session
    [Documentation]    Test-Setup: prüft das Gate und öffnet eine cookie-freie Session.
    Require Running Stack
    ${base_url}=    Resolve Base Url
    Create Session    ${ANONYMOUS_ALIAS}    ${base_url}    verify=${False}

User A Credentials
    [Documentation]    Liest Benutzername und Passwort des ersten Seed-Nutzers.
    ${username}=    Get Environment Variable    CALC_E2E_USERNAME    ${DEFAULT_USER_A}
    ${password}=    Get Environment Variable    SEED_USER1_PASSWORD    ${EMPTY}
    IF    $password == ''
        Fail    SEED_USER1_PASSWORD ist nicht gesetzt; ohne Seed-Passwort ist keine Anmeldung möglich.
    END
    RETURN    ${username}    ${password}

User B Credentials
    [Documentation]    Liest Benutzername und Passwort des zweiten Seed-Nutzers.
    ${username}=    Get Environment Variable    CALC_E2E_SECOND_USERNAME    ${DEFAULT_USER_B}
    ${password}=    Get Environment Variable    SEED_USER2_PASSWORD    ${EMPTY}
    IF    $password == ''
        Fail    SEED_USER2_PASSWORD ist nicht gesetzt; ohne Seed-Passwort ist kein Userwechsel prüfbar.
    END
    RETURN    ${username}    ${password}

Login As
    [Documentation]    Meldet sich in der Session ``${alias}`` an und liefert die Antwort.
    [Arguments]    ${alias}    ${username}    ${password}
    ${payload}=    Create Dictionary    username=${username}    password=${password}
    ${response}=    POST On Session    ${alias}    /api/login    json=${payload}    expected_status=200
    RETURN    ${response}

Cookie Value
    [Documentation]    Liest einen Cookie-Wert aus der ``Set-Cookie``-Antwort oder ``''``.
    [Arguments]    ${response}    ${cookie}
    ${value}=    Evaluate    $response.cookies.get($cookie) or ''
    RETURN    ${value}

Session Cookie Of
    [Documentation]    Liefert den Wert des Session-Cookies einer Antwort.
    [Arguments]    ${response}
    ${value}=    Cookie Value    ${response}    ${SESSION_COOKIE}
    RETURN    ${value}

Csrf Token Of
    [Documentation]    Liefert das CSRF-Token einer Antwort und scheitert, wenn es fehlt.
    [Arguments]    ${response}
    ${token}=    Cookie Value    ${response}    ${CSRF_COOKIE}
    Should Not Be Empty    ${token}    Die Antwort hat kein CSRF-Cookie gesetzt.
    RETURN    ${token}

Json Of
    [Documentation]    Dekodiert den JSON-Body einer Antwort.
    [Arguments]    ${response}
    ${body}=    Evaluate    $response.json()
    RETURN    ${body}

Session User Name
    [Documentation]    Fragt ``/api/session`` ab und liefert den angemeldeten Namen.
    [Arguments]    ${alias}
    ${response}=    GET On Session    ${alias}    /api/session    expected_status=200
    ${body}=    Json Of    ${response}
    ${user}=    Get From Dictionary    ${body}    user
    ${name}=    Get From Dictionary    ${user}    name
    RETURN    ${name}

Calculate As
    [Documentation]    Führt eine Berechnung in der Session ``${alias}`` aus.
    [Arguments]    ${alias}    ${csrf}    ${operand_a}    ${operator}    ${operand_b}
    ${payload}=    Create Dictionary
    ...    operand_a=${operand_a}
    ...    operator=${operator}
    ...    operand_b=${operand_b}
    ${headers}=    Create Dictionary    ${CSRF_HEADER}=${csrf}
    ${response}=    POST On Session    ${alias}    /api/calculate
    ...    json=${payload}    headers=${headers}    expected_status=200
    RETURN    ${response}

Calculation Id Of
    [Documentation]    Liefert die ``calculation_id`` einer Berechnungsantwort.
    [Arguments]    ${response}
    ${body}=    Json Of    ${response}
    ${id}=    Get From Dictionary    ${body}    calculation_id
    RETURN    ${id}

Logout
    [Documentation]    Meldet die Session ab und prüft den 2xx-Status.
    [Arguments]    ${alias}    ${csrf}
    ${headers}=    Create Dictionary    ${CSRF_HEADER}=${csrf}
    ${response}=    POST On Session    ${alias}    /api/logout
    ...    headers=${headers}    expected_status=any
    Should Be True    200 <= ${response.status_code} < 300
    ...    Logout antwortete mit HTTP ${response.status_code}.

History Ids
    [Documentation]    Liefert die IDs aller für die Session sichtbaren Historieneinträge.
    [Arguments]    ${alias}
    ${response}=    GET On Session    ${alias}    /api/history    expected_status=200
    ${body}=    Json Of    ${response}
    ${items}=    Get From Dictionary    ${body}    items
    ${ids}=    Evaluate    [item['calculation_id'] for item in $items]
    RETURN    ${ids}

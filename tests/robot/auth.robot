*** Settings ***
Documentation     Auth-Flows der WebUI-API gegen den laufenden Stack.
...
...               Geprüft werden Anmeldung, anonyme Sperre, Abmeldung,
...               Userwechsel und die Trennung der Historie pro Nutzer.
...               Ohne ``CALC_RUN_ROBOT=1`` werden alle Tests übersprungen;
...               Basis-URL und Zugangsdaten stammen aus der Umgebung
...               (``WEBUI_PORT``/``CALC_E2E_BASE_URL`` sowie
...               ``SEED_USER1_PASSWORD``/``SEED_USER2_PASSWORD``).
Resource          resources/stack.resource
Test Setup        Open Anonymous Session
Test Teardown     Delete All Sessions
Test Tags         auth    robot

*** Test Cases ***
Login Funktioniert
    [Documentation]    Gültiger Seed-User erhält 200 und ein Session-Cookie.
    ${username}    ${password}=    User A Credentials
    ${response}=    Login As    ${ANONYMOUS_ALIAS}    ${username}    ${password}
    Should Be Equal As Integers    ${response.status_code}    200
    ${session_cookie}=    Session Cookie Of    ${response}
    Should Not Be Empty    ${session_cookie}    Der Login hat kein Session-Cookie gesetzt.
    ${name}=    Session User Name    ${ANONYMOUS_ALIAS}
    Should Be True    $name.lower() == $username.lower()
    ...    Angemeldet ist '${name}', erwartet war '${username}'.

Ohne Anmeldung Kein Zugriff
    [Documentation]    Ohne Session antworten Historie und Berechnung mit 401.
    GET On Session    ${ANONYMOUS_ALIAS}    /api/history    expected_status=401
    ${payload}=    Create Dictionary    operand_a=2    operator=+    operand_b=3
    POST On Session    ${ANONYMOUS_ALIAS}    /api/calculate    json=${payload}    expected_status=401

Logout Beendet Die Session
    [Documentation]    Nach dem Abmelden antwortet die Historie mit 401.
    ${username}    ${password}=    User A Credentials
    ${login}=    Login As    ${ANONYMOUS_ALIAS}    ${username}    ${password}
    ${csrf}=    Csrf Token Of    ${login}
    Logout    ${ANONYMOUS_ALIAS}    ${csrf}
    GET On Session    ${ANONYMOUS_ALIAS}    /api/history    expected_status=401

Userwechsel Nach Logout
    [Documentation]    Nach Logout meldet sich User B an und besitzt die neue Session.
    ${user_a}    ${password_a}=    User A Credentials
    ${user_b}    ${password_b}=    User B Credentials
    ${login_a}=    Login As    ${ANONYMOUS_ALIAS}    ${user_a}    ${password_a}
    ${session_a}=    Session Cookie Of    ${login_a}
    ${name_a}=    Session User Name    ${ANONYMOUS_ALIAS}
    Should Be True    $name_a.lower() == $user_a.lower()
    ...    Angemeldet ist '${name_a}', erwartet war '${user_a}'.
    ${csrf_a}=    Csrf Token Of    ${login_a}
    Logout    ${ANONYMOUS_ALIAS}    ${csrf_a}
    ${login_b}=    Login As    ${ANONYMOUS_ALIAS}    ${user_b}    ${password_b}
    ${session_b}=    Session Cookie Of    ${login_b}
    Should Not Be Equal    ${session_b}    ${session_a}
    ...    Nach dem Userwechsel muss eine neue Session gelten.
    ${name_b}=    Session User Name    ${ANONYMOUS_ALIAS}
    Should Be True    $name_b.lower() == $user_b.lower()
    ...    Angemeldet ist '${name_b}', erwartet war '${user_b}'.
    Should Be True    $name_b.lower() != $user_a.lower()
    ...    Nach dem Userwechsel ist noch '${user_a}' angemeldet.

History Ist Pro User Getrennt
    [Documentation]    Jede Historie enthält den eigenen Eintrag, aber nicht den des anderen.
    ...    Setzt voraus, dass beide Seed-Nutzer die Rolle ``user`` haben; ein
    ...    Admin sieht bewusst alle Einträge.
    ${user_a}    ${password_a}=    User A Credentials
    ${user_b}    ${password_b}=    User B Credentials
    ${base_url}=    Resolve Base Url
    Create Session    ${USER_A_ALIAS}    ${base_url}    verify=${False}
    Create Session    ${USER_B_ALIAS}    ${base_url}    verify=${False}
    ${login_a}=    Login As    ${USER_A_ALIAS}    ${user_a}    ${password_a}
    ${login_b}=    Login As    ${USER_B_ALIAS}    ${user_b}    ${password_b}
    ${csrf_a}=    Csrf Token Of    ${login_a}
    ${csrf_b}=    Csrf Token Of    ${login_b}
    ${calc_a}=    Calculate As    ${USER_A_ALIAS}    ${csrf_a}    2    +    3
    ${calc_b}=    Calculate As    ${USER_B_ALIAS}    ${csrf_b}    4    +    5
    ${id_a}=    Calculation Id Of    ${calc_a}
    ${id_b}=    Calculation Id Of    ${calc_b}
    ${ids_a}=    History Ids    ${USER_A_ALIAS}
    ${ids_b}=    History Ids    ${USER_B_ALIAS}
    Should Contain    ${ids_a}    ${id_a}
    Should Not Contain    ${ids_a}    ${id_b}
    Should Contain    ${ids_b}    ${id_b}
    Should Not Contain    ${ids_b}    ${id_a}

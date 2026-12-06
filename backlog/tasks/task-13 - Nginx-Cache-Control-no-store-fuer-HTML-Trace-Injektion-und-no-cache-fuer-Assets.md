---
id: TASK-13
title: >-
  Nginx Cache-Control no-store fuer HTML-Trace-Injektion und no-cache fuer
  Assets
status: Done
assignee: []
created_date: '2026-12-06 21:09'
updated_date: '2026-12-06 21:50'
labels: []
milestone: m-0
dependencies: []
ordinal: 13000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Nginx schuetzt die pro Request injizierte otel-traceparent-Metainformation vor veralteten Browser-Caches: http-weite map $uri $webui_cache_control setzt fuer / und /index.html no-store, no-cache, must-revalidate, fuer statische Endungen no-cache und fuer alle anderen URIs einen leeren Wert. Ein server-weiter add_header Cache-Control always ergaenzt die fuenf Security-Header ohne Shadowing in Locations. In location / deaktivieren etag off und if_modified_since off bedingte 304-Antworten, damit HTML immer mit frischer Trace-ID als 200 ausgeliefert wird. Abgesichert durch tests/unit/test_webui_assets.py und nginx -t im Container.
<!-- SECTION:DESCRIPTION:END -->

---
id: TASK-27.9.1
title: 'OTLP-Browser-Pfad: Session, Token aud=otlp-collector, Rate-Limit'
status: In Progress
assignee: []
created_date: '2026-12-15 21:21'
updated_date: '2026-12-15 21:22'
labels: []
dependencies: []
parent_task_id: TASK-27.9
ordinal: 62000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Die Browser-OTLP-Endpunkte /otel/v1/traces|metrics|logs verlangen eine gueltige Session, minten einen kurzlebigen Token (aud=otlp-collector, typ=at+jwt) und reichen ihn als Bearer an den Collector weiter. Minting ist pro Session rate-limitiert (429 mit Retry-After). Tokens erscheinen in keinen Logs oder Antworten.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Ohne Session 401; mit Session wird der Bearer-Token aud=otlp-collector an den Collector weitergereicht; ueber dem Limit 429 mit Retry-After; keine Token-Leaks.
<!-- AC:END -->

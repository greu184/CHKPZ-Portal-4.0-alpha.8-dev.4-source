# Чек-лист Alpha 7 / этапы 4–5
Только синтетические данные, тестовая VM. Ни одна строка не означает заранее PASS. Указать команду/дату/хеш/exit-code/результат.
| ID | Проверка | Ожидание/статус |
|---|---|---|
| A01 | SHA256SUMS, .run --check/--extract | OK |
| A02 | Backup snapshot, install из Alpha6, repeat install | Данные/настройки/spool/agent/порты сохранены |
| A03 | /ready, миграция 0005, docker compose ps | Core services healthy |
| A04 | Базовые каталоги, пользователи, мониторинг, ingest | Не регрессировали |
| A05 | Config schema/values, CAS stale, history & diff | 200, 409 для stale; installed не меняется |
| A06 | Role reader/operator POST, CSRF | 403; admin allowed только metadata |
| A07 | Secret/provision/restore/SQL execute | deny, без root credentials |
| A08 | DB profile/binding/path plan | Сохраняются; protected schema denied |
| A09 | SQL preview dangerous/nested | 422 либо deny; нет исполнения |
| A10 | ZIP/TAR valid; 255MB synthetic EPF | SHA/size/status; измерить RAM/disk, quota |
| A11 | traversal, links, duplicates, invalid YAML, .env/key, oversized/bomb | 4xx, no execution |
| A12 | Import two complete snapshots, preview diff | added/changed/deleted, deterministic digest |
| A13 | Same version different context, stale source checksum, port conflict | 409, no live port opened |
| A14 | Plan + build endpoint | blocked + reason, 503, no external effects |
| A15 | Browser screenshots light/dark/mobile | Проверить реальный UI; no CDN |
| A16 | Repeat install, restore snapshot, offline host | No data loss, verify image IDs |
| A17 | 0A-2 G01–G10, INV-18 | По CHECKLIST-0A2; NOT_RUN не PASS |
## Для завершения stages — не доступно в этом кандидате
- MFA и root vault + provisioning grants, actual SQL readonly, socket workers UID/race/quotas, backup rehearsal, P1.
- Forgejo/registry/Runner actual pipeline, admission/heavy lock/build/test/rehearsal/push/digest/GC, P2.
- Resource metrics cgroups/RSS/CPU/disk. Никаких рабочих пилотов или deployment stage 6 до решения координатора.

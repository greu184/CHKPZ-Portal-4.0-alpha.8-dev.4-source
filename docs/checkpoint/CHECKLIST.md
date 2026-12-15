# Чек-лист контрольной точки 1

Это перечень следующей проверки, а не отметки о завершённых этапах.
Машиночитаемые фактические результаты: build/checkpoint-1/report.json.

- [ ] Изолированная Ubuntu 24.04, без рабочих проектов.
- [ ] Сверены SHA-256 source/.run.
- [ ] .run --check и --extract, отказ существующему destination.
- [ ] Первый install и повторный update с сохранением users/configs/ingest.
- [ ] Root-only tmpfs key, внешний escrow, cold start без key, recovery.
- [ ] Peer UID deny; web не читает key и не вызывает open.
- [ ] TOTP enrollment/confirm/login/replay; single-use recovery.
- [ ] Rate limits; MFA age; CSRF; revoked sessions.
- [ ] Scope IDOR: project/settings/wiki/events/operation detail.
- [ ] Последний global admin защищён, системные роли неизменяемы.
- [ ] Вики CAS/history/diff/XSS и право просмотра старой ревизии.
- [ ] Реальная MariaDB migration 0005→0007 и grants.
- [ ] Светлая/тёмная тема, keyboard/mobile, browser screenshots.
- [ ] Закрыты PRE-GATE F01–F13; отдельные компоненты не заменяют runtime.
- [ ] Подключён безопасный driver deploy/rollback, пройден D01–D11.
- [ ] Реализованы notifications/tasks/scheduler/calendar E01–E10.
- [ ] Завершён UX этапа 8, self-update/DR этапа 9.
- [ ] Получены точные пилоты/1С и выполнены реальные gate 0A-2/P1/P2.

До завершения последующих пунктов RC1 не выпускается.

# Этап 8 — завершение эксплуатационного интерфейса
Цель: все предусмотренные операции в едином утверждённом дизайне без обязательного CLI. Не копировать Zabbix визуально; сохранить корпоративный стиль и информативный мониторинг.

- Dashboard: проекты/инциденты, resources, очереди, ближайшие задания, избранное и фильтры. Карточка со всеми рабочими вкладками; состояния loading/empty/error/unknown/stale, реальный источник данных и последнее обновление.
- Пользователи: отдельные поля ФИО, поиск/фильтр, редактирование, email/profile sync, роли при создании, блокировка/разблокировка, безопасное удаление, смена пароля, защита последнего admin, отзыв sessions. MFA для чувствительных действий, LDAP adapter при доступности AD и согласованном scope (не блокирует локальную учётку).
- Конструктор ролей и матрица: granular permissions, global/project/group grants, итоговые права и их источник, select/deselect всей колонки/секции. Backend checks на каждом API/ID, CSRF, rate-limit; не скрытием кнопки. Обязательный IDOR test.
- Вики: глобальные/проектные статьи и каталог инструкций по установке/настройке, markdown revisions/diff/history, attachments/checksum/size/mime, XSS sanitization, scoped search.
- Администрирование: реальные системные настройки, порты, profiles, health, key state, backup/restore history, limits, integrations, audit filters и drilldown без дублей. Restricted write SQL только после доказанного rollback, MFA, backup/fence, строгий AST и минимальный grant; иначе оставить явно заблокированным.
- Мобильная веб-страница /mobile и /mobile/monitor: избранное, status cards, крупные start/restart buttons, action confirmation с одноразовым 60-секундным токеном, ошибки/операции, те же права. Не делать отдельное native приложение.
- Отдельные UX разделы бизнес-адаптеров, только если получены точные исходники/API. «Акты сверки» открывается списком, без auto-modal; PDF task-scoped и удаляется после завершения, сохранить контракты counterparties/contracts. «Обработки 1С» — configurable approved root, EPF/JSON пары, понятные файлы и состояние. Не придумывать интеграции.
- Все экраны light/dark, responsive desktop/mobile, keyboard/focus, читаемые таблицы, local assets. Browser E2E и screenshots реальной версии (не старые изображения или фиктивные).

Приёмка: UI flows с реальными API, permissions denial, MFA, revoked sessions, scope, XSS, pagination, audit dedup, wiki revision, mobile confirmation expiry/replay, browser offline и сохранение прежней темы/layout.

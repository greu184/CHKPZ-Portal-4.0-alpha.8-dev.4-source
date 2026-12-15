# CHKPZ Portal 4.0 — контрольная точка 1

14.12.2026. База: Alpha 7, проверена по исходному SHA256SUMS.
**Неполная промежуточная сборка alpha.8-dev.1. Это НЕ Alpha 8 с закрытым этапом 6 и НЕ RC1.**
Работа над всеми этапами 4–9 не завершена. Gate 0A-2/P1/P2 не закрыты.
Реальные проекты и сервер не изменялись. Запускать только в изоляции.

## Доступно через API и интерфейс

- Настройка TOTP, проверка одноразового кода, подтверждение паролем и MFA,
  hashed recovery-коды, их одноразовое потребление, MFA при входе.
- Отдельный host key service: root-only tmpfs key; web получает доступ через UDS,
  проверяется peer UID. Web не может вызвать open; key не монтируется в контейнер.
  Реальный UDS/systemd путь в этой среде НЕ проверен. Без ключа операции закрыты.
- Зашифрованные версии проектных секретов: запись/ротация с expected_version,
  метаданные без material, отзыв и проверка валидности pinned refs как функция.
  Выдача provisioning material по scoped service identity пока отсутствует.
- Project-scoped grants, проверка чужого project ID, отзыв сессий при изменении прав;
  кастомные роли, защита системных ролей и последнего global admin.
  UI создания роли и выбора прав. Полный редактор матрицы ещё не завершён.
- API редактирования ФИО/email, смены пароля, разблокировки.
  Удаление пользователей, LDAP, полный UX профиля пока отсутствуют.
- Вики: создание, чтение, CAS-редактирование, история, checksum, diff,
  scope и поиск по названию. Markdown отображается безопасным исходным текстом.
  HTML renderer и вложения ещё не реализованы.
- Просмотр committed events receiver: фильтры, pagination, подробности.
- Одноразовые 60-секундные подтверждения привязаны к пользователю, сессии,
  project/action/payload hash; потребление реализовано и протестировано отдельно.
  Реальные мобильные действия пока не подключены.

## Отдельные компоненты; не выдавать за готовые функции портала

- agent/operations.py: SQLite FULL/WAL журнал intent/done, locks, outbox,
  canonical deployment transitions, installation CAS и pinned rollback metadata.
  Failure injection на синтетическом driver, включая смерть после эффекта.
  **Производственный Docker/MariaDB driver, IPC/API и UI для него отсутствуют.**
- agent/scheduler.py: durable calendar, revision ACK, IANA TZ/DST, dedup,
  idempotent retry, overlap и missed policy. **Не запущен как служба агента,
  task transport, cron parser, календарный UI и deploy windows не реализованы.**
- agent/database_runtime.py: TLS connect, точные grants для зарегистрированной
  schema и readonly SQL с ограничениями. **Не интегрирован в IPC/UI; MariaDB NOT_RUN.**

## Установщик

Единый .run сохраняет исходный install/update workflow; добавляет host vault service
и migration 0006/0007. Образы имеют новый tag, старый alpha.7 не переиспользуется.
Криптографическая wheel включена, локальный pip resolver проверяется сборщиком.
--check/--extract проверяются отдельно от настоящей установки.
Сервис и ключ не запускают пилоты. Подготовленный offline workflow сохранён;
готового images.tar/полного offline bundle нет, Docker в среде отсутствует.

## Незавершённое

PRE-GATE: F01/F02/F04 частично, F03/F05–F13 не закрыты. Наличие отдельных функций
или локальных tests не означает завершения runtime requirement.
Этап 6: только journal component; D01–D11 не закрыты end-to-end.
Этап 7: E01 journal API/UI реализован частично, E07 component; E02–E10 не закрыты.
Этап 8: перечисленный UX/API — частично; полный этап не закрыт.
Этап 9: runtime self-update/DR/CI/resources/adoption не реализованы.
Точные архивы трёх пилотов и лицензированный дистрибутив 1С не приложены.
Новые адаптеры на предположениях не создавались.

## Доказательства

build/checkpoint-1/report.json содержит команды, exit codes, hashes, версии и
разделение PASS/FAIL/NOT_RUN. Исторические build/alpha* не являются доказательством
этой сборки. Real MariaDB/Docker/Forgejo/1С/VM/offline/browser/soak — NOT_RUN.
RPO/RTO не измерены. Допуска к production нет.

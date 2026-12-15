# CHKPZ Portal 4.0 — журнал допуска v1.4 (11.12.2026)
Статусы: L — выполнено локально (обязательна ссылка на отчёт с exit code и sha256);
D — решение зафиксировано, испытание не выполнено; VM — требуется ВМ/1С.
Статус L без строки в таблице артефактов недействителен.

## Артефакты (заполняет scripts/verify_0a1.sh → build/0a1-report.json)
| Файл | sha256 | Версия инструмента | Команда | exit code | Дата |
|---|---|---|---|---|---|
| contracts/chkpz-ingest-v1.yaml | | | redocly lint / bundle | | |
| contracts/chkpz-project-tasks-v1.yaml | | | redocly lint / bundle | | |
| app/domain/canonical.py | | | make_fixtures --check | | |
| app/domain/states.py | | | python states.py | | |
| scripts/make_fixtures.py | | | make_fixtures | | |
| build/chkpz-contract-fixtures.json | | | validate_fixtures.py | | |

## Gates
| Gate | Состав | Когда | Блокирует |
|---|---|---|---|
| 0A-1 | lint/dereference/codegen/tsc, states self-check, fixtures --check + generate + validate | без ВМ, сейчас | старт первого вертикального среза |
| 0A-2 | квоты источников, частичный batch, ротация при выключенной БД, restart посреди пакета, drain, replay-конфликт, горизонт receipt | после реализации приёмника | адаптация пилотов |
| P1 | grants/adoption, DDL fence, files roots/RSS, EPF rollback с blobs, формула места, secret rotation+rollback, MariaDB версия/нагрузка | до adoption | управляемый запуск пилота |
| P2 | cgroups/reserves, logrotate/watchdog, Forgejo GC, ряды метрик, реальные limits | до итоговой приёмки | финал |

## Инварианты
Колонки заполняются по факту: дата · версия · артефакт/exit code · PASS/FAIL · ответственный.
Разрушительные SQL и файловые операции — только на изолированных пробных объектах.

| ID | Владелец | Критерий | Дата | Результат |
|---|---|---|---|---|
| INV-01 | DBA | provisioning не может ALTER/DROP portal/Forgejo/чужую схему | | |
| INV-02 | DBA | SHOW GRANTS: только явные schema-level гранты, без wildcard | | |
| INV-03 | DBA/агент | root не сохранён, provisioning только encrypted version, логов plaintext нет | | |
| INV-04 | DBA/агент | adoption №2 после отказа от root: отказ до grants, одноразовый ввод, успех | | |
| INV-05 | Receiver | сумма квот ≤300 МиБ, превышение — отказ; A заполнен, B получает 202 | | |
| INV-06 | Receiver | write-through кеш: БД выключена >60 с — известный токен принимает; неизвестный/выключенный/неполный кеш — отказ; отзыв до отказа соблюдается | | |
| INV-07 | Receiver | тот же event_id + другой хеш → 409 rejected, исходный receipt неизменен | | |
| INV-08 | DBA/UI | все запреты консоли, включая вложенный SELECT; нет PROCESS/FILE/SUPER | | |
| INV-09 | Агент | /opt целиком, платформа, agent/spool/rollback, data-root, соседний проект, symlink — отказ | | |
| INV-10 | Агент | file.write для release-owned/config-rendered отказ; mutable-data по ACL | | |
| INV-11 | CI | тот же контекст, разный tar order/mtime — digest совпадает; иной base digest — новая версия | | |
| INV-12 | Эксплуатация | замерыscratch/tmpdir/binlog/дамп подставлены в формулу по пулам; отказ при недостатке; recovery без трёх схем | | |
| INV-13 | Агент | abort/expired до applying возвращает jobs/traffic/write; pinned дамп восстановим | | |
| INV-14 | Сеть | межсегментный трафик через receiver и доступ к /agent/status из проектной сети запрещены | | |
| INV-15 | Агент/Sec | scoped secret API: чужая версия — отказ; вызов из веб-контейнера — отказ; каждый доступ в аудите; plaintext не в UI/логах | | |
| INV-16 | Receiver | restart посреди частично принятого пакета: принятые не дублируются, непринятые не теряются | | |
| INV-17 | Receiver | GET receipt после 30 дней → 404; неизвестный replay при выключенной БД → pending, затем rejected | | |
| INV-18 | Контракт/1С | canonical_hex совпадает побайтово; NFC/NFD дают разные хеши и конфликт | | |

## Испытания с параметрами
- Batch: тестовая квота источника = 6 × средний размер (platform_settings,
  whitelist ingest.source_quota_override, только тест, аудит). 20 элементов → 6×202,
  14×429; повтор 14; уникальных 20. Дубль event_id в конверте → 400, ничего не принято.
- Drain: сокращённый прогон 3000 соб, приход 1/с, лимит 5/с → 750 с. Полный 30000 → 7500 с
  (2 ч 05 мин) как отдельный soak; средний размер зафиксировать (при 1 КиБ буфер
  отправителя заполняется на 91,5 %, порог 80 % срабатывает штатно).

## Waiver
Любой FAIL блокирует свой gate. Исключение допускается только письменным решением с
именованным владельцем, компенсирующей мерой и сроком действия (≤30 дней), запись в
аудит. Молчаливый пропуск запрещён.

## Решение
Контракт заморожен на версии 1.2.0. 0A-1 не считается пройденным до отчёта
build/0a1-report.json с passed: true. Код пилотов не менялся.
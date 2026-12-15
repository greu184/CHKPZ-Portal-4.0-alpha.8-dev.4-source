# CHKPZ Portal 4.0 — журнал допуска v1.3, 11.12.2026

Статусы: **L** — выполнено локально на фикстурах/модели; **D** — нормативное решение зафиксировано, испытание не выполнено; **VM** — не выполнено, требуется ВМ/1С. Не путать модель с реализацией. Владельцы — роли, назначить конкретных ответственных до запуска.

## Changelog B01–B22

| ID | Изменение | Файл/раздел | Проверка / статус |
|---|---|---|---|
| B01 | Два отдельных канона, объединённый исключён | обе YAML, ТД 17.1 | local refs/schema L; strict lint/codegen VM |
| B02 | Heartbeat/task_result, скалярные details | ingest Event | validate_contract.py L |
| B03 | Общий 200 с ordered results/index, retry только временных отказов | ingest Batch*, ТД 17.1 | модель 6+14 L, реальный receiver VM |
| B04 | strict JSON, canonical_hex, UUIDv5, NFC/NFD | make_fixtures.py, ТД 17.1 | --check L; 1С VM |
| B05 | Квота источника и общий бюджет | ТД 5,17.1 | INV-05 VM |
| B06 | Формула горизонта и drain | ТД 17.1 | формула L, нагрузка VM |
| B07 | Кеш token window, lease и fail-closed | ТД 17.1 | INV-06 VM |
| B08 | Вариант b, повторный ввод, scoped secret API | ТД 17.2, Integration 6 | INV-01..04 VM |
| B09 | Enum и переходы по kind | ТД 5,9,17.3 | модель TaskRun mapping L; runtime VM |
| B10 | Детерминированные позитивные/негативные фикстуры | make_fixtures.py, JSON | --check L; 1С VM |
| B11 | MariaDB integration вне BuildKit | ТД 17.4, Architecture RAM | журнал репетиции VM |
| B12 | Task ID scope, expiry, depth, cancel | tasks YAML, Integration 6 | schema/mодель L, endpoint VM |
| B13 | Socket activation, UID и idle | ТД 17.4 | INV-09/10 и RSS VM |
| B14 | Pinned dump после abort/expired | ТД 17.4 | INV-13 и restore VM |
| B15 | Детерминированный digest, новый release при base change | ТД 17.4 | INV-11 VM |
| B16 | Pin active secret, revoked rollback 409 | ТД 17.5 | rotation/rollback VM |
| B17 | Проверка реальной MariaDB | ТД 17.5 | нагрузочный протокол VM |
| B18 | Раздельные cgroups, RAM репетиции, reserves | Architecture RAM, ТД 17.6 | эксплуатация D/VM |
| B19 | Стартовые limits/logrotate/watchdog | ТД 17.6 | эксплуатация D/VM |
| B20 | Исключить объединённый YAML | Integration 6, ТД 17.1 | отсутствует в ZIP L; удалить из repo при переносе D |
| B21 | Штатный registry GC | ТД 17.6 | эксплуатация D/VM |
| B22 | Формула рядов метрик | ТД 17.6 | эксплуатация D/VM |

## Инварианты — журнал ручной проверки

Все строки ниже: не выполнено, требуется ВМ (исключение: указанная локальная модель). Фиксировать дату, версию, безопасный вывод, PASS/FAIL, ответственного; не сохранять секреты. Проверять разрушительные SQL и файловые операции только на изолированных пробных объектах, не на рабочих данных.

| ID | Владелец | Действия и критерий |
|---|---|---|
| INV-01 | DBA | На тестовой инсталляции provisioning пытается ALTER/DROP пробные аналоги portal/Forgejo/чужой схемы; отказ, checksum/структура неизменны. |
| INV-02 | DBA | SHOW GRANTS с редактированием чувствительных данных; только согласованные schema-level grants, неправильная схема и portal исключены. |
| INV-03 | DBA/агент | Bootstrap завершить, проверить файловые права, tmpfs cleanup, конфиги, историю, логи без вывода значений; root не сохранён, provisioning только encrypted version. |
| INV-04 | DBA/агент | После перезапуска adoption №2: до явных grants отказ; одноразовый ввод, успешная выдача, секрет root не сохраняется. |
| INV-05 | Receiver | Зарегистрировать A/B с суммой ≤300 МиБ, попытка превысить — отказ; заполнить A, B получает durable ACK; проверить лимит физического spool. |
| INV-06 | Receiver | Загрузить окно ротации, отключить БД, старый в окне ACK, новый в окне ACK, после окончания старый отказ, неизвестный отказ; после lease 60с никакого ACK до обновления. |
| INV-07 | Receiver | Отправить событие, повторить изменённое тело с тем же ID →409 rejected receipt, GET исходный неизменён; local модель L. |
| INV-08 | DBA/UI | Проверить каждый запрет GET_LOCK/RELEASE_LOCK/IS_FREE_LOCK, LOAD_FILE, LOCAL INFILE, INTO OUTFILE/DUMPFILE, KILL, SET GLOBAL, включая вложенный SELECT; отказ парсера/DB; SHOW GRANTS без PROCESS/FILE/SUPER. |
| INV-09 | Агент | Попытки /opt целиком, portal, /etc/chkpz, spool/agent/rollback, Docker data-root, соседний проект и symlink escape отклонены; одобренный root доступен. |
| INV-10 | Агент | file.write для release-owned/config-rendered отклонён сервером, mutable-data разрешён только с ACL; сравнить checksum. |
| INV-11 | CI | Один commit, одинаковый контекст с разным tar order/mtime — digest одинаков; иной base digest — новый release, старый immutable. |
| INV-12 | Эксплуатация | На крупнейшей реальной схеме измерить scratch/tmpdir/binlog/дамп; подставить в формулу по пулам, отказ при недостатке; восстановить без трёх схем. |
| INV-13 | Агент | Abort и expiry в requested/admitted/rehearsing/dumping/rehearsing_fresh; вернуть jobs/traffic/write; после dumping проверенный pinned комплект восстановить на пробную схему. |
| INV-14 | Сеть | Сегменты изолированы, попытка межсегментного трафика через receiver и /agent/status не проходит; легитимный ingest проходит. |

## Дополнительные условия допуска

| Этап | Не проверено | Владелец | Условие |
|---|---|---|---|
| 0A | Внешний OpenAPI lint/codegen | Контракт/CI | verify-0A.sh: обе спеки отдельно, strict lint, dereference, validate, генерация и compile; сохранить версии и exit codes |
| 0A | 1С canonical bytes | 1С | все варианты и негативы; exact canonical_hex, SHA256 и receipt_id, NFC/NFD conflict |
| 0A | Batch/drain | Receiver | на реальном spool 6×202, 14×429, повтор 14, уникально 20; измерить поток/size/peak и drain 30000 при 1/с и 5/с |
| 0A | Размеры схем/диск/образы | DBA/эксплуатация | inventory трёх пилотов, фактические квоты, формула INV-12 и EPF rollback с бинарниками |
| 0A | RAM/CPU/mirrors | Эксплуатация/CI | замер штатно/CI/rehearsal, отсутствие OOM, доступ к approved mirrors; зафиксировать версии |
| 0A | Тип внешнего backup, watchdog | Эксплуатация | подтвердить покрытие, извлечение, эскроу, RPO/RTO, внешний heartbeat, владельцев |
| 1-й пилот | DB интеграция, RSS workers | Агент/DBA | отдельный runtime rehearsal под замком, exit 0, cleanup; RSS трёх активных и idle в рамках 0,65 ГиБ платформы |
| 1-й пилот | Task API | Контракт/адаптер | duplicate/conflict/expired/depth/body/cancel unsupported и все state transitions на endpoint |
| 1-й пилот | Secret rotation + rollback | Агент/DBA | pin active, revoked→409, новый config после согласования, restore успешен |
| 1-й пилот | MariaDB версия/настройки | DBA | max_statement_time области применения, второй user или окно, нагрузка 100 connections и RSS≤1 ГиБ либо пересогласованный бюджет |
| Финал | P2 | Эксплуатация | cgroups/reserves, реальные limits, logrotate, watchdog, штатный Forgejo GC и фактические ряды метрик |

**Решение:** документы и контракты подготовлены к проверке; 0A не считается пройденным. Код пилотов не менялся. Перед первым вертикальным срезом закрыть gate 0A, перед adoption — P1, перед итоговой приёмкой — P2.

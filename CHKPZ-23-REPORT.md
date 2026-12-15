# CHKPZ Portal 4.0 Core Alpha 3 — интеграционный отчёт
Статус: **неполная Alpha 3, gate этапов 2/3 не пройден**. Исходники обоих модулей интегрированы, но не все требования выполнены и не все тесты доступны. Не production-ready.
Вход: SHA256SUMS все 11 файлов OK, база c1a30de6671cb0a28282cefbcf45aebe3fb7f75e7cb0bdca34d1d6c85f59fe06. Канонические ingest/tasks v1.2.0, states, canonical и 0001 неизменны (git diff exit 0).
## Испытания
| Команда | Код | Результат |
|---|---:|---|
| baseline python -m unittest discover -s tests -v | 0 | PASS 4/4 после установки зависимостей |
| python -m unittest discover -s tests -t . -v | 0 | PASS 6, NOT_RUN 2 (AF_UNIX denied) |
| python app/domain/states.py | 0 | PASS |
| python scripts/make_fixtures.py --check | 0 | PASS |
| python scripts/validate_fixtures.py | 0 | PASS |
| python -m compileall -q agent app migrations tests | 0 | PASS |
| node --check app/static/catalog.js | 0 | PASS |
| PYTHONPATH=. python tests/browser_smoke.py | 1 | NOT_RUN browser executable missing |
| bash scripts/verify_0a1.sh | 0 | PASS 11/11, build/0a1-report.json |
| Docker, MariaDB, systemd, production ACL, resource measurement | — | NOT_RUN executor lacks usable VM/docker |
Логи: build/alpha3/. Новый 0A-1 report относится к Alpha 3; браузерные screenshots и core-tests.log исторические Alpha 2. 
## Этапы
См. CHKPZ-02-REPORT.md и CHKPZ-03-REPORT.md: функциональное ядро реализовано, открытые требования явным образом перечислены. Shared changes changes/shared.patch, полный перечень changes/files.txt. Нет изменения канонических внешних YAML, auth или 0001. Проекты имеют read-only наблюдение; no Docker mutation, deploy, provisioning (включая admin). Никаких рабочих систем не изменялось.
## Поставка
Исходный ZIP, не offline images bundle. Зависимости web lock не менялись; agent stdlib. Установка, обновление и откат: docs/release/VM-CHECKLIST.md. Контракт исходного задания в docs/input. До допуска координатор должен закрыть открытые задачи и пройти VM gates. MFA и scoped RBAC отсутствуют.

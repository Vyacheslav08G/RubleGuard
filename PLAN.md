# План реализации RubleGuard (`PLAN.md`)

> Согласован по ТЗ [SPEC.md](SPEC.md), [PRODUCT.md](PRODUCT.md), [PROGRESS.md](PROGRESS.md) и аудиту [CODE_REVIEW.md](CODE_REVIEW.md).  
> Базовая точка: ветка `dev/rubleguard-improvements` (`466f2aa`), `499 passed, 93 skipped`.

---

## 1. Согласованные требования и ограничения

### Функциональный объём (Вариант В)
1. **Закрытие всех замечаний [CODE_REVIEW.md](CODE_REVIEW.md):** `C-1..C-5`, `H-1..H-8`, `M-1..M-5`, `L-1`.
2. **DSL v2 для всех 5 классов [SPEC.md](SPEC.md) (`FR-02..FR-04`, `FR-06`):**
   - товарное эскроу с доставкой (`escrow_delivery`),
   - поэтапная услуга/фриланс с траншами (`milestone_service`),
   - аренда с возвратным залогом и частичным удержанием ущерба (`rental_deposit`),
   - совместный целевой сбор (складчина) с порогом и автовозвратом при недоборе (`crowdfund_refund`),
   - условная/регулярная выплата с лимитом и сроком (`conditional_recurring`),
   - с сохранением 100% обратной совместимости с DSL `version: 1`.
3. **Вторая сторона (продавец):** отдельная аутентифицированная сессия (`seller_id != buyer_id`) — свой аккаунт или 1-клик гостевой профиль продавца, привязка `seller_user_id` при акцепте, запрет анонимной (`uid=None`) и самоподписи (`uid == buyer_id`) на `decision` и `shipped`.
4. **Слепая приёмка ТЗ:** подключённый адаптер [test_blackbox_sber7_spec.py](tests/test_blackbox_sber7_spec.py) (`11 passed, 0 skipped`, без ослабления ассертов).
5. **Защитный контур и документация:** перенос `COMPETITORS-V60.md`, `competitors.csv`, `TOKENOMICS.md`, `scripts/usage_report.py` из `origin/feature/first-visit-ux`; архивация исторических снимков в `docs/archive/`; синхронизация `docs/defense/SPEECH.md`, `docs/defense/build_deck.py`, `RubleGuard-Defense.pptx`, `SPEC.md` и `PROGRESS.md`.

### Жёсткие ограничения и инварианты
- **ПДн и банковские реквизиты (`C-2`):** автоматическое маскирование до сохранения в БД и до отправки в GigaChat + предупреждение в UI.
- **Таймаут GigaChat и fallback (`C-5`, `H-7`):** жёсткий бюджет `<= 15–20 с` + автоматический бесшовный переход в локальный режим без `HTTP 502`.
- **Голос (`FR-09`, `L-1`):** опциональный серверный `Vosk` + автоматический fallback на браузерный `Web Speech API` (`ru-RU`).
- **Инварианты Кейса Сбер 7:** Python 3.12, SQLite + PostgreSQL 16, чистый HTML/CSS/JS без сборщика, суммы строго в целых копейках `int`, 0% LLM в верификаторе/modelcheck/эмуляторе, строго виртуальные средства.
- **Запреты:** не трогать `research/interviews.csv` и `research/usability.csv` (заполняет команда); не делать `git push`, деплой и платные запросы к облачному GigaChat без отдельного «да» пользователя.

---

## 2. Замороженные контракты совместимости

1. `tests/test_sber7.py` (Г1): `assess_risk(...)` для фраз предоплаты/отсутствия подтверждения продолжает возвращать `'no_exit'`; детальная причина выносится в `assess_risk_detail(...)`. DSL `version: 1` сохраняет поведение Г1, а расширенные 5 классов реализованы как `version: 2` в `technical/dsl_v2.py`.
2. `tests/test_document_agent.py`: 6 неоднозначных фраз в `test_ambiguous_evidence_is_blocked` обязаны по-прежнему давать непустой `document_evidence.inspect(...)['issues']`.
3. `tests/test_consensus_live.py`: `ai.generate()` / `consensus.live_cycle()` сохраняют строгий v1 контракт (`reject_conflicting_terms`, `unsupported_terms`, `reject_missing_independent_review`, `reject_invalid_objection`).
4. `tests/test_simple_ui.py` & `scripts/voice_smoke.js`: уникальные `id`, обязательные маркеры в `index.html` и `site.js`, fallback Web Speech API внутри блока `const VOICE_SECONDS=60` .. `function followup` с гвардом отсутствия `SpeechRecognition`.
5. `tests/test_accounts.py`: отсутствие дублирующихся имён функций/классов в `technical/accounts.py`.
6. `tests/test_defense_demo.py`: `launch.main(['--demo', '--check'])` работает изолированно без `pip`/сети и не создаёт внешний файл `RG_DEMO_DB`.
7. `tests/test_agreements.py`: обновляется под отдельную сессию продавца (`401` без сессии, `403` при попытке покупателя или третьего лица).

---

## 3. Пакеты работ (Work Packages)

- [x] **WP-0:** Зафиксировать план в `RubleGuard/PLAN.md`.
- [x] **WP-1:** `technical/pii.py` (`C-2`), симметричный спор `dispute_release` в `engine.py`/`modelcheck.py` (`C-1`), безопасный `repair` в `audit.py` (`H-1`), ядро `technical/dsl_v2.py` (`M-4`, `FR-02..FR-04`, `FR-06`).
- [x] **WP-2:** Реальный IP за Caddy (`C-3`), quote-aware SQL-адаптер `Postgres` (`M-5`), in-place апгрейд гостя (`H-4`), `amount_kopecks: int` в `deals` (`M-1`), отдельная сессия продавца и согласованный таймер (`H-3`), пауза таймера при споре + `arbiter-release` (`C-1`), устойчивость `worker.py`, `_demo_worker`, `launch.py` и `login_attempts` (`H-8`).
- [x] **WP-3:** Естественный русский парсер `ai_engine/nl_parser.py` и расширение `local_interview.py` (`C-5`), исправление фильтров `document_evidence.py` и потокового чтения `document_input.py` (`H-2`, `M-5`), 2-ходовые риски и сленг предоплаты в `deal_risks.py`/`interview.py` (`H-6`), бюджет `<= 18 с` + fallback + санитизация + `RG_USAGE_LOG` + JSON-парсер (`H-7`, `M-3`, `C-2`), формула `M3` (`C-4`).
- [x] **WP-4:** Адаптер `ai_engine/blackbox_adapter.py` и прохождение `11/11` тестов `tests/test_blackbox_sber7_spec.py`.
- [x] **WP-5:** Правки UI (`site.js`, `index.html`, `account.js`, `edition.js`, `autonomous.js`, `site.css`, `sber-lab.css`, `experience.css`, `manifest.webmanifest`) — единый список сделок, сохранение `sharedInvite` в `sessionStorage`, 1-клик вход продавца, арбитр, предупреждение о ПДн, Web Speech API fallback, мобильная вёрстка `360–390px` и `/advanced`.
- [x] **WP-6:** Перенос `COMPETITORS-V60.md`, `competitors.csv`, `TOKENOMICS.md`, `scripts/usage_report.py`; архивация исторических снимков в `docs/archive/`; обновление `SPEECH.md`, `build_deck.py`, `RubleGuard-Defense.pptx`, `SPEC.md`, `PROGRESS.md`.
- [x] **WP-7:** Новый регрессионный пакет `tests/test_security_and_fixes.py` и полный зелёный прогон проверок `AGENTS.md` + `tests/test_blackbox_sber7_spec.py`.
- [x] **WP-8:** Живая проверка UI в браузере (Desktop `1280x800` и Mobile `375x812`) и финальный отчёт.

---

## 4. Критерий готовности (Definition of Done)
1. `./.venv/bin/python -m compileall -q ai_engine technical server.py` — PASS.
2. `for f in frontend/*.js; do node --check "$f" || exit 1; done` — PASS.
3. `node scripts/voice_smoke.js` — PASS.
4. `RUBLEGUARD_BLACKBOX_ADAPTER=ai_engine.blackbox_adapter:create_blackbox_sut ./.venv/bin/python -m pytest -o addopts= -p no:cacheprovider -q tests` — `0 failed`, все 11 тестов `test_blackbox_sber7_spec.py` passed (`0 skipped` в слепом наборе; пропущены только PG-ветки без `TEST_DATABASE_URL`).
5. Браузерная проверка Desktop `1280x800` и Mobile `375x812` — 0 ошибок консоли, гостевой апгрейд сохраняет сделку, мобильная шапка без горизонтального переполнения.

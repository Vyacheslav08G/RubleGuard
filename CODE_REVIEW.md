# Полное ревью кода и проекта `RubleGuard`

- **База ревью:** коммит `a7fbde4` (ветка `dev/rubleguard-improvements`, 10.12.2026)
- **Охват:** 16 модулей `technical/`, 20 модулей `ai_engine/`, `server.py`, `worker.py`, `mcp_server.py`, 5 бенчмарк/раннер-скриптов, 35 файлов `frontend/`, 35 тестовых модулей `tests/`, документация `docs/`, `specs/`, `management/`, `research/`, невлитая ветка `origin/feature/first-visit-ux`.
- **Фактический статус автопроверок:** `compileall` — OK; `node --check frontend/*.js` — OK; `pytest` — **`499 passed, 93 skipped`** (из них `493 passed, 88 skipped` — исходный набор + `6 passed, 5 skipped` — слепой набор ТЗ `tests/test_blackbox_sber7_spec.py`).

---

## 1. Главные сильные стороны архитектуры

1. **Строгое отделение ИИ от исполнения денег:** в `technical/engine.py`, `technical/modelcheck.py`, `technical/audit.py` и `technical/agreements.py` нет ни одного вызова LLM; допуск сделки и расчёт балансов выполняются детерминированным Python-кодом в целых копейках `int`.
2. **Высокая инженерная культура конкурентности в `agent_tasks`:** сериализующие блокировки (`LOCK TABLE ... IN SHARE ROW EXCLUSIVE MODE` / `BEGIN IMMEDIATE`), lease-fencing (`lease_token`, `lease_until`), идемпотентность очереди событий по `event_id` и round-robin честность в `agent_turns`.
3. **Качественная криптогигиена учётных данных:** `scrypt (N=32768, r=8, p=3)` с dummy-хешированием против timing-атак, хранение всех токенов (`rg_session`, `invite`, `source_key`, `delivery_code`, `email OTP`) строго в виде SHA-256/HMAC-SHA256 хешей, `compare_digest`, отсутствие XSS (`createElement` + `textContent`).
4. **Изоляция парсинга документов:** `.pdf` и `.docx` разбираются в отдельном подпроцессе с очищенным `env` (без `DATABASE_URL` и `GIGACHAT_*`), защитой от XXE и скрытых Unicode-символов `Cf`.

---

## 2. Критические находки (`CRITICAL`) — блокируют защиту или нарушают инварианты ТЗ

### C-1. Односторонний захват/блокировка сделки покупателем через тупиковый спор (`Buyer Griefing`)
- **Где:** [engine.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/technical/engine.py#L114-L125), [modelcheck.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/technical/modelcheck.py#L27-L35), [agreements.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/technical/agreements.py#L160-L190), [agent_runtime.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/ai_engine/agent_runtime.py#L253-L274).
- **Суть:** `buyer` может открыть спор (`dispute_opened -> disputed`) в любой сделке до `deadline` — даже после подтверждённой продавцом отгрузки (`shipped_at`) и даже в сделке `conditional` с независимым `oracle`. Из состояния `disputed` **не существует перехода в `paid`** ни для арбитра, ни для оракула: арбитр умеет только вернуть 100% покупателю (`arbiter-refund`), а если арбитр не нажмёт возврат, в момент `due` таймер автоматически закрывает спор возвратом 100% покупателю (`timeout -> refunded`). Продавец остаётся без товара и без денег.

### C-2. Утечка реальных ПДн и банковских реквизитов в БД и внешний облачный GigaChat API
- **Где:** [document_input.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/ai_engine/document_input.py#L117-L135), [interview.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/ai_engine/interview.py#L48-L158), [agent_runtime.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/ai_engine/agent_runtime.py#L151), [accounts.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/technical/accounts.py#L250-L257), [server.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/server.py#L224-L227).
- **Суть:** нарушает базовый инвариант `AGENTS.md` и правил хакатона. В коде нет детекции/маскирования номеров карт (PAN), расчётных счетов (`407../408..`), серий/номеров паспортов РФ и СНИЛС ни перед записью в `agent_tasks.payload` / `deals.payload`, ни перед отправкой текста договора во внешний GigaChat API.

### C-3. Глобальный DoS всех пользователей за реверс-прокси Caddy из-за `RateLimit` по IP контейнера
- **Где:** [server.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/server.py#L18-L21), [server.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/server.py#L124-L140), [Caddyfile](file:///Users/mac/Учеба/Хакатон/RubleGuard/Caddyfile#L1-L3), [compose.yaml](file:///Users/mac/Учеба/Хакатон/RubleGuard/compose.yaml#L40-L51).
- **Суть:** за `reverse_proxy app:8250` адрес `self.client_address[0]` всегда равен внутреннему IP контейнера `proxy`. Все посетители `rubleguard.ru` делят один общий лимит `login_limit` (40 req/min), `event_limit` (40 req/min) и `agreement_limit` (90 req/min).

### C-4. Математическая блокировка метрики `+25%` (`M3`) и хрупкость `M2`/`M5` на живом `holdout_benchmark.py`
- **Где:** [consensus.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/ai_engine/consensus.py#L569-L576), [holdout_benchmark.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/holdout_benchmark.py#L82-L153).
- **Суть:** в рабочем `live_cycle` (`live-v1.3-strict-agreement`) консенсус работает как **блокировщик (veto)**, а не исправитель ошибок `generator`: любое расхождение в полях ведёт к `reject_conflicting_terms`, а промах `generator` вне узких регулярок `numeric_evidence`/`explicit_template` — к `reject_missing_independent_review`. Плюс при точности одиночной генерации `> 80%` относительный прирост `+25%` по доле верных ответов математически недостижим, а один лишний уточняющий вопрос на положительном кейсе обнуляет `M2` и `M5` (`passed_cases == expected_positives`).

### C-5. Оффлайн-режим отвергает естественный русский язык и собственные `placeholder`'ы главной страницы
- **Где:** [index.html](file:///Users/mac/Учеба/Хакатон/RubleGuard/frontend/index.html#L154-L218), [local_interview.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/ai_engine/local_interview.py#L11-L30), [purchase_dialogue.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/ai_engine/purchase_dialogue.py#L56-L93), [competition.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/competition.py#L55-L75).
- **Суть:** без ключа GigaChat `local_interview.py` понимает ровно 2 синтетические фразы из `benchmarks/synthetic.json`, а `purchase_dialogue.py` знает только 12 бытовых гаджетов с обязательным глаголом покупки. Ввод текста прямо из `placeholder` (`«Ноутбук 45 000 ₽, возврат 7 дней»`) или любой услуги (`ремонт`, `дизайн`, `аренда`) в оффлайне приводит к отказу. В `competition.py` метрика `50/50` считает `verify(case['contract'])` по готовому JSON из файла, не вызывая ИИ-композер на тексте.

---

## 3. Серьёзные дефекты (`HIGH`) — высокий риск поломки на живой демонстрации

### H-1. Инвертированная экономика залога (`deposit`) и тихая подмена получателей в `repair(c)`
- **Где:** [engine.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/technical/engine.py#L7-L17), [audit.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/technical/audit.py#L18-L33), [insights.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/ai_engine/insights.py#L25).
- **Суть:** в классе `deposit` (названном в UI «залог») при возврате имущества (`asset_returned`) 100% денег уходят **`seller`**, а при невозврате (`timeout`) возвращаются **`buyer`**. Если пользователь загрузит JSON настоящего возвратного залога, `repair(c)` в `offline`-режиме молча перезапишет правила через `compose()` и поменяет получателей местами.

### H-2. Отказ на 95% реальных текстовых договоров и потеря половины суммы на равных этапах
- **Где:** [document_evidence.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/ai_engine/document_evidence.py#L12-L42), [document_input.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/ai_engine/document_input.py#L131-L133).
- **Суть:**
  1. `UNSUPPORTED` блокирует любой документ со словами `штраф`, `пеня`, `процент`, `%`, `аванс`, `предоплата`, `комиссия`, `скидка`, `рабочих дней`, `месяц`, `тысяч`, `миллион`.
  2. `RANGE` (`\d\s*[-–—]\s*\d`) блокирует документы с датами (`2026-12-10`) и номерами (`№ 12-34`).
  3. Сверка сумм через `set` (`values = {x['value'] for x in items}`) схлопывает два равных этапа (`Этап 1: 50 000 ₽`, `Этап 2: 50 000 ₽`) в одну сумму **`50 000 ₽` вместо `100 000 ₽`**.

### H-3. Обход двустороннего согласования и подмена дедлайна покупателем
- **Где:** [agreements.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/technical/agreements.py#L69-L120), [agreements.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/technical/agreements.py#L172-L175), [agent_runtime.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/ai_engine/agent_runtime.py#L210-L227).
- **Суть:**
  1. Покупатель получает токен-ссылку продавца и, открыв её в окне инкогнито (`uid=None`), сам принимает сделку и ставит `shipped` за продавца.
  2. Продавец подписывает срок `deadline: 365` дней, после чего покупатель единолично запускает резерв с `seconds: 5` и через 5 секунд забирает автовозврат по таймауту (а открытие спора за 1 с до `due` не замораживает таймер для арбитра).

### H-4. Потеря сделки при клике «Создать аккаунт, чтобы сохранить историю» (`#guestUpgrade`)
- **Где:** [index.html](file:///Users/mac/Учеба/Хакатон/RubleGuard/frontend/index.html#L175-L176), [site.js](file:///Users/mac/Учеба/Хакатон/RubleGuard/frontend/site.js#L137-L156), [server.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/server.py#L139-L149).
- **Суть:** регистрация создаёт новый `user_id` и не мигрирует `agent_tasks` / `deals` с текущего `guest_*` профиля — фронтенд вызывает `clearWorkspace()` и стирает только что проверенную сделку.

### H-5. Ложно-зелёный вердикт «Допущен» в Лаборатории (`/advanced`) при опасном тексте в `#intent`
- **Где:** [edition.js](file:///Users/mac/Учеба/Хакатон/RubleGuard/frontend/edition.js#L43-L44), [server.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/server.py#L213-L220).
- **Суть:** `/api/compose` проверяет `intent` только узким `assess_risk`; если опасная фраза не попала в regex (например, `«скинуть 45 000 ₽ на карту до отправки»`), сервер молча игнорирует текст `#intent`, собирает дефолтный контракт формы (`15 000 ₽ / 7 дней`) и рисует зелёный `Допущен`.

### H-6. Обход риск-фильтров разнесением условий на 2 реплики и коллизия `no_exit` vs `unsafe_payout`
- **Где:** [interview.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/ai_engine/interview.py#L48-L49), [deal_risks.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/ai_engine/deal_risks.py#L14-L41), [consensus.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/ai_engine/consensus.py#L503).
- **Суть:** в многоходовом диалоге `guard_intent=msg` проверяет только последнюю реплику, пропуская противоречие между сообщениями 1 и 2. `deal_risks.CYCLE` ложно блокирует безобидные фразы `«передаст чек после оплаты»`, а `assess_risk` возвращает `'no_exit'` вместо `'unsafe_payout'`, ломая классификацию причин в `holdout_benchmark.py:86`.

### H-7. Зависание синхронных HTTP-запросов до 105–150 с и отсутствие fallback при `bilateral=False`
- **Где:** [ai.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/ai_engine/ai.py#L81), [consensus.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/ai_engine/consensus.py#L527-L534), [orchestration.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/ai_engine/orchestration.py#L7), [interview.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/ai_engine/interview.py#L50-L64).
- **Суть:** 3 последовательных вызова GigaChat по `35 с` блокируют поток HTTP до `504 Gateway Timeout` прокси; односторонний диалог при ошибке сети возвращает `502` и навсегда застревает без перехода в `offline`.

### H-8. Пробелы надёжности воркера, демо-лаунчера и DoS-защиты аккаунтов
- **Где:** [worker.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/worker.py#L20-L30), [server.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/server.py#L252-L269), [launch.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/launch.py#L62-L110), [accounts.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/technical/accounts.py#L146-L277).
- **Суть:**
  - `worker.py` перехватывает только `DB_ERRORS` и падает на любом ином исключении в `proactive.scan_once()`;
  - встроенный `_demo_worker` в `server.py` вообще не вызывает `proactive.scan_once()`;
  - `launch.py --demo` обходит `.venv` (`prepare_python`) и падает без системного `langgraph`;
  - `login_attempts` позволяет атакующему заблокировать (`429`) вход любого пользователя/арбитра по логину (8 попыток за 15 мин без привязки к IP), а вечные `guest_*` аккаунты сбрасывают per-user `api_limit` для платного GigaChat.

---

## 4. Средние и низкие замечания (`MEDIUM` / `LOW`)

- **M-1 (`float` вместо копеек в таблице `deals` и подделка статуса):** [accounts.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/technical/accounts.py#L238-L250) хранит `amount` в рублях `float` (`c['amount'] / 100`) и позволяет клиенту через `POST /api/account/deals/save` записать сделку со статусом `'paid'` без исполнения резерва.
- **M-2 (Рассинхрон списков сделок и модалок `/` vs `/advanced`):** главная пишет в `agent_tasks`, Studio — в `deals` (`Мои сделки →` ведёт в пустой список); `autonomous.js` шлёт `/approve` и `/confirm-event` без `code` на двусторонние сделки (`409`); `sharedInvite` теряется при `F5`.
- **M-3 (`KeyError: 'mode'` и хрупкий JSON-парсер LLM):** в [agent.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/ai_engine/agent.py#L34) пропущен ключ `'mode'`; [experiment.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/ai_engine/experiment.py#L14) падает на любой поясняющий текст модели вокруг JSON; `orchestration.py:7` запускает холодный процесс `mcp_server.py` на каждый шаг.
- **M-4 (Ограничение выразительности DSL v1 относительно расширенного ТЗ):** DSL v1 поддерживает только однократную 100% выплату (`locked -> paid | refunded`). Поэтапные частичные транши фриланса, возвратный страховой депозит с удержанием ущерба, целевой сбор (складчина) с порогом и регулярные списания с лимитом не выражаются в `DSL v1`.
- **M-5 (Доверие `ZipInfo.file_size` в `.docx` и SQL-адаптер PG):** [document_input.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/ai_engine/document_input.py#L25-L31) проверяет заголовок ZIP вместо лимитированного чтения потока; [accounts.py](file:///Users/mac/Учеба/Хакатон/RubleGuard/technical/accounts.py#L30-L35) конвертирует SQL через `replace('?', '%s')` и `split(';')`.
- **L-1 (Мобильная вёрстка, маршруты и CSP):** переполнение `.site-bar-inner` на `360–390px` в гостевом режиме; FAB `.rg-chat-launch` перекрывает `/advanced` на `≤760px`; кнопки шапки `/advanced` сжаты до `38px`; `manifest.webmanifest` ведёт на `/studio` (отдаёт `index.html` вместо `/advanced`); `'unsafe-inline'` в `CSP`; `vosk` отсутствует в `requirements.txt`.

---

## 5. Продуктовые и организационные риски защиты ОПД (рубрика 100 баллов)

1. **Пустые таблицы исследований (`-13..-15 баллов` из 100):** `research/interviews.csv` и `research/usability.csv` содержат `0` строк данных (хотя методика `U1–U4` и скрипт агрегации `research/summarize_usability.py` полностью готовы).
2. **Невлитая ветка `origin/feature/first-visit-ux`:** расширенная таблица российских конкурентов (`COMPETITORS-V60.md`, +4 строки в `competitors.csv`) и документация токеномики (`TOKENOMICS.md`, `scripts/usage_report.py`) не перенесены в рабочую ветку.
3. **Рассинхрон презентации `RubleGuard-Defense.pptx` и `SPEECH.md` с кодом `a7fbde4`:** слайд 9 и речь спикеров называют уже готовые функции (двустороннее согласие продавца и учёт токенов) «планом до финала», не содержат реальных ФИО команды на слайдах и ссылаются на устаревшее число тестов (`468` вместо `499`).

---
name: verify-strict
description: >-
  Strict pre-completion verification checklist for Gemini 4 Neon and Hydrogen:
  prevents hallucinated imports, broken JS/Python syntax, skipped Sber Case 7
  edge cases, integer-kopeck drift, and real PII leaks before reporting completion.
---

# Жёсткая приёмка перед отчётом «Готово»

Выполни все 4 проверки последовательно до финального ответа. Если шаг упал — исправь корневую причину в коде, не ослабляя тест.

## 1. Синтаксис Python и JavaScript
- Выполни из `RubleGuard/`:
  `./.venv/bin/python -m compileall -q ai_engine technical server.py && for f in frontend/*.js; do node --check "$f" || exit 1; done`
- Убедись в отсутствии выдуманных импортов, заглушек `TODO` в рабочей логике и неиспользуемых зависимостей.

## 2. Тесты и инварианты Кейса Сбер 7
- Запусти полный набор `pytest`:
  `./.venv/bin/python -m pytest -o addopts= -p no:cacheprovider -q tests`
- Прочитай фактический вывод целиком. Сверь целочисленность сумм (в копейках `int`), сохранение баланса, отклонение ловушек «без выхода» и отсутствие реальных банковских реквизитов / ПДн в фикстурах и логах.

## 3. Проверка в рантайме (если затронут `server.py` или `frontend/`)
- Проверь открытие главной страницы и `/advanced` без ошибок консоли и с корректными HTTP-ответами `/api/status`.
- Убедись, что при отсутствии ключа `GIGACHAT_*` или сети локальный fallback отрабатывает без необработанных исключений.

## 4. Короткий отчёт с фактами
В ответе укажи:
- точный список изменённых файлов;
- запущенную команду проверки и фактический итог (`N passed, M skipped`);
- оставшиеся риски или непроверенные пункты (`нет` или список).

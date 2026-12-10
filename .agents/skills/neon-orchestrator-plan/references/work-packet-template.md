# Шаблон рабочего пакета (Neon → Hydrogen) и матрица ролей

## Матрица разделения труда

| Роль | Модель / Контур | Зона ответственности | Запрещено |
|---|---|---|---|
| **Orchestrator** | Gemini 4 Neon | Декомпозиция, `SPEC.md`, контракты стыков, код-ревью, арбитраж падений, финальный `verify-strict` | Сваливать сырые листинги всего репо в один промпт исполнителя |
| **Clean-Room Tester** | Изолированный субагент (`sdd-blackbox-tdd`) | Написание приёмочных `pytest`-тестов строго по `SPEC.md` и публичным протоколам | Читать внутреннюю реализацию модулей до фиксации тестов |
| **Worker** | Gemini 4 Hydrogen (`hydrogen-worker-exec`) | Реализация кода и модульных тестов строго внутри `OWNED_FILES` до зелёного `ACCEPTANCE_CMD` | Менять контракты стыка, редактировать файлы вне `OWNED_FILES`, ослаблять тесты |

## Шаблон брифа `WORK_PACKET` при вызове субагента Hydrogen

```markdown
Активируй скилл `hydrogen-worker-exec` (и `sber7-dsl-guard`, если пакет затрагивает сделки/деньги/API).

### 1. GOAL
<1–2 предложения: какое поведение нужно реализовать или исправить>

### 2. OWNED_FILES (разрешено создавать/изменять только эти пути)
- `path/to/file_a.py` — <роль изменения>
- `tests/test_feature_x.py` — <целевые тесты>

### 3. READ_ONLY_CONTEXT (читать для стыковки, не редактировать)
- `SPEC.md` (раздел X)
- `path/to/interface_b.py`

### 4. FROZEN_CONTRACT
- Вход: `<точная сигнатура / JSON-схема / типы (суммы в int копейках)>`
- Выход: `<точная структура ответа и коды ошибок>`
- Крайние случаи:
  1. <ловушка 1>
  2. <ловушка 2>
  3. <ловушка 3>

### 5. ACCEPTANCE_CMD
`cd /Users/mac/Учеба/Хакатон/RubleGuard && ./.venv/bin/python -m compileall -q ai_engine technical server.py && ./.venv/bin/python -m pytest -o addopts= -p no:cacheprovider -q <target_test_path>`

### 6. RETURN_FORMAT
Верни строго: `CHANGED_FILES`, `VERIFICATION_CMD_AND_OUTPUT`, `CONTRACT_COMPLIANCE`, `ESCALATIONS`.
```

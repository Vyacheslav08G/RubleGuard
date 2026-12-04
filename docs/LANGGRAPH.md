# LangGraph в RubleGuard

LangGraph маршрутизирует один шаг автономного агента: START → plan → выбранный инструмент → END.
На следующем проходе worker повторно загружает состояние из PostgreSQL и выбирает следующий узел.
Таким образом, проверка, критика, ремонт и повторная проверка образуют цикл на уровне очереди.
Это намеренно не встроенный LangGraph checkpointer: единственный источник истины — существующая таблица agent_tasks с lease fencing и атомарным сохранением.

Узлы: compose_contract, verify_contract, critic, repair_contract, simulate_contract, search_knowledge, finish.
Планировщик GigaChat и offline-режим сохранены. MCP-транспорт и правила допуска не изменены.
Мониторинг виртуальных платежей остаётся в существующем worker.
Реальных денежных операций нет.

Проверка:
```sh
python -m pip install -r requirements.txt
python -m pytest tests/test_langgraph_runtime.py -q
python -m pytest -q
```

Внедрение требует успешного CI и проверки на тестовом окружении до обновления production.

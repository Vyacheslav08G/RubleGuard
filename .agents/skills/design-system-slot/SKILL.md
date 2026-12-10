---
name: design-system-slot
description: >-
  Progressive-disclosure UI design system skill. Activate ONLY when creating or
  styling frontend components, layouts, charts, or visual exports so design tokens
  never pollute backend, parser, or unit-test context.
---

# Вынесенный дизайн-код проекта (Progressive Disclosure)

Этот скилл подключается **только** на этапе вёрстки и стилизации интерфейса. Пока ты пишешь парсеры, движок расчётов и тесты — не загружай справочник ниже.

## Порядок работы над UI

1. Прочитай токены проекта в [references/rubleguard-tokens.md](./references/rubleguard-tokens.md).
2. Применяй токены через CSS-переменные — без хардкода случайных цветов в компонентах.
3. Проверь адаптивность, контраст текста и отсутствие посторонних ярких акцентов.

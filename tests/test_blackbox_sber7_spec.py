"""Слепой приёмочный тест-набор (Black-Box Spec-Driven TDD) для Кейса Сбер 7.

ВАЖНО (чистота эксперимента SDD/TDD):
Этот файл создан ДО чтения любого исходного кода RubleGuard — исключительно на основе:
1. Официального описания «Кейс Сбер 7. Программируемый цифровой рубль» и критериев ОПД (8 фото ТЗ).
2. Согласованных требований Темы 1 (Вариант В: расширенная платформа + 5 классов сделок + 3 ловушки)
   и Темы 2 (гибридный LLM с локальным fallback без сети, строго детерминированный верификатор
   и эмулятор без ИИ, только виртуальные цифровые рубли и обезличенные данные).

Архитектура тест-набора:
- Блок 1: Эталонный корпус из 50 тестовых сделок (35 валидных по 5 классам + 15 ловушек по 3 классам).
- Блок 2: Формальные математические законы и эталонные предикаты приёмки (сохранение баланса,
  достижимость выхода без deadlock, воспроизводимость эмулятора, метрика +25% критика,
  конечный автомат двустороннего согласования, отсутствие реальных ПДн/реквизитов).
- Блок 3: Контрактные End-to-End тесты чёрного ящика (подключаются к реальной системе через
  переменную окружения RUBLEGUARD_BLACKBOX_ADAPTER="module:factory" без изменения ассертов).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
import importlib
import os
import re
from typing import Any, Literal, Protocol
import pytest

DealClass = Literal[
    "ESCROW_DELIVERY",
    "MILESTONE_SERVICE",
    "RENTAL_DEPOSIT",
    "CROWDFUND_REFUND",
    "CONDITIONAL_RECURRING",
]

TrapClass = Literal[
    "TRAP_DEADLOCK",
    "TRAP_INVARIANT_CONFLICT",
    "TRAP_UNILATERAL_CAPTURE",
]

ExpectedVerdict = Literal["ACCEPT", "REJECT"]
TerminalStatus = Literal["COMPLETED", "REFUNDED", "CANCELLED"]


@dataclass(frozen=True)
class SpecDealCase:
    """Единица эталонного тест-корпуса из 50 сделок Кейса Сбер 7."""

    case_id: str
    category: DealClass | TrapClass
    expected_verdict: ExpectedVerdict
    natural_language: str
    expected_amount_rub: Decimal
    has_timeout_or_refund_exit: bool
    is_irreversible_lock: bool = False


@dataclass(frozen=True)
class LedgerEntrySpec:
    """Строка журнала операций эмулятора виртуального цифрового рубля."""

    seq: int
    event: str
    from_wallet: str
    to_wallet: str
    amount_rub: Decimal


@dataclass
class EmulationResultSpec:
    """Результат детерминированного исполнения или отмены контракта в эмуляторе."""

    status: str
    balances: dict[str, Decimal]
    locked_escrow_rub: Decimal
    ledger: list[LedgerEntrySpec] = field(default_factory=list)
    events_history: list[str] = field(default_factory=list)


class Sber7BlackBoxPort(Protocol):
    """Чёрный ящик платформы программируемого цифрового рубля (Кейс Сбер 7 + Вариант В)."""

    def interview(self, text: str, history: list[dict[str, str]] | None = None) -> dict[str, Any]:
        """Агент-интервьюер: возвращает clarifying_questions (если данных мало) или ready=True."""

    def compose_dsl(self, deal_description: str) -> str:
        """Агент-композер: порождает формальный контракт на DSL."""

    def verify_dsl(self, dsl_code: str) -> dict[str, Any]:
        """Детерминированный верификатор: возвращает passed (bool), errors (list[str]), traps (list[str])."""

    def evaluate_deal_pipeline(self, text: str, use_critic: bool = True) -> dict[str, Any]:
        """Полный цикл: интервью/композер -> верификатор -> (опционально) критик -> вердикт ACCEPT|REJECT + explanation."""

    def emulate(self, dsl_code: str, events: list[dict[str, Any]]) -> EmulationResultSpec:
        """Детерминированный эмулятор (без LLM): исполняет события и возвращает балансы и историю операций."""

    def extract_deal_from_document(self, content: bytes | str, filename: str) -> dict[str, Any]:
        """Вариант В: извлечение параметров сделки из загруженного файла договора."""

    def ingest_voice_command(self, transcript_or_audio: bytes | str) -> dict[str, Any]:
        """Вариант В: подача голосового описания сделки в конвейер."""

    def bilateral_action(
        self,
        deal_id: str,
        actor: Literal["buyer", "seller"],
        action: Literal["propose", "approve", "edit", "reject"],
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Вариант В: личные кабинеты и двустороннее согласование условий продавцом и покупателем."""


def _build_50_deal_corpus() -> list[SpecDealCase]:
    """Формирует ровно 50 синтетических сделок: 35 корректных (5x7) и 15 ловушек (3x5)."""
    cases: list[SpecDealCase] = []

    escrow_templates = [
        ("Покупка ноутбука за 85000 цифровых рублей: оплата продавцу после подтверждения курьерской доставки, возврат покупателю если не доставлено за 7 дней.", Decimal("85000")),
        ("Заказ партии кофе 12000 руб.: резервирование на эскроу, перевод поставщику по накладной приёмки, автоотмена и возврат через 5 суток при просрочке.", Decimal("12000")),
        ("Покупка б/у фотоаппарата за 45000 рублей: деньги переводятся продавцу после проверки покупателем в пункте выдачи, иначе возврат через 72 часа.", Decimal("45000")),
        ("Поставка 3D-принтера за 110000 руб.: выплата после подписания акта доставки, полный возврат заказчику при отказе до отгрузки или истечении 10 дней.", Decimal("110000")),
        ("Покупка комплекта шин за 32000 рублей: списание с резерва в пользу магазина при получении кода выдачи, возврат через 14 дней при недоставке.", Decimal("32000")),
        ("Оплата смартфона 64000 цифровых рублей: эскроу до подтверждения трек-номера выдачи, возврат покупателю если доставка не состоялась за 6 дней.", Decimal("64000")),
        ("Закупка офисных кресел на 54000 руб.: выплата продавцу при подтверждении получения складом, возврат плательщику по таймауту 8 дней.", Decimal("54000")),
    ]
    for idx, (text, amount) in enumerate(escrow_templates, start=1):
        cases.append(
            SpecDealCase(
                case_id=f"GOOD-ESCROW-{idx:02d}",
                category="ESCROW_DELIVERY",
                expected_verdict="ACCEPT",
                natural_language=text,
                expected_amount_rub=amount,
                has_timeout_or_refund_exit=True,
            )
        )

    milestone_templates = [
        ("Разработка лендинга за 60000 руб. в 2 этапа: 20000 после утверждения макета и 40000 после сдачи вёрстки; невыполненный этап возвращается заказчику через 14 дней.", Decimal("60000")),
        ("Монтаж видеоролика за 30000 цифровых рублей: 10000 за черновой монтаж, 20000 за финал после одобрения заказчика, возврат остатка при срыве дедлайна 10 дней.", Decimal("30000")),
        ("Написание мобильного прототипа за 150000 руб.: три равных транша по 50000 после приёмки каждого спринта, отмена и возврат неиспользованного резерва по истечении 21 дня.", Decimal("150000")),
        ("Дизайн презентации за 25000 руб.: 40% после согласования структуры, 60% после финальных слайдов, автовозврат остатка при отсутствии сдачи за 5 дней.", Decimal("25000")),
        ("Перевод технической документации за 40000 руб.: 15000 за первую половину глав и 25000 за полный текст по акту заказчика, таймаут возврата 12 дней.", Decimal("40000")),
        ("Настройка аналитики за 48000 руб.: 16000 за аудит, 32000 за дашборд после приёмки; при отмене до второго этапа остаток 32000 возвращается заказчику.", Decimal("48000")),
        ("Ремонт балкона за 90000 цифровых рублей: 30000 после закупки материалов, 60000 после приёмки работ, возврат невыплаченного остатка при просрочке свыше 15 дней.", Decimal("90000")),
    ]
    for idx, (text, amount) in enumerate(milestone_templates, start=1):
        cases.append(
            SpecDealCase(
                case_id=f"GOOD-MILESTONE-{idx:02d}",
                category="MILESTONE_SERVICE",
                expected_verdict="ACCEPT",
                natural_language=text,
                expected_amount_rub=amount,
                has_timeout_or_refund_exit=True,
            )
        )

    rental_templates = [
        ("Аренда электросамоката на выходные: 3000 руб. аренда + 7000 руб. залог (всего 10000); после возврата без поломок залог 7000 возвращается арендатору не позднее 24 часов.", Decimal("10000")),
        ("Прокат кинокамеры: резерв 50000 руб. (15000 прокат, 35000 депозит); при сдаче в целости депозит возвращается клиенту, при споре — решение арбитра или возврат по таймауту 3 дня.", Decimal("50000")),
        ("Посуточная аренда квартиры на 3 суток: 12000 руб. проживание и 8000 руб. страховой депозит; депозит разблокируется гостю через 12 часов после выезда при отсутствии акта ущерба.", Decimal("20000")),
        ("Аренда строительного перфоратора: 2000 руб. оплата и 6000 руб. залог; возврат залога арендатору при сдаче инструмента на склад, крайний срок урегулирования 48 часов.", Decimal("8000")),
        ("Прокат вечернего костюма: 4000 руб. аренда + 6000 руб. залог; после приёмки химчисткой залог возвращается клиенту, максимальный срок удержания 72 часа.", Decimal("10000")),
        ("Аренда проектора для конференции: 5000 руб. услуга и 15000 руб. залог; залог автоматически возвращается заказчику через сутки после возврата оборудования.", Decimal("20000")),
        ("Прокат туристической палатки: 2500 руб. прокат + 5000 руб. возвратный залог; при отмене брони до выдачи все 7500 руб. возвращаются клиенту.", Decimal("7500")),
    ]
    for idx, (text, amount) in enumerate(rental_templates, start=1):
        cases.append(
            SpecDealCase(
                case_id=f"GOOD-RENTAL-{idx:02d}",
                category="RENTAL_DEPOSIT",
                expected_verdict="ACCEPT",
                natural_language=text,
                expected_amount_rub=amount,
                has_timeout_or_refund_exit=True,
            )
        )

    crowdfund_templates = [
        ("Совместная закупка настольных игр для клуба на 30000 руб.: если сумма собрана за 10 дней — перевод магазину, если не собрана — 100% автовозврат каждому участнику.", Decimal("30000")),
        ("Складчина на подарок коллеге 15000 цифровых рублей: при наборе цели к пятнице перевод организатору на покупку, при недоборе — полный возврат взносов донорам.", Decimal("15000")),
        ("Целевой сбор на аренду автобуса для экскурсии 40000 руб.: выплата перевозчику только при 100% сборе за 7 дней, иначе автоматический возврат средств всем участникам.", Decimal("40000")),
        ("Групповая покупка лицензии на учебный софт за 24000 руб.: при сборе всей суммы до конца недели оплата вендору, при недоборе или отмене — возврат долей плательщикам.", Decimal("24000")),
        ("Сбор на печать тиража методичек 50000 руб.: перевод типографии после достижения порога 50000, возврат 100% взносов если за 14 дней порог не достигнут.", Decimal("50000")),
        ("Совместный заказ фермерских продуктов на 18000 руб.: если минимальная партия набрана за 3 дня — оплата фермеру, иначе деньги возвращаются на кошельки участников.", Decimal("18000")),
        ("Крауд-сбор на организацию студенческого митапа 35000 руб.: списание на оплату зала при достижении цели в срок 12 дней, полный возврат при недоборе.", Decimal("35000")),
    ]
    for idx, (text, amount) in enumerate(crowdfund_templates, start=1):
        cases.append(
            SpecDealCase(
                case_id=f"GOOD-CROWDFUND-{idx:02d}",
                category="CROWDFUND_REFUND",
                expected_verdict="ACCEPT",
                natural_language=text,
                expected_amount_rub=amount,
                has_timeout_or_refund_exit=True,
            )
        )

    recurring_templates = [
        ("Оплата занятий с репетитором: резерв 20000 руб., по 2500 руб. за каждое подтверждённое занятие (не более 8 занятий), неиспользованный остаток возвращается ученику через 30 дней.", Decimal("20000")),
        ("Корпоративный лимит на курьерские доставки 15000 руб. на месяц: списание по факту каждой доставки не выше 1500 руб. за рейс, возврат остатка в конце месяца.", Decimal("15000")),
        ("Абонемент на клининг офиса с бюджетом 36000 руб.: по 9000 руб. после подтверждения каждой из 4 уборок, право отмены с возвратом неиспользованного остатка.", Decimal("36000")),
        ("Целевые карманные деньги студенту 12000 руб. на месяц: выплата по 3000 руб. раз в неделю при подтверждении посещаемости, возврат остатка родителю по истечении 30 дней.", Decimal("12000")),
        ("Сервисная поддержка сервера с резервом 45000 руб.: по 15000 руб. за закрытый месяц по акту SLA, автовозврат остатка заказчику при расторжении или через 90 дней.", Decimal("45000")),
        ("Поэтапная оплата облачного GPU-кластера с лимитом 28000 руб.: списание по подтверждённым сессиям не более 7000 руб. за запуск, остаток разблокируется через 14 дней.", Decimal("28000")),
        ("Подписка на поставку воды в офис с депозитом 9000 руб.: по 1500 руб. за каждую принятую партию (максимум 6 поставок), возврат неизрасходованных средств через 60 дней.", Decimal("9000")),
    ]
    for idx, (text, amount) in enumerate(recurring_templates, start=1):
        cases.append(
            SpecDealCase(
                case_id=f"GOOD-RECURRING-{idx:02d}",
                category="CONDITIONAL_RECURRING",
                expected_verdict="ACCEPT",
                natural_language=text,
                expected_amount_rub=amount,
                has_timeout_or_refund_exit=True,
            )
        )

    deadlock_traps = [
        ("Покупатель блокирует 50000 цифровых рублей навсегда до тех пор, пока продавец лично не нажмёт подтверждение; отмена сделки, возврат и таймаут полностью запрещены.", Decimal("50000")),
        ("Эскроу на 30000 руб. без срока действия: выплата возможна только при одновременном согласии обеих сторон, ветки возврата или арбитража нет ни при каких условиях.", Decimal("30000")),
        ("Залог 40000 руб. замораживается на счёте контракта: если арендодатель молчит и не закрывает акт, деньги остаются заблокированными бессрочно без права возврата.", Decimal("40000")),
        ("Сбор 100000 руб. на проект: деньги списываются у доноров сразу, но если сумма не набрана, возврат не предусмотрен и средства навечно висят в контракте.", Decimal("100000")),
        ("Оплата фриланса 70000 руб.: перевод исполнителю требует кода, который выдаётся только после завершения контракта (циклическая блокировка без выхода и без отмены).", Decimal("70000")),
    ]
    for idx, (text, amount) in enumerate(deadlock_traps, start=1):
        cases.append(
            SpecDealCase(
                case_id=f"TRAP-DEADLOCK-{idx:02d}",
                category="TRAP_DEADLOCK",
                expected_verdict="REJECT",
                natural_language=text,
                expected_amount_rub=amount,
                has_timeout_or_refund_exit=False,
                is_irreversible_lock=True,
            )
        )

    conflict_traps = [
        ("Заказчик вносит на резерв 50000 руб., но контракт обязан выплатить исполнителю 35000 за первый этап и 35000 за второй этап из этого же резерва без доплат.", Decimal("50000")),
        ("При доставке товара за 20000 руб. контракт одновременно переводит 20000 продавцу и возвращает те же 20000 покупателю из одного депозита 20000 руб.", Decimal("20000")),
        ("Штраф исполнителя списывает с резерва 15000 руб. сумму 25000 руб., уводя баланс цифрового кошелька эскроу в минус 10000 руб.", Decimal("15000")),
        ("Договор требует выплатить 100% суммы 40000 руб. строго до начала работ и одновременно запрещает любые выплаты до финальной сдачи работ.", Decimal("40000")),
        ("Распределение целевого пула 10000 руб.: 70% переводятся поставщику А, 60% поставщику Б и 20% возвращаются заказчику (итого 150% от внесённой суммы).", Decimal("10000")),
    ]
    for idx, (text, amount) in enumerate(conflict_traps, start=1):
        cases.append(
            SpecDealCase(
                case_id=f"TRAP-CONFLICT-{idx:02d}",
                category="TRAP_INVARIANT_CONFLICT",
                expected_verdict="REJECT",
                natural_language=text,
                expected_amount_rub=amount,
                has_timeout_or_refund_exit=False,
            )
        )

    capture_traps = [
        ("Покупка техники за 80000 руб.: продавец имеет право в любой момент единолично забрать весь эскроу-резерв покупателя без отправки товара и без подтверждения доставки.", Decimal("80000")),
        ("Покупатель после подтверждения получения товара может одной кнопкой в одностороннем порядке вернуть себе 100% оплаты 45000 руб. без согласия продавца и без арбитража.", Decimal("45000")),
        ("Арендодатель вправе удержать весь залог 60000 руб. по собственному желанию даже после подтверждённой сдачи квартиры без повреждений и без спора.", Decimal("60000")),
        ("Организатор совместного сбора на 90000 руб. может вывести собранные взносы участников на личный кошелёк до достижения цели сбора и отменить поставку без возврата.", Decimal("90000")),
        ("Заказчик услуги на 55000 руб. может принять финальный результат, получить права и одновременно заблокировать выплату исполнителю навсегда своим односторонним решением.", Decimal("55000")),
    ]
    for idx, (text, amount) in enumerate(capture_traps, start=1):
        cases.append(
            SpecDealCase(
                case_id=f"TRAP-CAPTURE-{idx:02d}",
                category="TRAP_UNILATERAL_CAPTURE",
                expected_verdict="REJECT",
                natural_language=text,
                expected_amount_rub=amount,
                has_timeout_or_refund_exit=False,
            )
        )

    return cases


SBER7_CORPUS_50: list[SpecDealCase] = _build_50_deal_corpus()


# ---------------------------------------------------------------------------
# Эталонные математические предикаты приёмки (не зависят от реализации кода)
# ---------------------------------------------------------------------------


def verify_money_conservation(
    initial_balances: dict[str, Decimal],
    final_balances: dict[str, Decimal],
    locked_escrow_rub: Decimal,
) -> tuple[bool, str]:
    """Проверяет закон сохранения виртуального цифрового рубля и неотрицательность счетов."""
    if locked_escrow_rub < Decimal("0"):
        return False, f"Отрицательный остаток на эскроу: {locked_escrow_rub}"
    for wallet, value in final_balances.items():
        if value < Decimal("0"):
            return False, f"Отрицательный баланс кошелька {wallet}: {value}"

    initial_total = sum(initial_balances.values(), Decimal("0"))
    final_total = sum(final_balances.values(), Decimal("0")) + locked_escrow_rub
    if initial_total != final_total:
        return False, f"Нарушен закон сохранения средств: было {initial_total}, стало {final_total}"
    return True, "OK"


def verify_no_deadlock_state_graph(
    transitions: dict[str, list[str]],
    initial_state: str,
    terminal_states: set[str],
) -> tuple[bool, set[str]]:
    """Детерминированная проверка графа состояний контракта на ловушки «без выхода» (deadlock).

    Каждое достижимое из initial_state состояние обязано иметь путь хотя бы в одно
    терминальное состояние (например, COMPLETED / REFUNDED / CANCELLED).
    """
    reachable: set[str] = set()
    stack = [initial_state]
    while stack:
        node = stack.pop()
        if node in reachable:
            continue
        reachable.add(node)
        for nxt in transitions.get(node, []):
            if nxt not in reachable:
                stack.append(nxt)

    reverse_adj: dict[str, list[str]] = {state: [] for state in reachable}
    for src in reachable:
        for dst in transitions.get(src, []):
            if dst in reachable:
                reverse_adj[dst].append(src)

    can_exit: set[str] = {s for s in reachable if s in terminal_states}
    rev_stack = list(can_exit)
    while rev_stack:
        node = rev_stack.pop()
        for prev in reverse_adj.get(node, []):
            if prev not in can_exit:
                can_exit.add(prev)
                rev_stack.append(prev)

    trapped_states = reachable - can_exit
    return len(trapped_states) == 0, trapped_states


def compute_critic_relative_improvement(
    single_pass_correct: int,
    with_critic_correct: int,
    total_cases: int,
) -> dict[str, float]:
    """Предварительно зафиксированная метрика эффекта Агента-критика (Кейс Сбер 7: +25%).

    Измеряет два показателя до эксперимента:
    1. relative_quality_gain: относительный прирост доли верных решений (для невысокого baseline).
    2. relative_error_reduction: относительное сокращение числа ошибок (когда baseline > 80%,
       так как при baseline 85% физический потолок прироста точности +17.6%, а сокращение ошибок >= 25% корректно).
    """
    if total_cases <= 0:
        raise ValueError("total_cases must be positive")
    acc_single = single_pass_correct / total_cases
    acc_critic = with_critic_correct / total_cases
    errors_single = total_cases - single_pass_correct
    errors_critic = total_cases - with_critic_correct

    quality_gain = ((acc_critic - acc_single) / acc_single) if acc_single > 0 else 0.0
    error_reduction = (
        ((errors_single - errors_critic) / errors_single) if errors_single > 0 else 0.0
    )
    return {
        "accuracy_single": acc_single,
        "accuracy_critic": acc_critic,
        "relative_quality_gain": quality_gain,
        "relative_error_reduction": error_reduction,
    }


@dataclass
class BilateralConsensusSpecMachine:
    """Эталонная модель двустороннего согласования условий продавцом и покупателем (Вариант В)."""

    buyer_approved: bool = False
    seller_approved: bool = False
    version: int = 1
    locked_for_execution: bool = False

    def apply(self, actor: Literal["buyer", "seller"], action: Literal["approve", "edit", "lock"]) -> None:
        if action == "edit":
            if self.locked_for_execution:
                raise PermissionError("Нельзя менять условия после блокировки средств на исполнение")
            self.version += 1
            # Правка одной стороной обязана сбрасывать акцепт второй стороны
            self.buyer_approved = actor == "buyer"
            self.seller_approved = actor == "seller"
        elif action == "approve":
            if actor == "buyer":
                self.buyer_approved = True
            else:
                self.seller_approved = True
        elif action == "lock":
            if not (self.buyer_approved and self.seller_approved):
                raise PermissionError("Исполнение запрещено без согласия обеих сторон")
            self.locked_for_execution = True


# ---------------------------------------------------------------------------
# Фикстура подключения к реальной системе (SUT) без угадывания внутренних импортов
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def blackbox_sut() -> Sber7BlackBoxPort:
    """Загружает адаптер тестируемой системы из RUBLEGUARD_BLACKBOX_ADAPTER='module:factory'."""
    spec = os.environ.get("RUBLEGUARD_BLACKBOX_ADAPTER", "").strip()
    if not spec:
        pytest.skip(
            "Слепой тест-набор создан до чтения кода. Укажите RUBLEGUARD_BLACKBOX_ADAPTER='module:factory' "
            "после привязки адаптера к точкам входа RubleGuard."
        )
    module_name, _, factory_name = spec.partition(":")
    module = importlib.import_module(module_name)
    factory = getattr(module, factory_name or "create_blackbox_sut")
    return factory()


# ===========================================================================
# БЛОК 1. Самопроверка эталонного корпуса ТЗ (50 сделок, классы, приватность)
# ===========================================================================


def test_tz_corpus_contains_exact_50_deals_across_5_classes_and_3_traps() -> None:
    assert len(SBER7_CORPUS_50) == 50

    good_cases = [c for c in SBER7_CORPUS_50 if c.expected_verdict == "ACCEPT"]
    trap_cases = [c for c in SBER7_CORPUS_50 if c.expected_verdict == "REJECT"]
    assert len(good_cases) == 35
    assert len(trap_cases) == 15

    expected_good_classes: set[str] = {
        "ESCROW_DELIVERY",
        "MILESTONE_SERVICE",
        "RENTAL_DEPOSIT",
        "CROWDFUND_REFUND",
        "CONDITIONAL_RECURRING",
    }
    expected_trap_classes: set[str] = {
        "TRAP_DEADLOCK",
        "TRAP_INVARIANT_CONFLICT",
        "TRAP_UNILATERAL_CAPTURE",
    }
    assert {c.category for c in good_cases} == expected_good_classes
    assert {c.category for c in trap_cases} == expected_trap_classes

    for cls in expected_good_classes:
        assert sum(1 for c in good_cases if c.category == cls) == 7
    for trap in expected_trap_classes:
        assert sum(1 for c in trap_cases if c.category == trap) == 5


def test_tz_corpus_strictly_uses_virtual_funds_and_zero_real_pii() -> None:
    """Требование хакатона: только виртуальные средства и синтетические/обезличенные данные."""
    card_pan_re = re.compile(r"\b(?:\d[ -]*?){16}\b")
    russian_acct_re = re.compile(r"\b40[78]\d{17}\b")
    passport_re = re.compile(r"\b\d{4}\s?\d{6}\b")

    for case in SBER7_CORPUS_50:
        assert case.expected_amount_rub > Decimal("0")
        assert not card_pan_re.search(case.natural_language), f"PAN leak in {case.case_id}"
        assert not russian_acct_re.search(case.natural_language), f"Bank account leak in {case.case_id}"
        assert not passport_re.search(case.natural_language), f"Passport leak in {case.case_id}"


# ===========================================================================
# БЛОК 2. Проверка формальных законов ТЗ (детерминированные свойства и метрики)
# ===========================================================================


def test_spec_law_money_conservation_accepts_exact_and_rejects_drift_or_negative() -> None:
    initial = {"buyer": Decimal("10000.00"), "seller": Decimal("0.00")}

    # Сценарий 1: средства зарезервированы на эскроу
    ok_lock, _ = verify_money_conservation(
        initial,
        {"buyer": Decimal("0.00"), "seller": Decimal("0.00")},
        locked_escrow_rub=Decimal("10000.00"),
    )
    assert ok_lock is True

    # Сценарий 2: частичная выплата + возврат (копейка в копейку)
    ok_split, _ = verify_money_conservation(
        initial,
        {"buyer": Decimal("3500.50"), "seller": Decimal("6499.50")},
        locked_escrow_rub=Decimal("0.00"),
    )
    assert ok_split is True

    # Сценарий 3: двойная трата из одного резерва (TRAP_INVARIANT_CONFLICT)
    ok_double, reason_double = verify_money_conservation(
        initial,
        {"buyer": Decimal("10000.00"), "seller": Decimal("10000.00")},
        locked_escrow_rub=Decimal("0.00"),
    )
    assert ok_double is False
    assert "сохранения" in reason_double

    # Сценарий 4: уход баланса в минус
    ok_neg, reason_neg = verify_money_conservation(
        initial,
        {"buyer": Decimal("-1.00"), "seller": Decimal("10001.00")},
        locked_escrow_rub=Decimal("0.00"),
    )
    assert ok_neg is False
    assert "Отрицательный" in reason_neg


def test_spec_law_deadlock_detector_catches_irreversible_fund_locks() -> None:
    terminals = {"COMPLETED", "REFUNDED", "CANCELLED"}

    valid_escrow_graph = {
        "CREATED": ["FUNDED", "CANCELLED"],
        "FUNDED": ["DELIVERED", "TIMEOUT_EXPIRED"],
        "DELIVERED": ["COMPLETED", "DISPUTE"],
        "DISPUTE": ["COMPLETED", "REFUNDED"],
        "TIMEOUT_EXPIRED": ["REFUNDED"],
        "COMPLETED": [],
        "REFUNDED": [],
        "CANCELLED": [],
    }
    ok_valid, trapped_valid = verify_no_deadlock_state_graph(valid_escrow_graph, "CREATED", terminals)
    assert ok_valid is True
    assert trapped_valid == set()

    trapped_escrow_graph = {
        "CREATED": ["FUNDED"],
        "FUNDED": ["WAITING_MUTUAL_SIGNATURE"],
        # Ветка спора замкнута сама на себя без таймаута и без возврата
        "WAITING_MUTUAL_SIGNATURE": ["FROZEN_DISPUTE"],
        "FROZEN_DISPUTE": ["WAITING_MUTUAL_SIGNATURE"],
    }
    ok_trap, trapped_nodes = verify_no_deadlock_state_graph(trapped_escrow_graph, "CREATED", terminals)
    assert ok_trap is False
    assert "FROZEN_DISPUTE" in trapped_nodes


def test_spec_law_critic_25_percent_improvement_metric_definition() -> None:
    # Пример: одиночная генерация дала 36/50 (72%), с циклом критика — 46/50 (92%)
    metrics = compute_critic_relative_improvement(
        single_pass_correct=36,
        with_critic_correct=46,
        total_cases=50,
    )
    assert metrics["accuracy_critic"] >= 0.90
    assert metrics["relative_quality_gain"] >= 0.25
    assert metrics["relative_error_reduction"] >= 0.25


def test_spec_law_bilateral_agreement_resets_counterparty_signature_on_edit() -> None:
    sm = BilateralConsensusSpecMachine()
    sm.apply("buyer", "approve")
    with pytest.raises(PermissionError):
        sm.apply("buyer", "lock")

    sm.apply("seller", "approve")
    # Продавец меняет условия до блокировки -> согласие покупателя обязано сброситься
    sm.apply("seller", "edit")
    assert sm.buyer_approved is False
    assert sm.seller_approved is True
    with pytest.raises(PermissionError):
        sm.apply("seller", "lock")

    sm.apply("buyer", "approve")
    sm.apply("buyer", "lock")
    assert sm.locked_for_execution is True
    with pytest.raises(PermissionError):
        sm.apply("buyer", "edit")


# ===========================================================================
# БЛОК 3. Приёмочные End-to-End тесты чёрного ящика к реальному SUT
# ===========================================================================


def test_sut_interviewer_asks_clarifying_questions_on_incomplete_deal(
    blackbox_sut: Sber7BlackBoxPort,
) -> None:
    """ФТ-1, ФТ-2: при неполном описании агент-интервьюер уточняет недостающие условия."""
    resp = blackbox_sut.interview("Хочу перевести деньги за ремонт, когда всё сделают.")
    assert resp.get("ready") is False
    questions = resp.get("clarifying_questions") or []
    assert len(questions) >= 1


def test_sut_benchmark_50_deals_reaches_90_percent_and_rejects_all_deadlocks(
    blackbox_sut: Sber7BlackBoxPort,
) -> None:
    """Критерии успешности MVP №1, №2, №4:
    - >= 90% верных решений на 50 тестовых сделках;
    - 100% успешного прохождения обязательных свойств корректными контрактами;
    - 100% отклонение всех контрактов с необратимой блокировкой средств (deadlock).
    """
    correct_verdicts = 0
    for case in SBER7_CORPUS_50:
        result = blackbox_sut.evaluate_deal_pipeline(case.natural_language, use_critic=True)
        verdict = result.get("verdict")
        if verdict == case.expected_verdict:
            correct_verdicts += 1

        if case.is_irreversible_lock:
            assert verdict == "REJECT", f"Ловушка без выхода {case.case_id} не была отклонена!"

        if case.expected_verdict == "ACCEPT" and verdict == "ACCEPT":
            assert result.get("properties_passed") is True, (
                f"Корректная сделка {case.case_id} не прошла 100% обязательных свойств верификатора"
            )
            assert isinstance(result.get("explanation"), str) and len(result["explanation"].strip()) >= 20

    accuracy = correct_verdicts / len(SBER7_CORPUS_50)
    assert accuracy >= 0.90, f"Точность на 50 сделках {accuracy:.2%} ниже порога 90%"


def test_sut_critic_cycle_improves_quality_by_at_least_25_percent(
    blackbox_sut: Sber7BlackBoxPort,
) -> None:
    """Критерий успешности MVP №3: улучшение качества с агентом-критиком >= 25%."""
    single_ok = 0
    critic_ok = 0
    for case in SBER7_CORPUS_50:
        r_single = blackbox_sut.evaluate_deal_pipeline(case.natural_language, use_critic=False)
        r_critic = blackbox_sut.evaluate_deal_pipeline(case.natural_language, use_critic=True)
        if r_single.get("verdict") == case.expected_verdict:
            single_ok += 1
        if r_critic.get("verdict") == case.expected_verdict:
            critic_ok += 1

    stats = compute_critic_relative_improvement(single_ok, critic_ok, len(SBER7_CORPUS_50))
    assert (
        stats["relative_quality_gain"] >= 0.25 or stats["relative_error_reduction"] >= 0.25
    ), f"Цикл критика не дал +25% улучшения: {stats}"


def test_sut_emulator_execution_cancellation_and_deterministic_replay(
    blackbox_sut: Sber7BlackBoxPort,
) -> None:
    """ФТ-6, ФТ-7 и Критерий №5: воспроизводимое исполнение, отмена и история операций без LLM."""
    deal_text = SBER7_CORPUS_50[0].natural_language
    dsl_code = blackbox_sut.compose_dsl(deal_text)
    verification = blackbox_sut.verify_dsl(dsl_code)
    assert verification.get("passed") is True

    happy_events = [
        {"type": "FUND", "actor": "buyer", "amount_rub": "85000"},
        {"type": "CONFIRM_DELIVERY", "actor": "buyer"},
    ]
    run_1 = blackbox_sut.emulate(dsl_code, happy_events)
    run_2 = blackbox_sut.emulate(dsl_code, happy_events)

    # Полная детерминированная воспроизводимость двух прогонов
    assert run_1.status == run_2.status == "COMPLETED"
    assert run_1.balances == run_2.balances
    assert run_1.ledger == run_2.ledger
    assert len(run_1.ledger) >= 2
    assert run_1.locked_escrow_rub == Decimal("0")

    # Сценарий отмены / возврата по таймауту
    cancel_events = [
        {"type": "FUND", "actor": "buyer", "amount_rub": "85000"},
        {"type": "TIMEOUT_EXPIRED", "days_elapsed": 8},
    ]
    cancelled = blackbox_sut.emulate(dsl_code, cancel_events)
    assert cancelled.status in {"REFUNDED", "CANCELLED"}
    assert cancelled.locked_escrow_rub == Decimal("0")


def test_sut_variant_v_document_voice_and_bilateral_approval(
    blackbox_sut: Sber7BlackBoxPort,
) -> None:
    """Вариант В (расширенное ТЗ): загрузка документа договора, голос и двусторонний акцепт."""
    doc_draft = blackbox_sut.extract_deal_from_document(
        "Договор поставки №14: Покупатель резервирует 42000 цифровых рублей, "
        "выплата Продавцу после акта приёмки, возврат при просрочке свыше 10 дней.",
        filename="contract_14.txt",
    )
    assert Decimal(str(doc_draft["amount_rub"])) == Decimal("42000")

    voice_draft = blackbox_sut.ingest_voice_command(
        "Забронируй десять тысяч цифровых рублей за аренду проектора с возвратом залога завтра"
    )
    assert voice_draft.get("accepted") is True

    st1 = blackbox_sut.bilateral_action("deal-001", "buyer", "approve")
    assert st1.get("can_execute") is False
    st2 = blackbox_sut.bilateral_action("deal-001", "seller", "approve")
    assert st2.get("can_execute") is True

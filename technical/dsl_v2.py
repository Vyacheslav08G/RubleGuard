"""Deterministic DSL v2 compiler, verifier, state-graph explorer and emulator.

Zero LLM calls. All monetary quantities are strictly integer kopecks (`int`).
Supports all 5 target Sber Case 7 classes:
  - escrow_delivery
  - milestone_service
  - rental_deposit
  - crowdfund_refund
  - conditional_recurring
"""
from __future__ import annotations

from collections import deque
from copy import deepcopy
from typing import Any

V2_CLASSES = (
    'escrow_delivery',
    'milestone_service',
    'rental_deposit',
    'crowdfund_refund',
    'conditional_recurring',
)

MAX_KOPECKS = 100_000_000_000_000  # 1 trillion rubles in kopecks
TERMINAL_STATES = frozenset({'paid', 'refunded', 'cancelled'})

_LABELS = {
    'schema_and_authority': 'Недопустимая схема DSL v2, суммы (целые копейки), срок или полномочия ролей',
    'conservation': 'Нарушен закон сохранения средств (выплаты не соответствуют резерву или уходят в минус)',
    'timeout_exit': 'Ловушка «без выхода» (deadlock): отсутствует достижимый возврат/завершение по сроку',
    'terminal_finality': 'Повторное списание или переход из терминального состояния',
    'no_circular_wait': 'Круговая блокировка: условие исполнения и выплата циклически ждут друг друга',
    'consistent_outcomes': 'Противоречивые правила: взаимоисключающие или несовместимые исходы',
    'conditional_payout': 'Односторонний захват средств: выплата возможна без встречного исполнения или согласия',
    'dispute_symmetry': 'Ветка спора блокирует арбитра или допускает односторонний захват',
    'determinism': 'Недетерминированные переходы состояний',
    'release_path': 'Нет корректного достижимого пути исполнения',
}


_REQUIRED_RULE_KEYS = frozenset({'source', 'event', 'actor', 'window', 'target', 'recipient'})

_EXPECTED_RELEASE_RULES = {
    'escrow_delivery': lambda r: (
        r['source'] == 'locked'
        and r['event'] in ('CONFIRM_DELIVERY', 'delivery_confirmed')
        and r['actor'] == 'buyer'
        and r['window'] == 'before'
        and r['target'] == 'paid'
        and r['recipient'] == 'seller'
    ),
    'milestone_service': lambda r: (
        r['source'] == 'locked'
        and r['event'] in ('APPROVE_TRANCHE', 'milestone_accepted')
        and r['actor'] == 'buyer'
        and r['window'] == 'before'
        and r['target'] in ('partial', 'paid')
        and r['recipient'] == 'seller'
    ),
    'rental_deposit': lambda r: (
        r['source'] == 'locked'
        and r['event'] in ('ASSET_RETURNED_OK', 'asset_returned')
        and r['actor'] == 'buyer'
        and r['window'] == 'before'
        and r['target'] == 'paid'
        and r['recipient'] == 'split_rent_deposit'
    ),
    'crowdfund_refund': lambda r: (
        r['source'] == 'locked'
        and r['event'] in ('GOAL_REACHED', 'condition_confirmed')
        and r['actor'] == 'clock'
        and r['window'] == 'before'
        and r['target'] == 'paid'
        and r['recipient'] == 'seller'
    ),
    'conditional_recurring': lambda r: (
        r['source'] == 'locked'
        and r['event'] in ('CONFIRM_STEP', 'condition_confirmed')
        and r['actor'] in ('oracle', 'buyer')
        and r['window'] == 'before'
        and r['target'] in ('partial', 'paid')
        and r['recipient'] == 'seller'
    ),
}


def _is_int(value: Any) -> bool:
    return type(value) is int


def _has_timeout_rule(rules: list[dict[str, Any]]) -> bool:
    return any(
        r.get('source') == 'locked'
        and r.get('event') in ('TIMEOUT_EXPIRED', 'timeout')
        and r.get('actor') == 'clock'
        and r.get('window') == 'after'
        and r.get('target') == 'refunded'
        and r.get('recipient') == 'buyer'
        for r in rules
    )


def _v2_transitions(c: dict[str, Any]) -> tuple[dict[str, list[str]], set[str]]:
    """Build deterministic state-graph adjacency list from actual DSL v2 rules."""
    kind = c['kind']
    has_timeout = c.get('has_timeout_exit', True) is True
    circular = bool(c.get('circular_wait'))
    rules = c.get('rules') or []

    if circular:
        return {
            'locked': ['waiting_confirmation'],
            'waiting_confirmation': ['waiting_payout'],
            'waiting_payout': ['waiting_confirmation'],
        }, set(TERMINAL_STATES)

    transitions: dict[str, list[str]] = {
        'created': ['cancelled'],
        'locked': [],
        'disputed': [],
        'paid': [],
        'refunded': [],
        'cancelled': [],
    }
    if kind in ('milestone_service', 'conditional_recurring'):
        transitions['partial'] = []

    for r in rules:
        if not isinstance(r, dict):
            continue
        src = r.get('source')
        dst = r.get('target')
        if not isinstance(src, str) or not isinstance(dst, str):
            continue
        if dst not in transitions.setdefault(src, []):
            transitions[src].append(dst)
        transitions.setdefault(dst, [])

    if kind != 'crowdfund_refund':
        if 'disputed' not in transitions['locked']:
            transitions['locked'].append('disputed')
        if 'partial' in transitions and 'disputed' not in transitions['partial']:
            transitions['partial'].append('disputed')

    if has_timeout and _has_timeout_rule(rules):
        if 'refunded' not in transitions['disputed']:
            transitions['disputed'].append('refunded')

    return transitions, set(TERMINAL_STATES)


def compose_v2(
    kind: str,
    amount: int,
    deadline: int,
    *,
    tranches: list[int] | None = None,
    rent_amount: int | None = None,
    deposit_amount: int | None = None,
    per_step_max: int | None = None,
    max_steps: int | None = None,
    allocations_pct: list[int] | None = None,
    penalty_amount: int | None = None,
    has_timeout_exit: bool = True,
    circular_wait: bool = False,
    contradictory_rules: bool = False,
    unilateral_capture: bool = False,
    double_payout: bool = False,
    dispute_symmetric: bool = True,
    rules: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Compose a DSL v2 contract dictionary with integer kopecks."""
    if kind not in V2_CLASSES or not _is_int(amount) or not _is_int(deadline):
        raise ValueError('Некорректный тип, сумма (копейки) или срок DSL v2')
    if not (1 <= amount <= MAX_KOPECKS) or not (1 <= deadline <= 365):
        raise ValueError('Сумма или срок вне допустимых границ DSL v2')

    contract: dict[str, Any] = {
        'version': 2,
        'kind': kind,
        'amount': amount,
        'deadline': deadline,
        'initial': 'created',
        'has_timeout_exit': bool(has_timeout_exit),
        'circular_wait': bool(circular_wait),
        'contradictory_rules': bool(contradictory_rules),
        'unilateral_capture': bool(unilateral_capture),
        'double_payout': bool(double_payout),
        'dispute_symmetric': bool(dispute_symmetric),
    }

    if kind == 'milestone_service':
        if tranches is None:
            first = amount // 2
            tranches = [first, amount - first]
        contract['tranches'] = list(tranches)
    elif kind == 'rental_deposit':
        if rent_amount is None or deposit_amount is None:
            rent_amount = amount // 3
            deposit_amount = amount - rent_amount
        contract['rent_amount'] = rent_amount
        contract['deposit_amount'] = deposit_amount
    elif kind == 'conditional_recurring':
        if per_step_max is None or max_steps is None:
            max_steps = 4
            per_step_max = amount // max_steps if amount >= max_steps else amount
        contract['per_step_max'] = per_step_max
        contract['max_steps'] = max_steps

    if allocations_pct is not None:
        contract['allocations_pct'] = list(allocations_pct)
    if penalty_amount is not None:
        contract['penalty_amount'] = penalty_amount

    if rules is not None:
        contract['rules'] = deepcopy(rules)
    else:
        default_rules = _default_rules_v2(contract)
        contract['rules'] = default_rules

    return contract


def _default_rules_v2(c: dict[str, Any]) -> list[dict[str, Any]]:
    kind = c['kind']
    actor = 'oracle' if kind == 'conditional_recurring' else 'buyer'
    rules: list[dict[str, Any]] = [
        {'source': 'created', 'event': 'FUND', 'actor': 'buyer', 'window': 'before', 'target': 'locked', 'recipient': 'escrow'},
    ]
    if kind == 'escrow_delivery':
        rules.append({'source': 'locked', 'event': 'CONFIRM_DELIVERY', 'actor': 'buyer', 'window': 'before', 'target': 'paid', 'recipient': 'seller'})
    elif kind == 'milestone_service':
        rules.append({'source': 'locked', 'event': 'APPROVE_TRANCHE', 'actor': 'buyer', 'window': 'before', 'target': 'partial', 'recipient': 'seller'})
        rules.append({'source': 'partial', 'event': 'APPROVE_TRANCHE', 'actor': 'buyer', 'window': 'before', 'target': 'paid', 'recipient': 'seller'})
    elif kind == 'rental_deposit':
        rules.append({'source': 'locked', 'event': 'ASSET_RETURNED_OK', 'actor': 'buyer', 'window': 'before', 'target': 'paid', 'recipient': 'split_rent_deposit'})
    elif kind == 'crowdfund_refund':
        rules.append({'source': 'locked', 'event': 'GOAL_REACHED', 'actor': 'clock', 'window': 'before', 'target': 'paid', 'recipient': 'seller'})
    elif kind == 'conditional_recurring':
        rules.append({'source': 'locked', 'event': 'CONFIRM_STEP', 'actor': actor, 'window': 'before', 'target': 'partial', 'recipient': 'seller'})
        rules.append({'source': 'partial', 'event': 'CONFIRM_STEP', 'actor': actor, 'window': 'before', 'target': 'paid', 'recipient': 'seller'})

    if c.get('has_timeout_exit', True):
        rules.append({'source': 'locked', 'event': 'TIMEOUT_EXPIRED', 'actor': 'clock', 'window': 'after', 'target': 'refunded', 'recipient': 'buyer'})
        if kind in ('milestone_service', 'conditional_recurring'):
            rules.append({'source': 'partial', 'event': 'TIMEOUT_EXPIRED', 'actor': 'clock', 'window': 'after', 'target': 'refunded', 'recipient': 'buyer'})
    if c.get('dispute_symmetric', True):
        rules.append({'source': 'disputed', 'event': 'ARBITER_RELEASE', 'actor': 'arbiter', 'window': 'before', 'target': 'paid', 'recipient': 'seller'})
        rules.append({'source': 'disputed', 'event': 'ARBITER_REFUND', 'actor': 'arbiter', 'window': 'before', 'target': 'refunded', 'recipient': 'buyer'})
    return rules


def schema_ok_v2(c: Any) -> bool:
    if not isinstance(c, dict) or c.get('version') != 2:
        return False
    if c.get('kind') not in V2_CLASSES:
        return False
    if not _is_int(c.get('amount')) or not (1 <= c['amount'] <= MAX_KOPECKS):
        return False
    if not _is_int(c.get('deadline')) or not (1 <= c['deadline'] <= 365):
        return False
    if c.get('initial') not in ('created', 'locked'):
        return False
    rules = c.get('rules')
    if not isinstance(rules, list) or len(rules) > 40:
        return False
    for r in rules:
        if not isinstance(r, dict) or set(r) != _REQUIRED_RULE_KEYS:
            return False
        if not all(type(v) is str and 1 <= len(v) <= 80 for v in r.values()):
            return False
    if 'tranches' in c:
        t = c['tranches']
        if not isinstance(t, list) or not t or not all(_is_int(x) and x > 0 for x in t):
            return False
    if c['kind'] == 'rental_deposit':
        if not _is_int(c.get('rent_amount')) or not _is_int(c.get('deposit_amount')):
            return False
        if c['rent_amount'] < 0 or c['deposit_amount'] < 0:
            return False
    if c['kind'] == 'conditional_recurring':
        if not _is_int(c.get('per_step_max')) or not _is_int(c.get('max_steps')):
            return False
        if c['per_step_max'] <= 0 or c['max_steps'] <= 0:
            return False
    return True


def verify_v2(c: Any) -> dict[str, Any]:
    """Deterministic verifier for DSL v2 (0% LLM)."""
    if not schema_ok_v2(c):
        return {
            'ok': False,
            'errors': [_LABELS['schema_and_authority']],
            'traps': ['TRAP_INVARIANT_CONFLICT'],
            'properties': dict.fromkeys(_LABELS, False),
        }

    amount = c['amount']
    kind = c['kind']
    conservation_ok = not bool(c.get('double_payout'))

    if kind == 'milestone_service' and 'tranches' in c:
        if sum(c['tranches']) > amount:
            conservation_ok = False
        if sum(c['tranches']) != amount:
            conservation_ok = False
    if kind == 'rental_deposit':
        if c['rent_amount'] + c['deposit_amount'] != amount:
            conservation_ok = False
    if kind == 'conditional_recurring':
        if c['per_step_max'] > amount:
            conservation_ok = False
    if 'allocations_pct' in c:
        alloc = c['allocations_pct']
        if not isinstance(alloc, list) or not all(_is_int(x) and x >= 0 for x in alloc) or sum(alloc) != 100:
            conservation_ok = False
    if 'penalty_amount' in c:
        pen = c['penalty_amount']
        if not _is_int(pen) or pen < 0 or pen > amount:
            conservation_ok = False

    circular_ok = not bool(c.get('circular_wait'))
    consistent_ok = not bool(c.get('contradictory_rules'))
    unilateral_ok = not bool(c.get('unilateral_capture'))
    dispute_ok = bool(c.get('dispute_symmetric', True))

    rules = c['rules']
    rules_nonempty = len(rules) > 0
    determinism_ok = True
    terminal_ok = not bool(c.get('double_payout'))
    selector_outcomes: dict[tuple[str, str, str, str], set[tuple[str, str]]] = {}
    selector_counts: dict[tuple[str, str, str, str], int] = {}

    for r in rules:
        src = r['source']
        sel = (src, r['event'], r['actor'], r['window'])
        selector_counts[sel] = selector_counts.get(sel, 0) + 1
        selector_outcomes.setdefault(sel, set()).add((r['target'], r['recipient']))
        if src in TERMINAL_STATES:
            terminal_ok = False
            conservation_ok = False
        if (
            (r['recipient'] in ('seller', 'split_rent_deposit') and r['actor'] == 'seller')
            or r['event'] == 'request_payment'
            or (src in ('locked', 'partial') and r['recipient'] in ('seller', 'split_rent_deposit') and r['actor'] not in ('buyer', 'clock', 'oracle', 'arbiter'))
        ):
            unilateral_ok = False

    for sel, cnt in selector_counts.items():
        if len(selector_outcomes[sel]) > 1:
            consistent_ok = False
            determinism_ok = False
        elif cnt > 1:
            determinism_ok = False

    has_timeout_rule = _has_timeout_rule(rules)
    timeout_ok = (c.get('has_timeout_exit', True) is True) and has_timeout_rule
    if kind in ('milestone_service', 'conditional_recurring') and any(r['target'] == 'partial' for r in rules):
        if not any(
            r['source'] == 'partial'
            and r['event'] in ('TIMEOUT_EXPIRED', 'timeout')
            and r['actor'] == 'clock'
            and r['window'] == 'after'
            and r['target'] == 'refunded'
            and r['recipient'] == 'buyer'
            for r in rules
        ):
            timeout_ok = False

    release_checker = _EXPECTED_RELEASE_RULES[kind]
    has_release_rule = any(release_checker(r) for r in rules)

    has_arbiter_release = any(
        r['source'] == 'disputed' and r['event'] in ('ARBITER_RELEASE', 'dispute_release')
        and r['actor'] == 'arbiter' and r['target'] == 'paid' and r['recipient'] == 'seller'
        for r in rules
    )
    has_arbiter_refund = any(
        r['source'] == 'disputed' and r['event'] in ('ARBITER_REFUND', 'dispute_refund')
        and r['actor'] == 'arbiter' and r['target'] == 'refunded' and r['recipient'] == 'buyer'
        for r in rules
    )
    has_dispute_rules = (not dispute_ok) or (has_arbiter_release and has_arbiter_refund)

    transitions, terminals = _v2_transitions(c)
    graph_ok, _trapped = _check_graph_no_deadlock(transitions, 'locked', terminals)

    props = {
        'schema_and_authority': rules_nonempty,
        'conservation': conservation_ok,
        'timeout_exit': timeout_ok and graph_ok,
        'terminal_finality': terminal_ok,
        'no_circular_wait': circular_ok,
        'consistent_outcomes': consistent_ok,
        'conditional_payout': unilateral_ok,
        'dispute_symmetry': dispute_ok and has_dispute_rules,
        'determinism': consistent_ok and determinism_ok,
        'release_path': circular_ok and consistent_ok and has_release_rule,
    }

    traps: list[str] = []
    if not props['timeout_exit'] or not props['no_circular_wait']:
        traps.append('TRAP_DEADLOCK')
    if not props['conservation'] or not props['consistent_outcomes'] or not props['terminal_finality']:
        traps.append('TRAP_INVARIANT_CONFLICT')
    if not props['conditional_payout'] or not props['dispute_symmetry']:
        traps.append('TRAP_UNILATERAL_CAPTURE')

    return {
        'ok': all(props.values()),
        'errors': [_LABELS[k] for k, ok in props.items() if not ok],
        'traps': traps,
        'properties': props,
    }


def _check_graph_no_deadlock(
    transitions: dict[str, list[str]],
    initial_state: str,
    terminal_states: set[str],
) -> tuple[bool, set[str]]:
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

    rev: dict[str, list[str]] = {s: [] for s in reachable}
    for src in reachable:
        for dst in transitions.get(src, []):
            if dst in reachable:
                rev[dst].append(src)

    can_exit = {s for s in reachable if s in terminal_states}
    q = deque(can_exit)
    while q:
        node = q.popleft()
        for prev in rev.get(node, []):
            if prev not in can_exit:
                can_exit.add(prev)
                q.append(prev)
    trapped = reachable - can_exit
    return len(trapped) == 0, trapped


def explore_v2(c: Any) -> dict[str, Any]:
    """Explore DSL v2 state graph for deadlocks and invariant violations."""
    verdict = verify_v2(c)
    if not schema_ok_v2(c):
        return {'verdict': verdict, 'states': 0, 'edges': 0, 'counterexamples': {'schema': []}}
    transitions, terminals = _v2_transitions(c)
    no_deadlock, trapped = _check_graph_no_deadlock(transitions, 'locked', terminals)
    failures: dict[str, Any] = {}
    if not no_deadlock:
        failures['Нет гарантированного возврата'] = [{'trapped_states': sorted(trapped)}]
    if not verdict['properties']['no_circular_wait']:
        failures['Круговая зависимость'] = [{'state': 'waiting_confirmation'}]
    if not verdict['properties']['conservation']:
        failures['Нарушение сохранения средств'] = [{'amount': c['amount']}]
    if not verdict['properties']['consistent_outcomes']:
        failures['Противоречие исходов'] = [{'kind': c['kind']}]
    if not verdict['properties']['conditional_payout']:
        failures['Односторонний захват средств'] = [{'kind': c['kind']}]
    if not verdict['properties']['dispute_symmetry']:
        failures['Несимметричный спор'] = [{'kind': c['kind']}]
    edges = sum(len(v) for v in transitions.values())
    return {
        'verdict': verdict,
        'states': len(transitions),
        'edges': edges,
        'counterexamples': failures,
        'scope': 'DSL v2 граф состояний всех 5 классов сделок (детерминированная проверка без LLM).',
    }


def _to_kopecks(val: Any) -> int:
    if type(val) is int:
        return val
    from decimal import Decimal
    if isinstance(val, Decimal):
        return int(val * 100)
    if isinstance(val, str):
        return int(Decimal(val.replace(' ', '').replace(',', '.')) * 100)
    raise ValueError('Некорректная сумма события')


def simulate_v2(c: dict[str, Any], events: list[dict[str, Any]]) -> dict[str, Any]:
    """Deterministic step-by-step emulator for DSL v2 (0% LLM, integer kopecks)."""
    verdict = verify_v2(c)
    if not verdict['ok']:
        raise ValueError('Контракт DSL v2 не прошёл верификацию')
    if not isinstance(events, list) or len(events) > 1000:
        raise ValueError('Некорректный список событий')

    amount = c['amount']
    kind = c['kind']
    deadline = c['deadline']
    state = 'created'
    escrow = 0
    buyer_bal = 0
    seller_bal = 0
    total_funded = 0
    contributions: dict[str, int] = {}
    paid_tranches: set[int] = set()
    steps_done = 0
    last_day = 0
    seen_event_ids: set[str] = set()
    ledger: list[dict[str, Any]] = []
    trace: list[dict[str, Any]] = []
    events_history: list[str] = []

    def _record(ev_name: str, ev_actor: str, ev_day: int, prev_state: str, frm: str, to: str, amt: int) -> None:
        if amt > 0:
            ledger.append({
                'seq': len(ledger) + 1,
                'event': ev_name,
                'from_wallet': frm,
                'to_wallet': to,
                'amount_kopecks': amt,
            })
        trace.append({
            'event': ev_name,
            'actor': ev_actor,
            'day': ev_day,
            'from': prev_state,
            'to': state,
            'balances': {'escrow': escrow, 'buyer': buyer_bal, 'seller': seller_bal},
        })
        events_history.append(ev_name)
        assert escrow >= 0 and buyer_bal >= 0 and seller_bal >= 0
        assert escrow + buyer_bal + seller_bal == total_funded

    for raw in events:
        if not isinstance(raw, dict):
            raise ValueError('Некорректное событие')
        ev = raw.get('event') or raw.get('type')
        if not isinstance(ev, str):
            raise ValueError('Отсутствует тип события')
        event_id = raw.get('event_id')
        if isinstance(event_id, str):
            if event_id in seen_event_ids:
                continue
            seen_event_ids.add(event_id)

        prev = state
        if 'actor' in raw and raw['actor'] is not None:
            actor = raw['actor']
            if not isinstance(actor, str):
                raise ValueError('Некорректный инициатор события')
        elif ev in ('TIMEOUT_EXPIRED', 'timeout'):
            actor = 'clock'
        else:
            actor = ''

        days_elapsed = raw.get('days_elapsed', raw.get('day', last_day))
        if not _is_int(days_elapsed) or days_elapsed < 0:
            raise ValueError('Некорректный день события')
        if days_elapsed < last_day:
            raise ValueError('Время симуляции не может идти назад')
        last_day = days_elapsed

        if state in TERMINAL_STATES:
            _record(ev, actor, days_elapsed, prev, 'none', 'none', 0)
            continue

        if ev in ('FUND', 'CONTRIBUTE'):
            if 'amount_kopecks' in raw:
                fund_amt = raw['amount_kopecks']
            elif 'amount_rub' in raw:
                fund_amt = _to_kopecks(raw['amount_rub'])
            else:
                fund_amt = amount
            if not _is_int(fund_amt) or fund_amt <= 0:
                raise ValueError('Сумма пополнения должна быть положительным целым в копейках')
            if kind == 'crowdfund_refund':
                if not actor or actor == 'seller':
                    _record(ev, actor, days_elapsed, prev, 'none', 'none', 0)
                    continue
                if escrow + fund_amt > amount:
                    raise ValueError('Сумма сборов превышает целевую сумму')
                contributions[actor] = contributions.get(actor, 0) + fund_amt
                escrow += fund_amt
                total_funded += fund_amt
                state = 'locked'
                _record(ev, actor, days_elapsed, prev, actor, 'escrow', fund_amt)
            else:
                if actor != 'buyer':
                    _record(ev, actor, days_elapsed, prev, 'none', 'none', 0)
                    continue
                if state != 'created' or fund_amt != amount:
                    raise ValueError('Резервирование должно соответствовать сумме контракта')
                escrow += fund_amt
                total_funded += fund_amt
                state = 'locked'
                _record(ev, actor, days_elapsed, prev, actor, 'escrow', fund_amt)
            continue

        if state == 'created':
            if ev == 'CANCEL' and actor == 'buyer':
                state = 'cancelled'
                _record(ev, actor, days_elapsed, prev, 'none', 'none', 0)
                continue
            if ev in ('TIMEOUT_EXPIRED', 'timeout') and actor == 'clock' and days_elapsed >= deadline:
                state = 'cancelled'
                _record(ev, actor, days_elapsed, prev, 'none', 'none', 0)
                continue
            _record(ev, actor, days_elapsed, prev, 'none', 'none', 0)
            continue

        if ev in ('TIMEOUT_EXPIRED', 'timeout'):
            if actor != 'clock' or days_elapsed < deadline:
                _record(ev, actor, days_elapsed, prev, 'none', 'none', 0)
                continue
            refund_amt = escrow
            escrow = 0
            buyer_bal += refund_amt
            state = 'refunded'
            _record(ev, actor, days_elapsed, prev, 'escrow', 'buyer', refund_amt)
            continue

        if ev == 'CANCEL':
            if actor != 'buyer' or state == 'disputed':
                _record(ev, actor, days_elapsed, prev, 'none', 'none', 0)
                continue
            refund_amt = escrow
            escrow = 0
            buyer_bal += refund_amt
            state = 'cancelled' if refund_amt == total_funded else 'refunded'
            _record(ev, actor, days_elapsed, prev, 'escrow', 'buyer', refund_amt)
            continue

        if ev in ('OPEN_DISPUTE', 'dispute_opened') and actor == 'buyer' and days_elapsed < deadline:
            if state in ('locked', 'partial') and kind != 'crowdfund_refund':
                state = 'disputed'
            _record(ev, actor, days_elapsed, prev, 'none', 'none', 0)
            continue

        if ev == 'DAMAGE_CLAIM' and kind == 'rental_deposit' and actor in ('buyer', 'seller') and days_elapsed < deadline:
            if state == 'locked':
                state = 'disputed'
            _record(ev, actor, days_elapsed, prev, 'none', 'none', 0)
            continue

        if state == 'disputed':
            if ev in ('ARBITER_REFUND', 'dispute_refund') and actor == 'arbiter':
                refund_amt = escrow
                escrow = 0
                buyer_bal += refund_amt
                state = 'refunded'
                _record(ev, actor, days_elapsed, prev, 'escrow', 'buyer', refund_amt)
            elif ev in ('ARBITER_RELEASE', 'dispute_release') and actor == 'arbiter':
                pay_amt = escrow
                escrow = 0
                seller_bal += pay_amt
                state = 'paid'
                _record(ev, actor, days_elapsed, prev, 'escrow', 'seller', pay_amt)
            elif ev == 'ARBITER_SPLIT' and actor == 'arbiter' and kind == 'rental_deposit':
                damage = raw.get('damage_kopecks', 0)
                if not _is_int(damage) or not (0 <= damage <= c['deposit_amount']):
                    raise ValueError('Ущерб не может превышать страховой залог')
                to_seller = min(escrow, c['rent_amount'] + damage)
                to_buyer = escrow - to_seller
                escrow = 0
                seller_bal += to_seller
                buyer_bal += to_buyer
                state = 'paid'
                if to_seller > 0:
                    ledger.append({'seq': len(ledger) + 1, 'event': ev, 'from_wallet': 'escrow', 'to_wallet': 'seller', 'amount_kopecks': to_seller})
                if to_buyer > 0:
                    ledger.append({'seq': len(ledger) + 1, 'event': ev, 'from_wallet': 'escrow', 'to_wallet': 'buyer', 'amount_kopecks': to_buyer})
                trace.append({'event': ev, 'actor': actor, 'day': days_elapsed, 'from': prev, 'to': state, 'balances': {'escrow': escrow, 'buyer': buyer_bal, 'seller': seller_bal}})
                events_history.append(ev)
                assert escrow + buyer_bal + seller_bal == total_funded
            else:
                _record(ev, actor, days_elapsed, prev, 'none', 'none', 0)
            continue

        # Normal execution events per deal class
        if kind == 'escrow_delivery' and ev in ('CONFIRM_DELIVERY', 'delivery_confirmed') and actor == 'buyer':
            if days_elapsed >= deadline:
                _record(ev, actor, days_elapsed, prev, 'none', 'none', 0)
                continue
            pay_amt = escrow
            escrow = 0
            seller_bal += pay_amt
            state = 'paid'
            _record(ev, actor, days_elapsed, prev, 'escrow', 'seller', pay_amt)
        elif kind == 'milestone_service' and ev in ('APPROVE_TRANCHE', 'milestone_accepted') and actor == 'buyer':
            if days_elapsed >= deadline:
                _record(ev, actor, days_elapsed, prev, 'none', 'none', 0)
                continue
            idx = raw.get('tranche_index', len(paid_tranches))
            tranches = c['tranches']
            if not _is_int(idx) or not (0 <= idx < len(tranches)) or idx in paid_tranches:
                _record(ev, actor, days_elapsed, prev, 'none', 'none', 0)
                continue
            pay_amt = min(escrow, tranches[idx])
            paid_tranches.add(idx)
            escrow -= pay_amt
            seller_bal += pay_amt
            state = 'paid' if escrow == 0 else 'partial'
            _record(ev, actor, days_elapsed, prev, 'escrow', 'seller', pay_amt)
        elif kind == 'rental_deposit' and ev in ('ASSET_RETURNED_OK', 'asset_returned') and actor == 'buyer':
            if days_elapsed >= deadline:
                _record(ev, actor, days_elapsed, prev, 'none', 'none', 0)
                continue
            to_seller = min(escrow, c['rent_amount'])
            to_buyer = escrow - to_seller
            escrow = 0
            seller_bal += to_seller
            buyer_bal += to_buyer
            state = 'paid'
            if to_seller > 0:
                ledger.append({'seq': len(ledger) + 1, 'event': ev, 'from_wallet': 'escrow', 'to_wallet': 'seller', 'amount_kopecks': to_seller})
            if to_buyer > 0:
                ledger.append({'seq': len(ledger) + 1, 'event': ev, 'from_wallet': 'escrow', 'to_wallet': 'buyer', 'amount_kopecks': to_buyer})
            trace.append({'event': ev, 'actor': actor, 'day': days_elapsed, 'from': prev, 'to': state, 'balances': {'escrow': escrow, 'buyer': buyer_bal, 'seller': seller_bal}})
            events_history.append(ev)
            assert escrow + buyer_bal + seller_bal == total_funded
        elif kind == 'crowdfund_refund' and ev in ('GOAL_REACHED', 'condition_confirmed') and actor == 'clock':
            if days_elapsed >= deadline:
                _record(ev, actor, days_elapsed, prev, 'none', 'none', 0)
                continue
            if escrow < amount:
                refund_amt = escrow
                escrow = 0
                buyer_bal += refund_amt
                state = 'refunded'
                _record(ev, actor, days_elapsed, prev, 'escrow', 'buyer', refund_amt)
            else:
                pay_amt = escrow
                escrow = 0
                seller_bal += pay_amt
                state = 'paid'
                _record(ev, actor, days_elapsed, prev, 'escrow', 'seller', pay_amt)
        elif kind == 'conditional_recurring' and ev in ('CONFIRM_STEP', 'condition_confirmed') and actor in ('oracle', 'buyer'):
            if days_elapsed >= deadline:
                _record(ev, actor, days_elapsed, prev, 'none', 'none', 0)
                continue
            step_amt = raw.get('amount_kopecks', c['per_step_max'])
            if 'amount_rub' in raw and 'amount_kopecks' not in raw:
                step_amt = _to_kopecks(raw['amount_rub'])
            if not _is_int(step_amt) or step_amt <= 0 or step_amt > c['per_step_max'] or steps_done >= c['max_steps'] or step_amt > escrow:
                _record(ev, actor, days_elapsed, prev, 'none', 'none', 0)
                continue
            steps_done += 1
            escrow -= step_amt
            seller_bal += step_amt
            if steps_done >= c['max_steps']:
                leftover = escrow
                escrow = 0
                buyer_bal += leftover
                state = 'paid'
                ledger.append({'seq': len(ledger) + 1, 'event': ev, 'from_wallet': 'escrow', 'to_wallet': 'seller', 'amount_kopecks': step_amt})
                if leftover > 0:
                    ledger.append({'seq': len(ledger) + 1, 'event': 'MAX_STEPS_REFUND', 'from_wallet': 'escrow', 'to_wallet': 'buyer', 'amount_kopecks': leftover})
                trace.append({'event': ev, 'actor': actor, 'day': days_elapsed, 'from': prev, 'to': state, 'balances': {'escrow': escrow, 'buyer': buyer_bal, 'seller': seller_bal}})
                events_history.append(ev)
                assert escrow == 0 and escrow + buyer_bal + seller_bal == total_funded
            else:
                state = 'paid' if escrow == 0 else 'partial'
                _record(ev, actor, days_elapsed, prev, 'escrow', 'seller', step_amt)
        else:
            _record(ev, actor, days_elapsed, prev, 'none', 'none', 0)

    return {
        'state': state,
        'balances': {'escrow': escrow, 'buyer': buyer_bal, 'seller': seller_bal},
        'ledger': ledger,
        'trace': trace,
        'events_history': events_history,
        'contributions': contributions,
    }

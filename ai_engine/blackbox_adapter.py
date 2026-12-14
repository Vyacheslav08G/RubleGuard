"""Black-box adapter binding Sber7BlackBoxPort to RubleGuard core modules."""
from __future__ import annotations

from contextlib import contextmanager
from decimal import Decimal
import json
from pathlib import Path
import tempfile
from typing import Any, Literal
import weakref

from ai_engine import agent_runtime as rt, document_evidence, document_input, labtools
from ai_engine.consensus import text_guard
from ai_engine.deal_risks import assess_risk
from ai_engine.nl_parser import (
    build_v2_from_parsed,
    classify_deal_v2,
    extract_amounts_kopecks,
    extract_deadline_days,
    parse_nl_deal,
)
from technical import accounts, agreements, platform_extra, pii, speech_input
from technical.dsl_v2 import compose_v2, schema_ok_v2
from technical.engine import CLASSES, simulate, verify
from technical.modelcheck import explore

_STATUS_MAP = {
    'paid': 'COMPLETED',
    'refunded': 'REFUNDED',
    'cancelled': 'CANCELLED',
}

_KIND_EXPLANATIONS = {
    'escrow_delivery': 'Средства покупателя резервируются в виртуальном цифровом рубле; продавец получает выплату после подтверждения доставки до срока, при просрочке срабатывает автовозврат.',
    'milestone_service': 'Резерв выплачивается исполнителю поэтапно по мере приёмки траншей заказчиком; неиспользованный остаток возвращается при отмене или просрочке.',
    'rental_deposit': 'Оплата аренды и возвратный страховой залог разделены: после сдачи имущества без ущерба арендатору автоматически возвращается залог; при споре решает арбитр.',
    'crowdfund_refund': 'Взносы участников удерживаются в эскроу и переводятся получателю только при достижении 100% целевой суммы к сроку; при недоборе каждому участнику возвращается его доля.',
    'conditional_recurring': 'Выплаты производятся в пределах установленного лимита за подтверждённые события; неизрасходованный остаток автоматически возвращается плательщику по сроку.',
}


class RubleGuardBlackBoxSUT:
    """Adapter implementing tests.test_blackbox_sber7_spec.Sber7BlackBoxPort."""

    def __init__(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory(prefix='rg-blackbox-')
        self._finalizer = weakref.finalize(self, self._tmpdir.cleanup)
        self._db_path = Path(self._tmpdir.name) / 'blackbox.sqlite3'
        self._db_initialized = False
        self._buyer_id: int | None = None
        self._seller_id: int | None = None
        self._bilateral: dict[str, dict[str, Any]] = {}

    @contextmanager
    def _isolated_db(self):
        prev_db = accounts.DB
        accounts.DB = self._db_path
        try:
            if not self._db_initialized:
                accounts.init()
                platform_extra.init()
                rt.init()
                buyer = accounts.register({'name': 'BlackBox Buyer', 'login': 'bb_buyer', 'password': 'blackbox-buyer-pass-123'})
                seller = accounts.register({'name': 'BlackBox Seller', 'login': 'bb_seller', 'password': 'blackbox-seller-pass-123'})
                self._buyer_id = buyer['id']
                self._seller_id = seller['id']
                self._db_initialized = True
            yield
        finally:
            accounts.DB = prev_db

    def _new_ready_bilateral_task(self, terms: dict[str, Any]) -> tuple[str, str]:
        task = rt.create(self._buyer_id, {**terms, 'mode': 'offline', 'bilateral': True})
        task_id = task['id']
        for _ in range(rt.MAX_STEPS):
            if not rt.run_once():
                break
        inv = agreements.invite(self._buyer_id, task_id, demo_seconds=60)
        return task_id, inv['token']

    def _task_state(self, task_id: str) -> dict[str, Any]:
        with accounts.connection() as db:
            _, state = agreements.load(db, task_id, self._buyer_id)
            return state

    def interview(self, text: str, history: list[dict[str, str]] | None = None) -> dict[str, Any]:
        clean, masked = pii.sanitize_text(text)
        all_masked = set(masked)
        combined = clean
        if history:
            prev_parts: list[str] = []
            for m in history:
                if not isinstance(m, dict):
                    continue
                raw_part = m.get('user', '') or m.get('content', '')
                if raw_part:
                    clean_part, hist_masked = pii.sanitize_text(str(raw_part))
                    all_masked.update(hist_masked)
                    prev_parts.append(clean_part)
            prev_text = '\n'.join(prev_parts)
            if prev_text.strip():
                combined = f'{prev_text}\n{clean}'
        parsed = parse_nl_deal(combined)
        questions: list[str] = []
        if parsed['traps']:
            questions.append('Условия содержат риск блокировки или одностороннего захвата средств; укажите безопасное правило возврата.')
        else:
            if 'amount' in parsed['missing']:
                questions.append('Какая точная сумма сделки в рублях?')
            if 'deadline' in parsed['missing']:
                questions.append('Какой срок возврата средств при невыполнении условий (в днях)?')
            if 'kind' in parsed['missing']:
                questions.append('Какое событие должно подтвердить исполнение (получение товара, приёмка этапа, возврат имущества, сбор цели)?')
        return {
            'ready': bool(parsed['ok']),
            'clarifying_questions': questions,
            'parsed': parsed,
            'pii_warnings': sorted(all_masked),
        }

    def compose_dsl(self, deal_description: str) -> str:
        clean, _ = pii.sanitize_text(deal_description)
        parsed = parse_nl_deal(clean)
        dsl = build_v2_from_parsed(parsed)
        return json.dumps(dsl, ensure_ascii=False)

    def verify_dsl(self, dsl_code: str) -> dict[str, Any]:
        contract = json.loads(dsl_code)
        verdict = verify(contract)
        graph = explore(contract)
        passed = bool(verdict['ok'] and not graph['counterexamples'])
        return {
            'passed': passed,
            'errors': list(verdict.get('errors') or []),
            'traps': list(verdict.get('traps') or []),
            'properties': verdict.get('properties') or {},
        }

    def evaluate_deal_pipeline(self, text: str, use_critic: bool = True) -> dict[str, Any]:
        clean, masked = pii.sanitize_text(text)
        if not use_critic:
            # Single-pass naive extraction + basic schema check without trap guard or model-checking critic.
            amounts = extract_amounts_kopecks(clean)
            deadline = extract_deadline_days(clean)
            kind = classify_deal_v2(clean) or 'escrow_delivery'
            if not amounts or not deadline:
                return {
                    'verdict': 'REJECT',
                    'properties_passed': False,
                    'critic_mode': 'single_pass_no_critic',
                    'explanation': 'Однопроходный разбор не смог извлечь сумму или срок без уточняющих вопросов.',
                    'pii_warnings': masked,
                }
            naive = compose_v2(kind, amounts[0][2], deadline)
            ok = schema_ok_v2(naive)
            return {
                'verdict': 'ACCEPT' if ok else 'REJECT',
                'properties_passed': bool(ok),
                'critic_mode': 'single_pass_no_critic',
                'dsl': naive,
                'explanation': _KIND_EXPLANATIONS.get(kind, 'Базовая модель виртуального расчёта сформирована без критика.'),
                'pii_warnings': masked,
            }

        parsed = parse_nl_deal(clean)
        extra_risk = assess_risk(clean) or text_guard(clean)
        traps = list(parsed['traps'])
        if extra_risk and not traps:
            trap_code = 'TRAP_INVARIANT_CONFLICT' if extra_risk == 'contradiction' else 'TRAP_DEADLOCK'
            traps.append(trap_code)
            parsed = {**parsed, 'traps': traps, 'ok': False}

        if not parsed['amount'] or (not parsed['deadline'] and not traps):
            return {
                'verdict': 'REJECT',
                'properties_passed': False,
                'critic_mode': 'deterministic_modelcheck',
                'traps': traps,
                'explanation': 'Сделка отклонена: недостаточно однозначных параметров или обнаружены риски условий.',
                'pii_warnings': masked,
            }

        dsl = build_v2_from_parsed(parsed)
        critic_res = labtools.critic({'contract': dsl, 'ai': False})
        verdict = critic_res['verdict']
        graph = critic_res['graph']
        ok = bool(parsed['ok'] and verdict['ok'] and not graph['counterexamples'])
        if ok:
            explanation = _KIND_EXPLANATIONS.get(dsl['kind'], 'Контракт прошёл детерминированную верификацию и проверку достижимости.')
        else:
            reasons = verdict['errors'] or ['Обнаружены пропуски параметров или опасные финансовые условия']
            explanation = 'Сделка отклонена: ' + '; '.join(reasons)
        return {
            'verdict': 'ACCEPT' if ok else 'REJECT',
            'properties_passed': ok,
            'critic_mode': 'deterministic_modelcheck',
            'traps': verdict.get('traps') or traps,
            'dsl': dsl,
            'explanation': explanation,
            'pii_warnings': masked,
        }

    def emulate(self, dsl_code: str, events: list[dict[str, Any]]) -> Any:
        from tests.test_blackbox_sber7_spec import EmulationResultSpec, LedgerEntrySpec

        contract = json.loads(dsl_code)
        res = simulate(contract, events)
        status = _STATUS_MAP.get(res['state'], res['state'].upper())
        bal = res['balances']
        balances = {
            'buyer': Decimal(bal['buyer']) / Decimal(100),
            'seller': Decimal(bal['seller']) / Decimal(100),
        }
        locked_escrow_rub = Decimal(bal['escrow']) / Decimal(100)
        ledger = [
            LedgerEntrySpec(
                seq=entry['seq'],
                event=entry['event'],
                from_wallet=entry['from_wallet'],
                to_wallet=entry['to_wallet'],
                amount_rub=Decimal(entry['amount_kopecks']) / Decimal(100),
            )
            for entry in res.get('ledger', [])
        ]
        return EmulationResultSpec(
            status=status,
            balances=balances,
            locked_escrow_rub=locked_escrow_rub,
            ledger=ledger,
            events_history=list(res.get('events_history') or []),
        )

    def extract_deal_from_document(self, content: bytes | str, filename: str) -> dict[str, Any]:
        ext = Path(filename).suffix.lower() or '.txt'
        if isinstance(content, bytes):
            text = document_input.extract_bounded(ext, content)
        else:
            text = str(content)
        normalized = document_evidence.normalize(text)
        clean, masked = pii.sanitize_text(normalized)
        parsed = parse_nl_deal(clean)
        if not parsed['amount']:
            raise ValueError('Не удалось извлечь сумму из документа')
        return {
            'kind': parsed['kind_v2'] or 'escrow_delivery',
            'amount_rub': Decimal(parsed['amount']) / Decimal(100),
            'amount_kopecks': parsed['amount'],
            'deadline_days': parsed['deadline'],
            'traps': parsed['traps'],
            'pii_warnings': masked,
        }

    def ingest_voice_command(self, transcript_or_audio: bytes | str) -> dict[str, Any]:
        if isinstance(transcript_or_audio, bytes):
            import base64
            text = speech_input.transcribe({'pcm': base64.b64encode(transcript_or_audio).decode()})['text']
        else:
            text = str(transcript_or_audio)
        clean, masked = pii.sanitize_text(text)
        parsed = parse_nl_deal(clean)
        return {
            'accepted': bool(parsed['ok']),
            'text': clean,
            'parsed': parsed,
            'pii_warnings': masked,
        }

    def bilateral_action(
        self,
        deal_id: str,
        actor: Literal['buyer', 'seller'],
        action: Literal['propose', 'approve', 'edit', 'reject'],
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        default_terms = {'kind': 'delivery', 'amount': 150000, 'deadline': 7}
        if payload and {'kind', 'amount', 'deadline'} <= set(payload) and payload['kind'] in CLASSES:
            terms = {k: payload[k] for k in ('kind', 'amount', 'deadline')}
        else:
            terms = None

        with self._isolated_db():
            rec = self._bilateral.get(deal_id)
            if rec is None:
                init_terms = terms or dict(default_terms)
                task_id, token = self._new_ready_bilateral_task(init_terms)
                rec = {
                    'task_id': task_id,
                    'token': token,
                    'terms': init_terms,
                    'version': 1,
                    'buyer_approved': False,
                    'seller_approved': False,
                    'rejected': False,
                }
                self._bilateral[deal_id] = rec

            if action in ('propose', 'edit'):
                new_terms = terms or rec['terms']
                if action == 'propose' or rec['rejected'] or new_terms != rec['terms'] or rec['buyer_approved'] or rec['seller_approved']:
                    # Supersede prior agreement version via a fresh bilateral task + new invite hash.
                    task_id, token = self._new_ready_bilateral_task(new_terms)
                    rec['task_id'] = task_id
                    rec['token'] = token
                    rec['terms'] = new_terms
                rec['version'] += 1
                rec['rejected'] = False
                rec['buyer_approved'] = actor == 'buyer'
                rec['seller_approved'] = actor == 'seller'
                if actor == 'seller':
                    agreements.seller_access(rec['task_id'], rec['token'], 'decision', uid=self._seller_id, accept=True)
            elif action == 'approve':
                if rec['rejected']:
                    task_id, token = self._new_ready_bilateral_task(rec['terms'])
                    rec['task_id'] = task_id
                    rec['token'] = token
                    rec['rejected'] = False
                if actor == 'buyer':
                    rec['buyer_approved'] = True
                elif actor == 'seller':
                    state = self._task_state(rec['task_id'])
                    if (state.get('agreement') or {}).get('status') == 'invited':
                        agreements.seller_access(rec['task_id'], rec['token'], 'decision', uid=self._seller_id, accept=True)
                    rec['seller_approved'] = True
                else:
                    raise ValueError(f'Unknown actor: {actor}')
            elif action == 'reject':
                state = self._task_state(rec['task_id'])
                if (state.get('agreement') or {}).get('status') == 'invited':
                    agreements.seller_access(rec['task_id'], rec['token'], 'decision', uid=self._seller_id, accept=False)
                else:
                    rt.cancel(self._buyer_id, rec['task_id'])
                rec['buyer_approved'] = False
                rec['seller_approved'] = False
                rec['rejected'] = True
            else:
                raise ValueError(f'Unknown bilateral action: {action}')

            state = self._task_state(rec['task_id'])
            frozen = agreements.frozen(state)
            can_execute = bool(not rec['rejected'] and rec['buyer_approved'] and rec['seller_approved'] and frozen)
            return {
                'deal_id': deal_id,
                'task_id': rec['task_id'],
                'version': rec['version'],
                'buyer_approved': rec['buyer_approved'],
                'seller_approved': rec['seller_approved'],
                'rejected': rec['rejected'],
                'frozen_sha256': (state.get('agreement') or {}).get('frozen_sha256'),
                'can_execute': can_execute,
            }


def create_blackbox_sut() -> RubleGuardBlackBoxSUT:
    return RubleGuardBlackBoxSUT()

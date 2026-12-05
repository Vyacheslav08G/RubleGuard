import json
from decimal import Decimal
from ai_engine import ai
from ai_engine.usage import record_usage
from scripts.usage_report import summarize


def test_provider_usage_is_recorded_without_prompt_or_key(tmp_path, monkeypatch):
    log = tmp_path / 'usage.jsonl'
    monkeypatch.setenv('RG_USAGE_LOG', str(log))
    monkeypatch.setenv('GIGACHAT_ACCESS_TOKEN', 'secret-test-token')
    response = {'usage': {'prompt_tokens': 100, 'completion_tokens': 20,
                          'precached_prompt_tokens': 50, 'total_tokens': 120},
                'choices': [{'message': {'content': 'private-result'}}]}
    monkeypatch.setattr(ai, 'request', lambda *args: response)
    assert ai.completion({'model': 'test', 'messages': [{'content':'private-prompt'}]}) is response
    content = log.read_text()
    assert 'private-' not in content and 'secret-test-token' not in content
    row = json.loads(content)
    report = summarize([row], {'test': Decimal('2')})['test']
    assert report['complete_billing_usage'] and report['estimated_rub'] == '0.24'
    assert report['usage']['total_tokens']['observed'] == 120


def test_unknown_usage_and_failed_calls_are_not_free(tmp_path, monkeypatch):
    log = tmp_path / 'usage.jsonl'
    monkeypatch.setenv('RG_USAGE_LOG', str(log))
    record_usage('test', {}, 0.1, True)
    record_usage('test', None, 0.2, False)
    rows = [json.loads(line) for line in log.read_text().splitlines()]
    report = summarize(rows, {'test': Decimal('2')})['test']
    assert report['usage']['total_tokens']['observed'] is None
    assert report['estimated_rub'] is None
    assert report['failures'] == 1

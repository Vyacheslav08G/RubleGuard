from ai_engine import interview
from test_accounts import backend, client, person


def test_local_text_clarification_and_rejected_conditions(backend):
    api = client(backend)
    api('/api/account/register', person('demo_reader'))
    _, task, _ = api('/api/account/interview/start', {'mode': 'offline'})
    def message(revision, text):
        return api('/api/account/interview/message', {
            'id': task['id'], 'revision': revision, 'message': text,
        })[1]
    first = message(0, 'Поставка на 150 000,05 рублей')
    assert first['proposal'] is None and 'дней' in first['questions'][0]
    proposal = message(1, 'Возврат через 7 дней')['proposal']
    assert proposal == {'kind': 'delivery', 'amount': 15000005, 'deadline': 7}
    rejected = message(2, 'Выплатить только половину, остаток позже')
    assert rejected['questions'] and rejected['proposal'] is None
    assert api('/api/account/interview/confirm', {'id': task['id'], 'revision': 3})[0] == 409
    assert not message(3, '7 дней')['proposal']
    assert message(4, 'Услуга на 12,40 ₽, возврат через 3 дня')['proposal'] == {
        'kind': 'service', 'amount': 1240, 'deadline': 3,
    }


def test_manual_finish_after_interview_budget(backend, monkeypatch):
    monkeypatch.setattr(interview, 'MAX_TURNS', 1)
    api = client(backend)
    api('/api/account/register', person('finish_interview'))
    _, t, _ = api('/api/account/interview/start', {'mode': 'offline'})
    path = '/api/account/interview/message'
    assert api(path, {'id': t['id'], 'revision': 0, 'message': 'Поставка на 12 рублей'})[0] == 200
    manual = {'id': t['id'], 'revision': 1, 'terms': {'kind': 'delivery', 'amount': 1200, 'deadline': 3}}
    assert api(path, manual)[0] == 200
    assert api(path, dict(manual, revision=2))[0] == 409
    assert api('/api/account/interview/confirm', {'id': t['id'], 'revision': 2})[0] == 200


def test_demo_check_is_isolated(monkeypatch, tmp_path, capsys):
    import launch
    monkeypatch.setenv('DATABASE_URL', 'postgresql://unused.invalid/never-connect')
    monkeypatch.setenv('GIGACHAT_ACCESS_TOKEN', 'unused')
    monkeypatch.setenv('RG_DEMO_DB', str(tmp_path / 'external.sqlite'))
    assert launch.main(['--demo', '--check']) == 0
    assert 'SQLite' in capsys.readouterr().out
    assert not (tmp_path / 'external.sqlite').exists()


def test_laboratory_works_with_trailing_slash(backend):
    from urllib.request import urlopen
    with urlopen(backend + '/advanced/') as direct, urlopen(backend + '/advanced') as canonical:
        assert direct.read() == canonical.read()


def test_web_benchmark_matches_jury_dataset(backend):
    import hashlib
    from pathlib import Path
    from competition import evaluate, load_cases
    source = Path(__file__).resolve().parents[1] / 'benchmarks/synthetic.json'
    api = client(backend)
    status, result, _ = api('/api/benchmark', {})
    assert status == 200
    assert result['dataset_sha256'] == hashlib.sha256(source.read_bytes()).hexdigest()
    assert [(r['id'], r['properties']) for r in result['rows']] == [
        (r['id'], r['properties']) for r in evaluate(load_cases(source))['rows']]
    assert all(r['kind'] and r['case'] > 0 for r in result['rows'])

import base64
import pytest
from technical import speech_input
from technical.accounts import AccountError
from test_accounts import backend

def test_pcm_validation():
    raw=b'\x00\x00'*16000
    assert speech_input.decode_audio({'pcm':base64.b64encode(raw).decode()})==raw
    for value in ('!','',base64.b64encode(b'a'*9001).decode(), 'a'*2600001,None):
        with pytest.raises(AccountError):speech_input.decode_audio({'pcm':value})

def test_missing_model(monkeypatch,tmp_path):
    monkeypatch.setenv('RG_VOSK_MODEL',str(tmp_path/'missing'))
    with pytest.raises(AccountError) as err:
        speech_input.transcribe({'pcm':base64.b64encode(b'\x00\x00'*16000).decode()})
    assert err.value.status==503

def test_recognizer_with_mock(monkeypatch,tmp_path):
    import sys,types,json
    (tmp_path/'am').mkdir();(tmp_path/'am'/'final.mdl').touch()
    monkeypatch.setenv('RG_VOSK_MODEL',str(tmp_path))
    monkeypatch.setattr(speech_input,'_model',None)
    class Recognizer:
        def __init__(self,model,rate):assert rate==16000
        def AcceptWaveform(self,data):return False
        def FinalResult(self):return json.dumps({'text':'поставка на пять тысяч рублей'})
    monkeypatch.setitem(sys.modules,'vosk',types.SimpleNamespace(Model=lambda p:object(),KaldiRecognizer=Recognizer,SetLogLevel=lambda n:None))
    result=speech_input.transcribe({'pcm':base64.b64encode(b'\x00\x00'*16000).decode()})
    assert result['text']=='поставка на пять тысяч рублей' and result['requires_confirmation']


def test_speech_endpoint_authentication(backend,monkeypatch):
    from test_accounts import client,person
    a=client(backend)
    payload={'pcm':base64.b64encode(b'\x00\x00'*16000).decode()}
    assert a('/api/account/speech',payload)[0]==401
    uid=a('/api/account/register',person('voiceuser'))[1]['user']['id']
    monkeypatch.setattr(speech_input,'transcribe',lambda data:{'text':'четырнадцать тысяч рублей','engine':'vosk-ru','requires_confirmation':True})
    assert a('/api/account/speech',dict(payload,owner_id='other'))[0]==409
    assert a('/api/account/speech',dict(payload,owner_id=uid),{'Origin':'https://other.test'})[0]==403
    code,result,_=a('/api/account/speech',dict(payload,owner_id=uid))
    assert code==200 and result['text']=='четырнадцать тысяч рублей'


def test_one_minute_pcm_bound():
    raw=b'\x00\x00'*(speech_input.SAMPLE_RATE*60)
    assert speech_input.decode_audio({'pcm':base64.b64encode(raw).decode()})==raw
    with pytest.raises(AccountError):
        speech_input.decode_audio({'pcm':base64.b64encode(raw+b'\x00\x00').decode()})

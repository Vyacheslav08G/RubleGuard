import base64
import pytest
from technical import speech_input
from technical.accounts import AccountError

def test_pcm_validation():
    raw=b'\x00\x00'*16000
    assert speech_input.decode_audio({'pcm':base64.b64encode(raw).decode()})==raw
    for value in ('!','',base64.b64encode(b'a'*9001).decode(), 'a'*900000,None):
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

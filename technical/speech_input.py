"""Bounded opt-in Russian speech transcription; no audio persistence."""
import base64
import binascii
import importlib.util
import json
import os
import threading
from pathlib import Path
from technical.accounts import AccountError

SAMPLE_RATE=16000
MAX_SECONDS=60
MAX_BYTES=SAMPLE_RATE*2*MAX_SECONDS
_lock=threading.Lock()
_model=None


def resolve_model_path() -> Path | None:
    env_val = os.getenv('RG_VOSK_MODEL')
    if env_val:
        candidate = Path(env_val)
        return candidate if (candidate / 'am' / 'final.mdl').is_file() else None
    for candidate in (Path('/opt/rg-speech/vosk-model-small-ru-0.22'), Path('/opt/rg-speech')):
        if (candidate / 'am' / 'final.mdl').is_file():
            return candidate
    return None


def available() -> bool:
    return importlib.util.find_spec('vosk') is not None and resolve_model_path() is not None

def decode_audio(data):
    encoded=data.get('pcm')
    if not isinstance(encoded,str) or len(encoded)>((MAX_BYTES+2)//3)*4:
        raise AccountError('Запись должна быть не длиннее 60 секунд.',413)
    try:raw=base64.b64decode(encoded,validate=True)
    except (ValueError,binascii.Error):raise AccountError('Некорректная запись.',422) from None
    if len(raw)<SAMPLE_RATE//2 or len(raw)>MAX_BYTES or len(raw)%2:
        raise AccountError('Запись слишком короткая или повреждена.',422)
    return raw

def transcribe(data):
    raw=decode_audio(data)
    if not _lock.acquire(blocking=False):
        raise AccountError('Распознавание занято. Попробуйте ещё раз.',429)
    try:
        global _model
        path=resolve_model_path()
        if path is None:
            raise AccountError('Русская модель распознавания ещё не установлена на сервере.',503)
        try:
            from vosk import Model,KaldiRecognizer,SetLogLevel
            SetLogLevel(-1)
            if _model is None:_model=Model(str(path))
            rec=KaldiRecognizer(_model,SAMPLE_RATE)
            parts=[]
            for pos in range(0,len(raw),8000):
                if rec.AcceptWaveform(raw[pos:pos+8000]):
                    parts.append(json.loads(rec.Result()).get('text',''))
            parts.append(json.loads(rec.FinalResult()).get('text',''))
            result=' '.join(' '.join(parts).split())[:2000]
        except ImportError:
            raise AccountError('Серверный модуль распознавания не установлен.',503) from None
        except (RuntimeError,ValueError,OSError):
            raise AccountError('Сервер не смог распознать запись.',503) from None
        if not result:raise AccountError('Речь не обнаружена. Говорите ближе к микрофону.',422)
        return {'text':result,'engine':'vosk-ru','requires_confirmation':True}
    finally:_lock.release()

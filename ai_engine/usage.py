"""Opt-in aggregate provider usage telemetry, without prompts, identities or secrets."""
import json
import logging
import os
import time
from pathlib import Path

FIELDS = ('prompt_tokens', 'completion_tokens', 'precached_prompt_tokens', 'total_tokens')
logger = logging.getLogger(__name__)


def normalize_usage(response):
    usage = response.get('usage') if isinstance(response, dict) else None
    if not isinstance(usage, dict):
        return {key: None for key in FIELDS}
    return {key: usage[key] if type(usage.get(key)) is int and usage[key] >= 0 else None
            for key in FIELDS}


def record_usage(model, response, elapsed, success):
    """One row per HTTP completion attempt; retries and failures are separate."""
    target = os.getenv('RG_USAGE_LOG')
    if not target:
        return
    row = dict(schema=1, ts=int(time.time()), model=str(model or 'unknown')[:80],
               ok=bool(success), elapsed_ms=round(elapsed * 1000),
               usage=normalize_usage(response))
    try:
        # Owner-controlled file path; append only, restrictive creation mode.
        path = Path(target)
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            data = (json.dumps(row, ensure_ascii=False, separators=(',', ':')) + '\n').encode()
            if os.write(fd, data) != len(data):
                raise OSError('Incomplete usage record')
        finally:
            os.close(fd)
    except OSError:
        # Telemetry outage must not alter a contract decision; report incomplete measurement.
        logger.warning('Usage telemetry write failed; measurement may be incomplete.')

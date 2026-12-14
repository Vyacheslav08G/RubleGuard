"""Summarize actual GigaChat completion usage; unknown is never zero."""
import argparse
import json
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from statistics import median

FIELDS = ('prompt_tokens', 'completion_tokens', 'precached_prompt_tokens', 'total_tokens')


def summarize(rows, prices=None):
    prices = prices or {}
    groups = defaultdict(list)
    for row in rows:
        groups[row.get('model') or 'unknown'].append(row)
    result = {}
    for model, records in sorted(groups.items()):
        ok = [r for r in records if r.get('ok', r.get('success', False))]
        sums = {}
        for field in FIELDS:
            known = [
                r['usage'].get(field)
                for r in ok
                if isinstance(r.get('usage'), dict) and type(r['usage'].get(field)) is int
            ]
            sums[field] = {'observed': sum(known) if known else None,
                           'coverage': len(known), 'successful_calls': len(ok)}
        total = sums['total_tokens']
        complete = bool(records) and len(ok) == len(records) and total['coverage'] == len(ok)
        price = prices.get(model)
        cost = str(Decimal(total['observed']) * price / 1000) if complete and price is not None else None
        latencies = [r['elapsed_ms'] for r in ok if isinstance(r.get('elapsed_ms'), (int, float))]
        result[model] = dict(attempts=len(records), successes=len(ok),
                             failures=len(records)-len(ok), usage=sums,
                             median_success_ms=median(latencies) if latencies else None,
                             complete_billing_usage=complete,
                             rub_per_1000= str(price) if price is not None else None,
                             estimated_rub=cost)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('log', type=Path)
    parser.add_argument('--price', action='append', default=[], metavar='MODEL=RUB_PER_1000')
    args = parser.parse_args()
    prices = {}
    for item in args.price:
        model, value = item.split('=', 1)
        price = Decimal(value)
        if not price.is_finite() or price < 0:
            parser.error('Price must be finite and nonnegative')
        prices[model] = price
    rows = [json.loads(line) for line in args.log.read_text(encoding='utf-8').splitlines() if line.strip()]
    if not rows:
        parser.error('No recorded calls; measurement unavailable')
    print(json.dumps(summarize(rows, prices), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()

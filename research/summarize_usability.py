"""Aggregate anonymized observations by round, segment and scenario."""
import argparse
import csv
from collections import defaultdict
from pathlib import Path
from statistics import mean, median

FIELDS = ('participant_id', 'segment', 'round', 'scenario', 'commit')
FLAGS = ('success_without_help', 'critical_error', 'understood_verdict')


def summarize(rows):
    groups = defaultdict(list)
    seen = set()
    participants = set()
    for line, row in enumerate(rows, 2):
        try:
            participant, segment, session, scenario, commit = (row[k].strip() for k in FIELDS)
            key = (participant, session, scenario)
            if not all((participant, segment, session, scenario, commit)) or key in seen:
                raise ValueError('пропущен идентификатор или дублируется попытка')
            flags = [int(row[k]) for k in FLAGS]
            seconds, hints, rating = (int(row[k]) for k in ('duration_seconds', 'hints', 'rating_1_5'))
            if (any(n not in (0, 1) for n in flags) or seconds <= 0 or hints < 0
                    or not 1 <= rating <= 5 or (flags[0] and hints)):
                raise ValueError('проверьте время, оценку, подсказки и флаги 0/1')
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            raise ValueError(f'Строка {line}: {exc}') from exc
        seen.add(key)
        participants.add(participant)
        groups[(session, segment, scenario, commit)].append((*flags, seconds, rating))
    print(f'Уникальных участников: {len(participants)}. Наблюдений: {len(seen)}.')
    if groups:
        print('| Раунд / сегмент / сценарий / версия | Без помощи | Поняли вердикт | Медиана, с | Среднее, с | Оценка / 5 | Критические ошибки¹ |')
        print('|---|---:|---:|---:|---:|---:|---:|')
    for group, observations in sorted(groups.items()):
        success, critical, understood, times, ratings = zip(*observations)
        count = len(observations)
        print(f'| {" / ".join(group)} | {sum(success)}/{count} | {sum(understood)}/{count} | '
              f'{median(times):g} | {mean(times):.1f} | {mean(ratings):.2f} | {sum(critical)}/{count} |')
    if groups:
        print('¹ Попытки хотя бы с одной критической ошибкой.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('file', type=Path, nargs='?', default=Path(__file__).with_name('usability.csv'))
    with parser.parse_args().file.open(encoding='utf-8-sig', newline='') as records:
        try:
            summarize(csv.DictReader(records))
        except ValueError as error:
            parser.exit(2, f'{error}\n')

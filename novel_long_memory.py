"""Bounded local author review, sourced only from this book's accepted history."""

from collections import Counter, defaultdict
from functools import lru_cache
import re

import book_continuity
from scene_memory import alias_in, fact_fields, norm, words


_AFFIRMATIVE = {'да', 'верно', 'истина', 'true', 'подтверждено'}
_GENERIC = {'королева', 'глава', 'линия', 'последствие', 'сцена', 'часть', 'начало', 'конец'}


def _terms(text):
    return set(words(text)) - set(words(' '.join(_GENERIC)))


def _source(part):
    return dict(partId=part['id'], chapter=part['chapter'], title=part['title'])


def _consequences(parts, terms):
    if not terms:
        return []
    matches = []
    for index, part in enumerate(parts[:-1]):
        texts = [(part.get('aftermath', ''), '')]
        texts.extend((value, ' '.join(fields[1:]))
                     for key, value in part.get('changes', {}).items()
                     for fields, field in [fact_fields(key)] if field == 'aftermath')
        for value, label in texts:
            hits = _terms(value + ' ' + label) & terms
            if value.strip() and hits:
                matches.append((len(hits), index, value.strip()))
    result, seen = [], set()
    for _, index, value in sorted(matches, reverse=True):
        token = norm(value).rstrip('.!?…')
        if token not in seen:
            seen.add(token)
            result.append(dict(_source(parts[index]), text=value[:600]))
        if len(result) == 5:
            break
    return result


def _identity(parts_by_id, canonical, cue, continuity):
    candidates = []
    for key, value, part in canonical:
        fields, kind = fact_fields(key)
        alias = value.strip()
        if (len(fields) != 2 or not fields[1] or kind != 'alias'
                or norm(fields[0]) != 'псевдоним'
                or not re.fullmatch(r"[\w'’ -]{1,65}", alias)
                or norm(alias) in _AFFIRMATIVE | {'нет', 'неизвестно'}
                or norm(fields[1]) == norm(alias)):
            continue
        candidates.append((fields[1], alias, part))
    counts = Counter(norm(alias) for _, alias, _ in candidates)
    result = []
    for owner, alias, part in reversed(candidates):
        if not (alias_in(cue, norm(owner)) or alias_in(cue, norm(alias))):
            continue
        witnesses, witness_sources = {}, []
        for record in continuity['knowledge']:
            if record['state'] != 'known':
                continue
            topic = norm(record['topic'])
            name = norm(alias)
            forms = {name}
            if re.fullmatch(r'[а-я]{4,}', name) and name.endswith(('а', 'я')):
                forms.update(name[:-1] + ending for ending in ('ы', 'и'))
            exact = topic.startswith('личность ') and topic.removeprefix('личность ').removeprefix('· ') in forms
            assertion = norm(record['value'])
            if not exact:
                continue
            if assertion != norm(owner) and not (
                exact and counts[norm(alias)] == 1 and assertion in _AFFIRMATIVE
            ):
                continue
            source = parts_by_id.get(record['source']['partId'])
            if source is not None and norm(record['owner']) not in witnesses:
                witnesses[norm(record['owner'])] = record['owner']
                witness_sources.append(dict(_source(source), witness=record['owner']))
        result.append(dict(_source(part), owner=owner, alias=alias,
                           witnesses=list(witnesses.values()), witnessSources=witness_sources))
    return result[:8]


def _history(parts, canonical, terms, slot):
    by_slot = defaultdict(list)
    for part in parts:
        for key, value in part.get('changes', {}).items():
            by_slot[slot(key)].append(dict(key=key, value=value,
                                          partId=part['id'], chapter=part['chapter']))
    result = []
    for key, value, part in canonical:
        rows = by_slot.get(slot(key), [])
        if not rows or rows[-1] != dict(key=key, value=value, partId=part['id'], chapter=part['chapter']):
            continue
        prior, last = [], (norm(key), norm(value))
        for row in reversed(rows[:-1]):
            marker = (norm(row['key']), norm(row['value']))
            if marker == last:
                continue
            last = marker
            prior.append(row)
        if prior:
            hits = _terms(' '.join([key, value, *(r['value'] for r in prior)])) & terms
            result.append((len(hits), dict(key=key, current=rows[-1], previous=prior[:6])))
    result.sort(key=lambda pair: pair[0], reverse=True)
    return [row for _, row in result[:8]]


def _threads(continuity, parts_by_id, terms):
    rows = []
    for entry in continuity['threads']['open']:
        event = entry['opened']
        part = parts_by_id[event['partId']]
        hits = _terms(entry['label'] + ' ' + event['value']) & terms
        rows.append((len(hits), dict(_source(part), title=entry['label'], sourceTitle=part['title'],
                                     text=event['value'], reason='cue_match' if hits else 'active_review')))
    rows.sort(key=lambda pair: pair[0], reverse=True)
    return ([row for score, row in rows if score] or [row for _, row in rows[:2]])[:5]


def _causal_chains(parts, terms):
    if not terms:
        return []
    accepted = {}
    for index, part in enumerate(parts):
        for key, value in part.get('changes', {}).items():
            fields, _ = fact_fields(key)
            if len(fields) != 3 or norm(fields[0]) != 'причина' or not all(fields[1:]):
                continue
            left, right = map(norm, fields[1:])
            if norm(value) in _AFFIRMATIVE:
                if left != right:
                    accepted[left, right] = (index, dict(_source(part), cause=fields[1], effect=fields[2]))
            else:
                # A later accepted replacement that is no longer affirmative invalidates the edge.
                accepted.pop((left, right), None)

    outgoing = defaultdict(list)
    for left, right in accepted:
        outgoing[left].append(right)

    @lru_cache(maxsize=512)
    def reaches(start, target):
        visited, pending = set(), [start]
        while pending:
            node = pending.pop()
            if node == target:
                return True
            if node not in visited:
                visited.add(node)
                pending.extend(outgoing[node])
        return False

    candidates = []
    for (left, right), (index, _) in accepted.items():
        score = len(terms & _terms(left + ' ' + right))
        if score:
            candidates.append((score, index, left, right))
    result, covered = [], set()
    for _, _, left, right in sorted(candidates, reverse=True):
        if (left, right) in covered or reaches(right, left):
            continue
        chain = [(left, right)]
        while len(chain) < 4:
            first, last = chain[0], chain[-1]
            prev = [edge for edge, item in accepted.items() if edge[1] == first[0]
                    and item[0] <= accepted[first][0] and not reaches(*edge[::-1])]
            following = [(last[1], next_node) for next_node in outgoing[last[1]]
                         if accepted[last[1], next_node][0] >= accepted[last][0]
                         and not reaches(next_node, last[1])]
            # Leave ambiguous branches as distinct paths instead of guessing one.
            if len(prev) == 1:
                chain.insert(0, prev[0])
            elif len(following) == 1:
                chain.append(following[0])
            else:
                break
        covered.update(chain)
        steps = [accepted[edge][1] for edge in chain]
        result.append(dict(steps=steps, label=steps[0]['cause'] + ' → ' + steps[-1]['effect']))
        if len(result) == 3:
            break
    return result


def collect(current, cue, slot):
    """Return local-only review blocks; this function never builds cloud context."""
    parts = current['parts']
    parts_by_id = {part['id']: part for part in parts}
    canonical = [(key, row['value'], parts_by_id[row['part_id']])
                 for key, row in current['canon'].items() if row['part_id'] in parts_by_id]
    continuity = book_continuity.inspect(current, slot, prompt='', facts={})
    cue = norm(cue)
    terms = _terms(cue)
    return dict(olderConsequences=_consequences(parts, terms),
                identities=_identity(parts_by_id, canonical, cue, continuity),
                factHistory=_history(parts, canonical, terms, slot),
                storyThreads=_threads(continuity, parts_by_id, terms),
                causalChains=_causal_chains(parts, terms))

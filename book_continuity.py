"""Read-only, as-of continuity views backed exclusively by accepted scene facts."""

import re

from scene_memory import fact_fields, norm


_MAX_SCENES = 100
_MAX_KNOWLEDGE = 36
_MAX_RELATIONS = 36
_MAX_THREADS = 24
_MAX_CHECKS = 12

_THREADS = {
    'начало линии': 'open', 'открытая линия': 'open', 'линия открыта': 'open',
    'конец линии': 'close', 'закрытая линия': 'close', 'линия закрыта': 'close',
    'линию открыли': 'open', 'линию закрыли': 'close', 'зацепка': 'open', 'развязка': 'close',
}
_RELATIONS = {
    'родство': ('kinship', 'family'), 'семья': ('kinship', 'family'),
    'эмоция': ('emotion', 'emotion'), 'чувство': ('emotion', 'emotion'),
    'отношение': ('emotion', 'emotion'), 'боится': ('emotion', 'fear'),
    'не боится': ('emotion', 'fear'), 'доверяет': ('emotion', 'trust'),
    'не доверяет': ('emotion', 'trust'), 'любит': ('emotion', 'love'),
    'не любит': ('emotion', 'love'),
}
_EMOTION_TRACKS = {
    'страх': 'fear', 'боится': 'fear', 'не боится': 'fear', 'перестала бояться': 'fear',
    'перестал бояться': 'fear', 'доверие': 'trust', 'доверяет': 'trust', 'не доверяет': 'trust',
    'любовь': 'love', 'любит': 'love', 'не любит': 'love',
}
_TIMELINE_UNCLEAR = re.compile(
    r'\b(?:фл[эе]ш[ -]?б[эе]к\w*|воспоминани\w*|в прошлом|раньше|когда[- ]то|'
    r'много лет назад|до того как|альтернатив\w+|во сне|если бы|представь|что если|'
    r'а если|в детстве|в юности|прошлой главе)\b', re.I)
_OPEN_WORDS = {'открыта', 'открыто', 'открыть', 'начата', 'open'}
_CLOSE_WORDS = {'закрыта', 'закрыто', 'закрыть', 'завершена', 'resolved', 'closed'}
_FALSE = {'нет', 'ложь', 'false', 'неверно'}
_TRUE = {'да', 'истина', 'true', 'верно'}


def _id(part):
    return {'partId': part['id'], 'chapter': part['chapter'], 'title': part['title']}


def _source(part, key):
    return {
        'partId': part['id'], 'chapter': part['chapter'], 'label': key,
        'sourceType': 'accepted_fact',
    }


def _typed(key):
    pieces, kind = fact_fields(key)
    return pieces, kind, norm(pieces[0])


def thread_event(key, value):
    pieces, _, marker = _typed(key)
    if len(pieces) != 2 or not pieces[1]:
        return None
    status = _THREADS.get(marker)
    if not status and marker in ('линия', 'сюжетная линия'):
        token = norm(value)
        status = 'open' if token in _OPEN_WORDS else 'close' if token in _CLOSE_WORDS else None
    if not status or norm(value) in _FALSE:
        return None
    return status, pieces[1]


def _relation(key, value):
    pieces, _, marker = _typed(key)
    if marker not in _RELATIONS or len(pieces) != 3 or not all(pieces[1:]):
        return None
    kind, track = _RELATIONS[marker]
    phrase = norm(value)
    if track == 'emotion':
        # A new sentiment isn't evidence a different earlier sentiment ended.
        track = _EMOTION_TRACKS.get(phrase, 'sentiment:' + phrase)
    label = value
    if marker not in ('родство', 'семья', 'эмоция', 'чувство', 'отношение'):
        label = pieces[0] if phrase in _TRUE else f'{pieces[0]}: {value}'
    left, right = pieces[1:]
    return (kind, track, norm(left), norm(right)), dict(
        kind=kind, label=label, key=key, value=value,
        **{'from':left, 'to':right},
    )


def _prompt_asserts(prompt, owner, topic):
    if not prompt or '?' in prompt or '«' in prompt or '»' in prompt or '"' in prompt:
        return False
    # Deliberately only whole, explicit clauses; no guesses from dialogue, verbs of
    # discovery, pronominal references, questions, or qualifiers.
    asserted = re.compile(
        re.escape(norm(owner)) + r' знает(?:\s*,\s*что\s+|\s*:\s*|\s+)' +
        re.escape(norm(topic)), re.IGNORECASE,
    )
    return any(asserted.fullmatch(norm(clause)) for clause in re.split(r'[.!?\n;]+', prompt))


def inspect(current, slot, before=None, after=False, prompt=None, facts=None, *, timeline_fixed=False):
    """Review the chosen book's accepted insertion order, not a fictional calendar.

    Without a selected scene the snapshot is immediately before the next scene,
    using all accepted parts. Before/after a selection controls which facts count.
    Drafts are read solely for preflight suggestions and cannot change the snapshot.
    """
    parts = current['parts']
    if (before is not None and type(before) is not int) or type(after) is not bool:
        raise ValueError('Укажите принятую часть и сторону просмотра.')
    if after and before is None:
        raise ValueError('Для просмотра после сцены укажите принятую часть.')
    boundary = next((i for i, part in enumerate(parts) if part['id'] == before), None)
    if before is not None and boundary is None:
        raise ValueError('Принятая часть не найдена в этом романе.')
    target = _id(parts[boundary]) if boundary is not None else None
    included = parts if boundary is None else parts[:boundary + int(after)]
    knowledge, objects, relations, open_threads, closed_threads = {}, {}, {}, {}, []
    for part in included:
        for key, value in part.get('changes', {}).items():
            pieces, kind, _ = _typed(key)
            source = _source(part, key)
            if kind in ('known', 'unknown') and len(pieces) >= 3 and all(pieces[1:]):
                code = slot(key)
                knowledge.pop(code, None)
                knowledge[code] = dict(owner=pieces[1], topic=' · '.join(pieces[2:]),
                                       state=kind, key=key, value=value, source=source)
            if kind in ('location', 'object') and len(pieces) >= 2 and all(pieces[1:]):
                objects[slot(key)] = dict(key=key, value=value, source=source)
            relation = _relation(key, value)
            if relation:
                track, row = relation
                relations.setdefault(track, []).append(dict(row, source=source))
            plot = thread_event(key, value)
            if plot:
                action, label = plot
                thread = norm(label)
                event = dict(source, value=value)
                if action == 'open':
                    open_threads.setdefault(thread, dict(label=label, opened=event, closed=None))
                elif thread in open_threads:
                    closed_threads.append(dict(open_threads.pop(thread), closed=event))

    versions = []
    part_order = {part['id']: index for index, part in enumerate(included)}
    for rows in relations.values():
        versions.extend(dict(row, current=i == len(rows) - 1) for i, row in enumerate(rows))
    versions.sort(key=lambda row: -part_order[row['source']['partId']])
    checks = []
    draft = current.get('draft') or {}
    proposed = draft.get('facts', {}) if facts is None else facts
    cue = draft.get('prompt', '') if prompt is None else prompt
    timeline_unclear=not timeline_fixed and bool(_TIMELINE_UNCLEAR.search(cue))
    if not timeline_unclear:
        for key, value in proposed.items():
            pieces, kind, _ = _typed(key)
            old = (knowledge.get(slot(key)) if kind in ('known', 'unknown') and all(pieces[1:])
                   else objects.get(slot(key)) if kind in ('location', 'object') else None)
            if old is None:
                continue
            if kind in ('known', 'unknown'):
                if old['state'] == kind and old['value'] == value:
                    continue
                message = 'Проверь, когда герой узнал или перестал знать это. В сцене мог быть переход.'
                kind = 'knowledge'
            elif norm(old['value']) != norm(value):
                message = ('Проверь, объяснено ли перемещение.' if kind == 'location'
                           else 'Проверь, объяснено ли изменение состояния или положения предмета.')
            else:
                continue
            checks.append(dict(kind=kind, key=key, message=message, sourceType='draft_fact',
                               before={k: old[k] for k in ('key', 'value', 'source')},
                               after=dict(key=key, value=value)))

        checked_slots = {slot(row['key']) for row in checks}
        for code, old in reversed(knowledge.items()):
            # If the draft explicitly transitions to known, it already has a check;
            # never create duplicates from its instruction text.
            if code in checked_slots or old['state'] != 'unknown':
                continue
            if _prompt_asserts(cue, old['owner'], old['topic']):
                checks.append(dict(kind='knowledge', key=old['key'], sourceType='draft_prompt',
                                   message='В задании герой уже знает это. Проверь, показано ли, откуда он узнал.',
                                   before={k: old[k] for k in ('key', 'value', 'source')},
                                   after=dict(key='Знает · '+old['owner']+' · '+old['topic'], value=cue.strip())))

    available = parts[-_MAX_SCENES:]
    if target and parts[boundary] not in available:
        available = [parts[boundary], *available[1:]]
    return dict(
        scope='next' if boundary is None else 'after' if after else 'before',
        target=target, scenes=[_id(part) for part in available],
        knowledge=list(reversed(knowledge.values()))[:_MAX_KNOWLEDGE],
        relations=versions[:_MAX_RELATIONS],
        threads=dict(open=list(reversed(open_threads.values()))[:_MAX_THREADS],
                     closed=list(reversed(closed_threads))[:_MAX_THREADS]),
        checks=checks[:_MAX_CHECKS],checkStatus='skipped_timeline' if timeline_unclear else 'checked',
        truncated=(len(parts) > _MAX_SCENES or len(knowledge) > _MAX_KNOWLEDGE
                   or len(versions) > _MAX_RELATIONS or len(open_threads) > _MAX_THREADS
                   or len(closed_threads) > _MAX_THREADS or len(checks) > _MAX_CHECKS),
    )

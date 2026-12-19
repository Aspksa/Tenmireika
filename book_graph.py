"""Read-only, bounded graph and canon timeline of one saved novel."""

import re
from collections import Counter

import scene_memory


_KIND = {
    'родство': 'kinship', 'семья': 'kinship',
    'эмоция': 'emotion', 'чувство': 'emotion', 'отношение': 'emotion',
    'боится': 'emotion', 'доверяет': 'emotion', 'любит': 'emotion',
    'знает': 'known', 'не знает': 'unknown',
    'причина': 'consequence', 'последствие': 'consequence',
}
_FALSE = {'нет', 'ложь', 'false', 'неверно', 'отмена'}
_HYPOTHESES_CAP = 6
_ENTITY_LIMIT = 90


def _short(value, max_length=180):
    value = value.strip()
    return value if len(value) <= max_length else value[:max_length - 1].rstrip() + '…'


def _slot(key):
    pieces, kind = scene_memory.fact_fields(key)
    if kind in ('known', 'unknown') and len(pieces) >= 3:
        return 'знание · ' + ' · '.join(scene_memory.norm(p) for p in pieces[1:])
    return scene_memory.norm(key)


def _node(label, kind):
    return {'id': kind + ':' + scene_memory.norm(label), 'label': label, 'kind': kind}


def _edge(left, right, kind, label, part, quote, source, confirmed):
    return {
        'from': left['id'], 'to': right['id'], 'fromLabel': left['label'], 'toLabel': right['label'],
        'kind': kind, 'label': label, 'partId': part.get('id'), 'chapter': part.get('chapter'),
        'quote': _short(quote, 360), 'sourceType': source, 'confirmed': confirmed,
    }


def _fact_edge(key, value, part, draft=False):
    pieces, _ = scene_memory.fact_fields(key)
    marker = scene_memory.norm(pieces[0])
    kind = _KIND.get(marker)
    if not kind or len(pieces) < 3 or not all(pieces[1:]) or scene_memory.norm(value) in _FALSE:
        return None
    left, right = pieces[1], ' · '.join(pieces[2:])
    if max(len(left), len(right)) > _ENTITY_LIMIT or scene_memory.norm(left) == scene_memory.norm(right):
        return None
    if kind == 'consequence':
        pair = (_node(left, 'event'), _node(right, 'event'))
    else:
        pair = (_node(left, 'character'), _node(right, 'topic' if kind in ('known', 'unknown') else 'character'))
    label = ('знает' if kind == 'known' else 'не знает' if kind == 'unknown'
             else marker if marker in ('боится', 'доверяет', 'любит')
             else _short(value, 80) or marker)
    return (*pair, _edge(*pair, kind, label, part, f'{key}: {value}',
                         'draft_fact' if draft else 'fact', not draft))


def _queen_edges(text, draft):
    """Recognize only explicit role pairs, never assign these roles to names."""
    if not text:
        return []
    found = []
    ordinary = re.compile(r'\bкоролева[-‑–— ]мать\b', re.I)
    daughter = re.compile(r'\b(?:е[её]\s+дочь|доч(?:ь|ка)\s+е[её]|нынешняя\s+королева)\b', re.I)
    fear = re.compile(r'\b(?:дочь|дочка|нынешняя\s+королева)\s+(?:даже\s+)?(?:'
                      r'е[её]\s+боится|боится\s+(?:матери|е[её]))\b', re.I)
    mother_ref = ordinary.search(text)
    daughter_ref = daughter.search(text, mother_ref.end() if mother_ref else 0)
    if not mother_ref or not daughter_ref or daughter_ref.start() - mother_ref.end() > 900:
        return []
    last = _node('Королева-мать', 'character')
    # Avoid assuming a generic mention of the ruler means the daughter.
    kinship_marker = re.compile(r'\b(?:е[её]\s+доч(?:ь|ка)|доч(?:ь|ка)\s+е[её])\b', re.I)
    window = text[mother_ref.start():min(len(text), daughter_ref.end() + 140)]
    next_queen = _node('Нынешняя королева' if re.search(r'нынешняя\s+королева', window, re.I)
                      else 'Дочь королевы-матери', 'character')
    kinship_ref = kinship_marker.search(window)
    if kinship_ref:
        quote = (window[:max(kinship_ref.end(), daughter_ref.end() - mother_ref.start())]
                 if kinship_ref.end() <= 300 else window[kinship_ref.start():kinship_ref.end()])
        found.append((last, next_queen, _edge(last, next_queen, 'kinship', 'мать', draft, quote,
                                                'draft_text', False)))
    fear_ref = fear.search(window)
    if fear_ref and (kinship_ref or re.search(r'боится\s+матери\b', window[fear_ref.start():], re.I)):
        quote = window[max(0, fear_ref.start() - 8):fear_ref.end() + 85]
        found.append((next_queen, last, _edge(next_queen, last, 'emotion', 'боится', draft, quote,
                                               'draft_text', False)))
    return found


def inspect(current, prompt='', pov='', text='', full=False):
    """Return bounded graph, canon versions and provisional draft links.

    No draft facts become graph edges until they enter canon. An aftermath edge
    gives the stated result of a scene, not an inferred link to another scene.
    """
    parts, canon = current['parts'], current['canon']
    draft = current.get('draft') or {}
    prompt, pov, text = (prompt or draft.get('prompt', ''), pov or draft.get('pov', ''),
                         text or draft.get('text', ''))
    last = parts[-1] if parts else {}
    parts_by_id = {p['id']: p for p in parts}
    current_versions = {}
    for key, row in sorted(canon.items(), key=lambda item: item[1]['part_id']):
        current_versions[_slot(key)] = (key, row)

    candidates = []
    for key, row in current_versions.values():
        part = parts_by_id.get(row['part_id'])
        if part is not None:
            relation = _fact_edge(key, row['value'], part)
            if relation:
                candidates.append(relation)
    for part in parts[-120:]:
        consequence = part.get('aftermath')
        if consequence:
            left = dict(id='event:part:' + str(part['id']),
                        label=part['title'] or f'Глава {part["chapter"]}', kind='event')
            right = dict(id='event:aftermath:' + str(part['id']),
                         label=_short(consequence, 110), kind='event')
            candidates.append((left, right, _edge(left, right, 'consequence', 'последствие', part,
                                                       consequence, 'aftermath', True)))

    cue = scene_memory.words((prompt[:4000] + '\n' + pov[:100] + '\n' + text[:6000]).strip())
    def relevance(value):
        return len(cue.keys() & scene_memory.words(value).keys())
    relevant = []
    for left, right, edge in candidates:
        score = 2 * relevance(left['label'] + ' ' + right['label']) + relevance(edge['quote'])
        is_latest = edge['partId'] == last.get('id')
        if full or score or is_latest:
            relevant.append((score, edge['partId'], left, right, edge))
    relevant.sort(key=lambda row: (-row[0], -row[1], row[-1]['kind'], row[-1]['from'], row[-1]['to']))
    graph_cap, history_cap = (60, 100) if full else (12, 24)
    nodes, edges = {}, []
    for _, _, left, right, edge in relevant[:graph_cap]:
        for node in (left, right):
            nodes.setdefault(node['id'], node)
        edges.append(edge)

    version_candidates = {}
    active_keys = set()
    for part in parts:
        for key, value in part.get('changes', {}).items():
            slot = _slot(key)
            latest_key, latest_row = current_versions.get(slot, (None, {}))
            is_current = (latest_row.get('part_id') == part['id'] and latest_key == key
                          and latest_row.get('value') == value)
            score = relevance(key + ' ' + value)
            if score or part['id'] == last.get('id'):
                active_keys.add(slot)
            version_candidates[(slot, part['id'])] = (score, {
                'key': key, 'value': _short(value, 600), 'partId': part['id'],
                'chapter': part['chapter'], 'current': is_current, 'kind': _KIND.get(scene_memory.norm(
                    scene_memory.fact_fields(key)[0][0]), 'fact'),
            })
    # Rank entire histories together: a query hitting one version must still show its other versions.
    scores = Counter()
    for (slot, _), (score, _) in version_candidates.items():
        scores[slot] = max(score, scores[slot])
    history = [(scores[slot], slot, row) for (slot, _), (_, row) in version_candidates.items()
               if full or slot in active_keys]
    history.sort(key=lambda item: (-item[0], item[1], -item[2]['partId']))

    draft_part = {'chapter': draft.get('chapter', last.get('chapter'))}
    clues = []
    for key, value in draft.get('facts', {}).items():
        relation = _fact_edge(key, value, draft_part, draft=True)
        if relation:
            clues.append(relation)
    clues.extend(_queen_edges(prompt[:4000], draft_part))
    clues.extend(_queen_edges(text[:6000], draft_part))
    hypotheses = {}
    for _, _, clue in clues:
        key = (clue['from'], clue['to'], clue['kind'])
        hypotheses.setdefault(key, clue)

    return dict(scope='full' if full else 'scene', nodes=list(nodes.values()), edges=edges,
                hypotheses=list(hypotheses.values())[:_HYPOTHESES_CAP],
                history=[entry for _, _, entry in history[:history_cap]],
                truncated=(len(relevant) > graph_cap or len(history) > history_cap
                           or len(hypotheses) > _HYPOTHESES_CAP
                           or (full and len(parts) > 120 and any(p.get('aftermath') for p in parts[:-120]))))

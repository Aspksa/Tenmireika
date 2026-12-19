"""Local, deliberately conservative scene checks. No prose or model output becomes canon."""
import re

from scene_memory import alias_in, norm, words

_PROPOSAL = re.compile(r'^\s*(?:(?:а|ну)\s+)?(?:что\s+если|если\s+бы|если\s+|как\s+насчёт|как\s+насчет)|^\s*а\s+если\b', re.I)
_PATTERNS = (
    ('ending', r'(?:оставь|оставить|сохрани|сохранить)\s+(?:(?:прежний|тот же)\s+)?(?:финал|концовку|последний абзац)\b|не\s+(?:меняй|менять|трогай|трогать)\s+(?:финал|концовку|последний абзац)\b|(?:финал|концовку|последний абзац)\s+(?:без\s+изменений|не\s+(?:меняй|менять|трогай|трогать))\b'),
    ('viewpoint', r'(?:от\s+лица|глазами|точка\s+зрения\s*[:—]?)\s+[^,;.!?\n]{1,90}'),
    ('withhold', r'не\s+(?:раскрывай|раскрывать|выдавай|выдавать|рассказывай|рассказывать|упоминай|упоминать|говорит|говорить|сообщает|сообщать|рассказывает|скажет)(?:\s*[,—:]\s*(?=что\b|как\b|кто\b)|\s+)[^,;.!?\n]{1,120}'),
    ('knowledge', r'\b[^,;.!?\n]{1,45}?\s+(?:(?:не\s+)?знает|узнаёт|узнает|должен\s+узнать|должна\s+узнать)\s*[^,;.!?\n]{0,90}'),
    ('open_turn', r'(?:открой|начни|начать)\s+(?:сцену\s+)?(?:с|со)\s+(?:[«"][^»"\n]{1,100}[»"]|[^,;.!?\n]{1,100})|оставь\s+(?:вопрос|конфликт|развязку)\s+открыт\w*'),
    ('characters', r'(?:в\s+сцене\s*[:—]|(?:добавь|оставь)\s+в\s+сцене)\s*[^;.!?\n]{1,110}'),
)
_CONJUNCTION = re.compile(r'\s+(?:и|но|а)\s+(?=(?:не\s+(?:меняй|раскрывай|рассказывай|выдавай|трогай|упоминай|говорит|сообщает|рассказывает|скажет)|оставь|сохрани|начни|открой|добавь|от\s+лица|глазами)\b)', re.I)
_PERCEPTIONS = {'видел':'seen', 'видит':'seen', 'видела':'seen', 'слышал':'heard',
                'слышит':'heard', 'слышала':'heard', 'подозревает':'suspects',
                'догадывается':'suspects'}
_PHYSICAL = {'место', 'местонахождение', 'предмет', 'владелец', 'держатель', 'у кого'}
_TRANSFER = re.compile(r'\b(?:передал(?:а|и)?|передано|отда[л](?:а|и)?|вручи[л](?:а|и)?|'
                       r'отправи(?:лся|лась|лись)|переш[её]л|перешла|перемести[л](?:ся|ась|ись)|'
                       r'прибыл(?:а|и)?|приш[её]л|пришла|дош[её]л|дошла|перен[её]с(?:ла|ли)?|'
                       r'ун[её]с(?:ла|ли)?|прин[её]с(?:ла|ли)?)\b', re.I)
_SPECULATIVE = re.compile(r'\b(?:если|может|возможно|наверное|якобы|словно|будто|не|казалось|'
                          r'слышал[аи]?|слышит|подозревает|догадывается)\b|^\s*[—«]', re.I)


def _ending(text):
    blocks = [p.strip() for p in re.split(r'\n[ \t]*\n', text) if p.strip()]
    return blocks[-1] if blocks else ''


def ending_matches(text, protected):
    return _ending(text)==protected


def analyze(prompt, draft_text, pov=''):
    cue = prompt[:8000]
    conditional_command = (re.match(r'^\s*если\s+',cue,re.I) and not cue.rstrip().endswith('?') and
                           re.search(r'[,;]\s*(?:покажи|напиши|добавь|опиши|продолжи)\b',cue,re.I))
    mode = 'proposal' if _PROPOSAL.search(cue) and not conditional_command else 'instruction'
    constraints = []
    pos = 0
    for clause in _CONJUNCTION.split(cue):
        for kind, pattern in _PATTERNS:
            for match in re.finditer(pattern, clause, re.I):
                quote = match[0].strip()
                if quote:
                    constraints.append((pos + match.start(), dict(label=quote, kind=kind, evidence=quote)))
        pos += len(clause) + 1
    rows = [r for _,r in sorted(constraints, key=lambda x:x[0])][:12]
    if pov.strip():
        rows.insert(0, dict(label='Точка зрения: ' + pov.strip()[:120], kind='viewpoint', evidence=pov.strip()[:120]))
    # Keep protected prose separate from the prompt evidence; downstream review can use
    # either this snapshot or the caller's prior draft, never a model's claimed ending.
    plan = dict(mode=mode, requirements=rows[:12])
    if mode == 'instruction' and any(r['kind']=='ending' for r in rows):
        ending = _ending(draft_text)
        if ending:
            plan['protectedEnding'] = ending
    return plan


def _fields(key):
    return [p.strip() for p in re.split(r'\s*[·|]\s*', key)]


def observations(current, cue):
    """Retrieve typed perceptions only from accepted parts in caller's same-book snapshot."""
    query = set(words(cue[:8000]))
    if not query:
        return []
    parts = {p['id']:p for p in current.get('parts', []) if 'id' in p}
    ranked = []
    for key, row in current.get('canon', {}).items():
        fields = _fields(key)
        kind = _PERCEPTIONS.get(norm(fields[0]))
        if not kind or len(fields)!=3 or not all(fields):
            continue
        part = parts.get(row.get('part_id'))
        if not part or part.get('changes', {}).get(key) != row.get('value'):
            continue
        owner,topic = fields[1:]
        value = row['value']
        topical = query & set(words(topic))
        owner_match = alias_in(norm(cue), norm(owner))
        if not topical and not owner_match:
            continue
        score = 2*len(topical) + int(owner_match)
        ranked.append((score, part['id'], key, dict(kind=kind, owner=owner, topic=topic,
            value=value, partId=part['id'], chapter=part['chapter'], key=key)))
    return [row for _,_,_,row in sorted(ranked, key=lambda x:x[:3], reverse=True)[:8]]


def _sentences(text):
    return [s.strip() for s in re.split(r'(?<=[.!?…])\s+|\n+', text[:40000]) if s.strip()]


def _literal_match(sentences, expression):
    for sentence in sentences:
        if _SPECULATIVE.search(sentence) or '?' in sentence or '«' in sentence or '»' in sentence:
            continue
        if re.fullmatch(expression, norm(sentence).rstrip('.!…')):
            return sentence[:320]
    return ''


def _check_requirements(plan, sentences, generated_text):
    for row in plan.get('requirements',[])[:12]:
        kind = row.get('kind')
        cue = row.get('evidence','').strip()
        if kind == 'viewpoint':
            yield dict(status='uncertain', message=f'Проверь точку зрения («{cue}»): совпадение имён в тексте не показывает, чьими глазами рассказана сцена.')
        elif kind == 'withhold':
            literal = re.fullmatch(r'не\s+(?:раскрывай|раскрывать|выдавай|выдавать|рассказывай|рассказывать|упоминай|упоминать)[, :—]+что\s+(.+)', cue, re.I)
            evidence = _literal_match(sentences, re.escape(norm(literal[1]).rstrip('.!…'))) if literal else ''
            if evidence:
                yield dict(status='attention', message='В тексте дословно сформулировано то, что задание просит не раскрывать. Проверь, допустимо ли это в данном месте.', quote=evidence)
            else:
                yield dict(status='uncertain', message=f'Проверь, не раскрыта ли информация из условия «{cue}» другими словами или через намёк.')
        elif kind == 'open_turn':
            literal = re.fullmatch(r'(?:начни|начать|открой)\s+(?:сцену\s+)?(?:с|со)\s+[«"](.+)[»"]',cue,re.I)
            if literal and generated_text.lstrip().startswith(literal[1]):
                yield dict(status='supported', message='Сцена начинается с указанной реплики или фразы.', quote=literal[1][:320])
            else:
                yield dict(status='uncertain', message=f'Проверь выполнение условия «{cue}»: одного упоминания недостаточно.')
        elif kind == 'characters':
            yield dict(status='uncertain', message=f'Проверь состав сцены по условию «{cue}»: упоминание не означает присутствие.')
        elif kind == 'knowledge':
            literal = re.fullmatch(r'([а-яёa-z-]+(?: [а-яёa-z-]+){0,2}?)\s+(не\s+)?знает\s+(.+)', norm(cue))
            if literal:
                target = re.escape(literal[1]) + r'\s+'
                topic = re.escape(literal[3].rstrip('.!…'))
                # Compare the same named subject and exact topic, at sentence boundaries.
                opposite = target + ('знает' if literal[2] else r'не\s+знает') + r'\s+' + topic
                for sentence in sentences:
                    clean = norm(sentence).rstrip('.!…')
                    if (not re.match(r'^\s*[—«"]',sentence) and not re.search(r'[?«»"]',sentence)
                            and re.fullmatch(opposite, clean)):
                        yield dict(status='attention', message=f'Прямое утверждение в тексте расходится с условием «{cue}».', quote=sentence[:320])
                        break
                else:
                    yield dict(status='uncertain', message=f'Проверь, что персонаж знает к этому моменту («{cue}»).')
            else:
                yield dict(status='uncertain', message=f'Проверь, в какой момент персонаж получает сведения («{cue}»).')


def review(plan, generated_text, previous_text='', facts=None, canon=None, observations=None):
    if plan.get('mode') == 'proposal':
        return []
    results = []
    protected = plan.get('protectedEnding') or (_ending(previous_text) if any(
        r.get('kind')=='ending' for r in plan.get('requirements',[])) else '')
    if protected:
        if ending_matches(generated_text,protected):
            results.append(dict(status='supported', message='Прежний финал сохранён дословно.'))
        else:
            results.append(dict(status='attention', message='Финал не совпадает с защищённым финалом черновика.', quote=_ending(generated_text)[:240], priorQuote=protected[:240]))
    elif any(r.get('kind')=='ending' for r in plan.get('requirements',[])):
        results.append(dict(status='uncertain', message='Нет прежнего текста, чтобы сравнить финал.'))
    sentences = _sentences(generated_text)
    results.extend(_check_requirements(plan, sentences, generated_text))
    source = {norm(k):v for k,v in (canon or {}).items()}
    for key,value in list((facts or {}).items())[:48]:
        fields = _fields(key)
        if len(fields)!=2 or not fields[1] or norm(fields[0]) not in _PHYSICAL or not value:
            continue
        prior = source.get(norm(key))
        old = prior.get('value') if isinstance(prior,dict) else prior
        if not old or norm(old)==norm(value):
            continue
        def entity_match(sentence, raw):
            term=re.sub(r'^(?:у|в|во|на|при|из)\s+', '', norm(raw))
            precise=set(words(term))
            return bool(term and (alias_in(norm(sentence),term) or
                        (precise and precise <= set(words(sentence)))))
        evidence = next((s for s in sentences if _TRANSFER.search(s) and not _SPECULATIVE.search(s)
            and all(entity_match(s,term) for term in (fields[1],old,value))), '')
        if evidence:
            results.append(dict(status='supported', message=f'Есть фраза о переходе «{fields[1]}»: {old} → {value}. Проверь смысл в контексте.', quote=evidence[:320]))
        else:
            results.append(dict(status='uncertain', message=f'Предложено изменить «{key}»: {old} → {value}. Не удалось надёжно связать переход с конкретной фразой. Проверь вручную.'))
    for row in (observations or [])[:8]:
        owner, topic = row.get('owner',''), row.get('topic','')
        if not owner or not topic:
            continue
        topic_words = set(words(topic))
        if not topic_words:
            continue
        evidence = next((s for s in sentences if not _SPECULATIVE.search(s) and alias_in(norm(s),norm(owner))
            and topic_words <= set(words(s)) and re.search(r'\b(?:знает|знал[аи]?|узна[л](?:а|и)?|поня[л](?:а|и)?)\b',s,re.I)), '')
        if evidence:
            results.append(dict(status='uncertain', message=f'Проверь, откуда «{owner}» знает о «{topic}»: восприятие или догадка сами по себе не подтверждают знание.', quote=evidence[:320]))
    return results[:12]

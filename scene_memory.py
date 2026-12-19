"""Bounded local retrieval and scene continuity, scoped to one saved novel."""
import re
from collections import Counter, defaultdict

LABELS = {
    'continue':'Продолжение', 'rewrite':'Переписать текущий черновик',
    'insert':'Добавить эпизод', 'write':'Написать новую сцену', 'impact':'Проверить правку принятой части',
}
STOP = set(('когда что почему потом после перед время того себя была были был будет это голос '
            'дальше сцена роман глава часть написал сделай напиши мой наш твой добавь перепиши '
            'много очень стало сказал сказала который только теперь когда продолжи новая '
            'этого не нужно другой делать хорошая дальше вчера сегодня завтра дальше').split())
ENDINGS = ('иями','ями','ами','ого','ему','ому','ыми','ими','ает','овать','ение','ания','ению',
           'ому','ая','яя','ой','ий','ом','ем','ов','ев','ам','ям','ах','ях','ою','ую',
           'ю','е','а','ы','и','у','я','о')
FIELD = {
    'знает':'known','не знает':'unknown',
    'место':'location','предмет':'object','время':'time','маскировка':'appearance','состояние':'condition',
    'псевдоним':'alias','имя':'alias','последствие':'aftermath',
}


def norm(value):
    return ' '.join(value.lower().replace('ё','е').split())


def words(text):
    useful = {}
    for word in re.findall(r'[а-яa-z0-9-]+',norm(text)):
        if len(word)<3 or word in STOP:
            continue
        key = word
        if re.fullmatch(r'[а-я]+',word):
            for end in ENDINGS:
                if word.endswith(end) and len(word)-len(end)>=3:
                    key = word[:-len(end)]
                    break
        useful.setdefault(key,word)
    return useful


def intent(prompt, current):
    cue = norm(prompt)
    target = re.search(r'\bглав(?:а|у|е|ы)\s*№?\s*(\d{1,4})\b',cue)
    chapter = int(target[1]) if target else None
    part = re.search(r'\bчаст(?:ь|и)\s*№?\s*(\d{1,4})\b',cue)
    part_number = int(part[1]) if part else None
    if (chapter is not None and current['parts'] and chapter<current['parts'][-1]['chapter']
            and re.match(r'^(?:продолжи|продолжай|добавь|вставь|добавить|вставить)\b',cue)):
        return 'impact',chapter,part_number
    if re.match(r'^(?:перепиши|переписать|переделай|исправь)\b',cue):
        # A numbered accepted part must never become the target of an automatic write.
        if current['parts'] and (chapter is not None or part_number is not None or
                re.search(r'\b(?:принятую|прошлую|старую|предыдущую)\b',cue)):
            last = current['parts'][-1]
            return 'impact', chapter or last['chapter'],part_number
        return 'rewrite',None,None
    if re.match(r'^(?:добавь|вставь|добавить|вставить)\b',cue):
        return 'insert',None,None
    if not cue or re.match(r'^(?:дальше|продолжи|продолжай|следующая сцена|следующая часть)\b',cue):
        return ('continue' if cue or current['parts'] else 'write'),None,None
    return 'write',None,None


def fact_fields(label):
    pieces = [x.strip() for x in re.split(r'\s*[·|]\s*',label)]
    return pieces, FIELD.get(norm(pieces[0]))


def alias_in(text, alias):
    forms = [alias]
    if re.fullmatch('[а-я]{4,}',alias) and alias.endswith(('а','я')):
        forms += [alias[:-1]+end for end in ('у','ю','е','ы','и','ой','ей')]
    return any(re.search(r'(?<!\w)'+re.escape(form)+r'(?!\w)',text) for form in forms)


def ambiguity(canon, prompt, pov):
    aliases = defaultdict(list)
    for label,row in canon.items():
        fields,found = fact_fields(label)
        value = row.get('value','')
        if found=='alias' and len(fields)==2 and len(value)<=65 and value.strip():
            owner = fields[1]
            if owner not in aliases[(norm(value),value)]:
                aliases[(norm(value),value)].append(owner)
    groups = defaultdict(list)
    for (key,_),owners in aliases.items():
        groups[key].extend(owner for owner in owners if owner not in groups[key])
    cue = norm(prompt+' '+pov)
    for name,owners in groups.items():
        if len(owners)<2 or not alias_in(cue,name):
            continue
        explicit = [owner for owner in owners if alias_in(cue,norm(owner))]
        if len(explicit)==1:
            continue
        return 'Кого ты имеешь в виду под «'+name.capitalize()+'»: '+ ' или '.join(owners[:4])+'? Укажи роль в задании к сцене.'
    return ''


def snippets(parts, query):
    if not query:
        return []
    anchor_sets = []
    for part in parts:
        # Match against accepted facts and the full part. A rare old match beats a generic recent one.
        haystack = part['title']+' '+part['text']+' '+str(part.get('changes',{}))
        anchor_sets.append(set(words(haystack)) & query.keys())
    freq = Counter(w for keys in anchor_sets for w in keys)
    ranked = []
    for i,keys in enumerate(anchor_sets):
        if not keys:
            continue
        score = sum(1/(1+freq[k]) for k in keys)
        ranked.append((score,i,keys))
    result = []
    for _,i,keys in sorted(ranked,reverse=True)[:4]:
        p = parts[i]
        paras = [b.strip() for b in re.split(r'\n\s*\n|(?<=[.!?…])\s+(?=[А-ЯЁA-Z—])',p['text']) if b.strip()]
        excerpt = max(paras,key=lambda paragraph:sum(1/(1+freq[k])
            for k in set(words(paragraph)) & keys),default='')
        matches = [m for m in re.finditer(r'[а-яёa-z0-9-]+',excerpt,re.I)
                   if set(words(m[0])) & keys]
        kind = 'memory'
        if matches:
            start = max(0,matches[0].start()-150)
            quote = excerpt[start:start+560].strip()
        else:
            matched_fact = next(((k,v) for k,v in p.get('changes',{}).items()
                                 if set(words(k+' '+v)) & keys),None)
            if matched_fact:
                kind = 'fact'
                quote = (matched_fact[0]+': '+matched_fact[1])[:560]
            else:
                quote = p['title'][:140]
        terms = ', '.join(query[k] for k in query if k in keys)
        result.append(dict(partId=p['id'],chapter=p['chapter'],title=p['title'],
                           quote=quote,reason='Совпало по заданию: '+terms[:160],kind=kind))
    return result


def scene_characters(canon, prompt, pov, text=''):
    """Only show confirmed names with a mention, never infer who was in a scene."""
    cue = norm((prompt+' '+pov+' '+text[:6000])[:10200])
    found = {}
    for label,row in canon.items():
        pieces,kind = fact_fields(label)
        value = row['value']
        aliases = []
        if norm(pieces[0]) in ('герой','героиня','персонаж') and len(pieces)>1:
            owner = pieces[1]
        elif kind in ('alias','known','unknown','location','appearance','condition') and len(pieces)>1:
            owner = pieces[1]
            if kind=='alias' and len(value)<=65:
                aliases.append(value)
        elif ' — ' in label:
            owner = label.split(' — ',1)[0].strip()
        else:
            continue
        if not owner or len(owner)>100 or not any(alias_in(cue,norm(n)) for n in [owner,*aliases]):
            continue
        found.setdefault(norm(owner),dict(owner=owner,text=(label+': '+value)[:440],partId=row['part_id']))
    return list(found.values())[:12]


def gather(current, prompt, pov='', text=''):
    kind,chapter,part_number = intent(prompt,current)
    if not prompt.strip() and text.strip():
        kind = 'rewrite'
    parts,canon = current['parts'],current['canon']
    query = words(prompt+' '+pov)
    known = []
    world = []
    plain = []
    candidates = []
    current_knowledge = {}
    for label,row in sorted(canon.items(),key=lambda pair:pair[1]['part_id']):
        pieces,field = fact_fields(label)
        value = row['value']
        source = row['part_id']
        relevance = len(query.keys() & words(label+' '+value).keys())
        item = (relevance,source,label,value,pieces,field)
        if field in ('known','unknown') and len(pieces)>=3:
            current_knowledge[tuple(norm(p) for p in pieces[1:])] = item
        else:
            candidates.append(item)
    candidates.extend(current_knowledge.values())
    for _,source,label,value,pieces,field in sorted(candidates,reverse=True):
        if field in ('known','unknown') and len(pieces)>=3 and len(known)<12:
            known.append(dict(owner=pieces[1],topic=' · '.join(pieces[2:]),value=value[:600],state=field,partId=source))
        elif field in ('location','object','time','appearance','condition') and len(world)<12:
            world.append(dict(key=label,value=value[:400],partId=source,kind=field))
        elif field not in ('known','unknown','location','object','time','appearance','condition','aftermath') and len(plain)<16:
            plain.append(dict(key=label,value=value[:400],partId=source))
    references = snippets(parts,query)
    aftermath = None
    if parts:
        last = parts[-1]
        effect = last.get('aftermath','')
        if not effect:
            effect = next((value for label,value in last.get('changes',{}).items() if fact_fields(label)[1]=='aftermath'),'')
        if effect:
            aftermath = dict(text=effect[:600],partId=last['id'],chapter=last['chapter'])
    question = ambiguity(canon,prompt,pov)
    if kind=='rewrite' and not text.strip():
        question = question or 'Что переписать? Открой или напиши черновик. Для принятой части используй «Что затронет правка?».'
    if kind=='impact':
        question = 'Эта часть уже в книге. Сначала посмотри «Что затронет правка?» во вкладке «Части и канон».'
    return dict(intent=kind,label=LABELS[kind],references=references,knowledge=known,world=world,
                relatedFacts=plain,aftermath=aftermath,question=question,targetChapter=chapter,targetPart=part_number,
                characters=scene_characters(canon,prompt,pov,text))


INTENT_GUIDE = {
    'continue':'Продолжай непосредственно после предшествующего события, учитывая записанное последствие как причину следующего хода.',
    'rewrite':'Перепиши только текущий черновик по заданию, не двигай сюжет дальше и не меняй ранее принятый текст.',
    'insert':'Добавь указанный эпизод к текущему черновику, если он есть; сохрани остальные события. Если черновика нет, напиши эпизод после последней принятой части.',
    'write':'Напиши одну сцену по заданному событию, не повторяй принятые части.',
}

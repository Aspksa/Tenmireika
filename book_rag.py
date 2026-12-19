"""Small offline retrieval model: lexical, semantic concepts and canonical graph evidence.

No downloads or embeddings API. TF–IDF is fitted on bounded passages from this book
only, and a compact literary concept lexicon supplements Russian word forms.
"""
from collections import Counter
import math
import re

import scene_memory

CONCEPTS = {
    'silence': r'\b(?:молч\w*|промолч\w*|умолк\w*|не\s+(?:осмел\w*|посме\w*|решил\w*)\s+(?:возраз\w*|ответ\w*|заговор\w*))\b',
    'defiance': r'\b(?:ослуш\w*|воспротив\w*|переч\w*|возраз\w*|пош\w*\s+против|не\s+подчин\w*)\b',
    'mother': r'\b(?:мать|матери|матерью|мам\w*)\b',
    'daughter': r'\b(?:дочь|дочери|дочерью|дочк\w*)\b',
    'fear': r'\b(?:бо[яи]\w*|страх\w*|испуг\w*|опаса\w*|страш\w*|дрож\w*)\b',
    'oath': r'\b(?:клятв\w*|покля\w*|обещ\w*|зарок\w*)\b',
    'conceal': r'\b(?:скры\w*|спрят\w*|ута\w*|замаскир\w*|маскиров\w*)\b',
    'portal': r'\b(?:портал\w*|туннел\w*|тоннел\w*|телепорт\w*|пространствен\w*\s+переход\w*)\b',
    'trust': r'\b(?:довер\w*|положиться|открыл\w*\s+душу|поверил\w*)\b',
    'injury': r'\b(?:ранен\w*|ранами|раны|увечь\w*|кровоточ\w*)\b',
    'depart': r'\b(?:уеха\w*|ушл\w*|уход\w*|сбеж\w*|покину\w*)\b',
    'reveal': r'\b(?:призна\w*|выдал\w*\s+тайн\w*|рассказ\w*\s+правд\w*|раскрыл\w*)\b',
}
PATTERNS = {name:re.compile(expr) for name,expr in CONCEPTS.items()}
MAX_PARTS = 300
MAX_PASSAGES = 4500


_NEGATED_DEFIANCE = re.compile(
    r'\bне\s+(?:(?:ст[ао]л\w*|мог\w*|смог\w*|осмел\w*|посме\w*|решил\w*|захот\w*)\s+)?'
    r'(?:ослуш\w*|воспротив\w*|переч\w*|возраз\w*|пош\w*\s+против)\b')


def concepts(text):
    found={name for name,pattern in PATTERNS.items() if name!='defiance' and pattern.search(text)}
    if PATTERNS['defiance'].search(_NEGATED_DEFIANCE.sub(' ',text)):
        found.add('defiance')
    return found


def passages(text):
    for block in re.split(r'\n\s*\n',text[:26000]):
        # A long paragraph is windowed at word boundaries; keep the quote verbatim.
        block=block.strip()
        offset=0
        while offset<len(block):
            right=min(len(block),offset+650)
            if right<len(block):
                border=block.rfind(' ',offset+360,right)
                if border>offset:
                    right=border
            quote=block[offset:right].strip()
            if quote:
                yield quote
            offset=right


def graph_anchors(graph, cue):
    out={}
    nodes={x['id']:x['label'] for x in graph.get('nodes',[])}
    for edge in graph.get('edges',[]):
        labels=[nodes.get(edge.get(key),'') for key in ('from','to')]
        if edge.get('partId') and any(len(x)>2 and scene_memory.alias_in(cue,scene_memory.norm(x)) for x in labels):
            out.setdefault(edge['partId'],edge)
    return out


def rank(current, cue, graph=None, limit=4):
    cue=scene_memory.norm(cue)
    terms=scene_memory.words(cue)
    semantic=concepts(cue)
    if not terms and not semantic:
        return []
    anchors=graph_anchors(graph or {},cue)
    accepted=current.get('parts',[])
    recent=accepted[-MAX_PARTS:]
    recent_ids={p['id'] for p in recent}
    # A direct reference from the graph can recall a part outside the recent scan.
    parts=[p for p in accepted if p['id'] in anchors and p['id'] not in recent_ids][:12]+recent
    corpus=[]
    df=Counter()
    scanned=0
    for part in reversed(parts):
        for quote in passages(part['text']):
            if scanned>=MAX_PASSAGES:
                break
            scanned+=1
            normal=scene_memory.norm(quote)
            kw=set(terms).intersection(scene_memory.words(normal))
            meaning=semantic & concepts(normal) if semantic else set()
            df.update(kw)
            if kw or meaning or part['id'] in anchors:
                corpus.append((part,quote,kw,meaning))
    n=max(1,scanned)
    result={}
    for part,quote,kw,meaning in corpus:
        edge=anchors.get(part['id'])
        score=sum(1+math.log((n+1)/(df[k]+1)) for k in kw)+3.5*len(meaning)
        if edge:
            score+=1.3
        mode='semantic' if meaning and not kw else 'hybrid' if meaning else 'lexical' if kw else 'graph'
        why=[]
        if kw:
            why.append('Слова задания: '+', '.join(terms[k] for k in terms if k in kw)[:130])
        if meaning:
            why.append('Смысловое совпадение по локальному словарю')
        if edge:
            why.append('Связь в каноне: '+str(edge.get('label',''))[:100])
        # Do not choose an arbitrary manuscript quote solely because a fact belongs
        # to its part: the edge's own evidence is the match.
        source_kind='memory'
        if mode=='graph':
            quote=edge.get('quote','')[:650]
            source_kind=edge.get('sourceType','fact')
            if not quote:
                continue
        row=dict(partId=part['id'],chapter=part['chapter'],title=part['title'],quote=quote,
                 reason=' · '.join(why),kind=source_kind,match=mode)
        if part['id'] not in result or score>result[part['id']][0]:
            result[part['id']]=(score,row)
    for ref in scene_memory.snippets(parts,terms):
        if ref['partId'] not in result:
            result[ref['partId']]=(0.4,{**ref,'match':'lexical'})
    return [ref for _,ref in sorted(result.values(),key=lambda x:(x[0],x[1]['partId']),reverse=True)[:limit]]

_QUERY_FILLER = re.compile(
    r'\b(?:где|когда|найди|покажи|впервые|в\s+первый\s+раз|в\s+какой\s+сцене|'
    r'в\s+какой\s+главе|первое\s+упоминание)\b')
_FIRST = re.compile(r'\b(?:впервые|в\s+первый\s+раз|первое\s+упоминание)\b')
_ROLES = {'mother','daughter'}


def search(current, query, graph=None):
    """Offer evidence, not a narrated answer, for an author's ordinary question."""
    query = scene_memory.norm(query)
    chronological = bool(_FIRST.search(query))
    cue = ' '.join(_QUERY_FILLER.sub(' ',query).split())
    if not cue:
        return dict(references=[],uncertain=True,message='Укажи героя, предмет или событие для поиска.')
    parts=current['parts']
    limit=MAX_PARTS
    window=parts[:limit] if chronological else parts[-limit:]
    rows=rank(dict(current,parts=window),cue,graph,limit=20)
    terms=set(scene_memory.words(cue))
    meanings=concepts(cue)
    event=meanings-_ROLES
    def support(ref):
        evidence=scene_memory.norm(ref.get('quote',''))
        overlap=terms & scene_memory.words(evidence).keys()
        shared=meanings & concepts(evidence)
        if event:
            return bool(event & shared) and bool(overlap or shared & _ROLES)
        return bool(len(overlap)>=2 or (len(terms)==1 and overlap) or (overlap and shared))
    strong = [ref for ref in rows if support(ref)]
    if chronological:
        strong.sort(key=lambda row:(row['chapter'],row['partId']))
    refs=(strong or rows)[:5]
    if not refs:
        msg='Подходящего источника не найдено. Попробуй имя, предмет или конкретное действие.'
    elif not strong:
        msg='Есть похожие места, но совпадение слабое. Открой отрывок и проверь сам.'
    elif chronological:
        msg='Ранние совпадения среди найденных отрывков. Поиск не доказывает, что это первое событие.'
    else:
        msg='Найденные отрывки, не вывод о сюжете.'
    bounded = len(parts)>limit or sum(len(p['text']) for p in window)>MAX_PASSAGES*350 or any(
        len(p['text'])>26000 for p in window)
    if bounded:
        msg+=' Поиск ограничен размером подборки.'
    return dict(references=refs,uncertain=not bool(strong),message=msg,chronological=chronological,bounded=bounded)

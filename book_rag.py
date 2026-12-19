"""Small offline retrieval model: lexical, semantic concepts and canonical graph evidence.

No downloads or embeddings API. TF–IDF is fitted on bounded passages from this book
only, and a compact literary concept lexicon supplements Russian word forms.
"""
from collections import Counter
from itertools import islice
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
    'depart': r'\b(?:уеха\w*|ушел|ушл\w*|уход\w*|сбеж\w*|покину\w*)\b',
    'reveal': r'\b(?:призна\w*|выдал\w*\s+тайн\w*|рассказ\w*\s+правд\w*|раскрыл\w*)\b',
}
PATTERNS = {name:re.compile(expr) for name,expr in CONCEPTS.items()}
MAX_PARTS = 300
MAX_PASSAGES = 4500


_NEGATED_DEFIANCE = re.compile(
    r'\bне\s+(?:(?:ст[ао]л\w*|мог\w*|смог\w*|осмел\w*|посме\w*|решил\w*|захот\w*)\s+)?'
    r'(?:ослуш\w*|воспротив\w*|переч\w*|возраз\w*|пош\w*\s+против)\b')

# These patterns find possible evidence, not plot facts. Verbs are limited to
# observed forms; infinitives and most suppositions are not useful evidence.
_INDIRECT = {
    'defiance': re.compile(
        r'\b(?:не\s+поклони(?:лась|лся|лись)|не\s+склони(?:ла|л|ли)\s+голову|'
        r'отказа(?:лась|лся|лись)\s+(?:выполнять|исполнять|подчиниться))\b'),
    'reveal': re.compile(
        r'\b(?:выдала|выдал|выдали)\s+(?:себя|его|ее)\s+с\s+головой\b|'
        r'\b(?:проговорилась|проговорился|проговорились|сболтнула|сболтнул|сболтнули)\b'),
    'depart': re.compile(
        r'\b(?:вышла|вышел|вышли)\s+(?:из\s+зала|за\s+ворота)\b|'
        r'\b(?:захлопнула|захлопнул|захлопнули)\s+дверь\s+за\s+собой\b'),
}
_HYPOTHETICAL = re.compile(
    r'\b(?:если|хотел\w*|мечтал\w*|боял\w*|пообещал\w*|кажется|возможно|'
    r'показал(?:ось|ся|ась))\b|(?<!\w)бы(?!\w)')
_NO_REVEAL = re.compile(r'\bне\s+(?:(?:ст[ао]л\w*|мог\w*|смог\w*)\s+)?(?:проговор\w*|сболтн\w*|выда\w*)\b')
_NO_DEPART = re.compile(r'\bне\s+(?:(?:ст[ао]л\w*|мог\w*|смог\w*)\s+)?(?:выш\w*|захлопн\w*)\b')


def indirect_events(text):
    found=set()
    for sentence in re.split(r'[.!?…;]+', text):
        if _HYPOTHETICAL.search(sentence):
            continue
        for event, pattern in _INDIRECT.items():
            cleared = (_NO_REVEAL.sub(' ', sentence) if event=='reveal' else
                       _NO_DEPART.sub(' ', sentence) if event=='depart' else sentence)
            if pattern.search(cleared):
                found.add(event)
    return found


def concepts(text):
    found={name for name,pattern in PATTERNS.items() if name!='defiance' and pattern.search(text)}
    if PATTERNS['defiance'].search(_NEGATED_DEFIANCE.sub(' ',text)):
        found.add('defiance')
    return found


def passages(text, cut=26000):
    for block in re.split(r'\n\s*\n',text[:cut]):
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


def search_window(parts, chronological, limit):
    if len(parts)<=limit:
        return parts
    if chronological:
        # Keep the earliest half, then sample the rest rather than silently
        # treating an arbitrary chapter range as the entire book.
        fixed=limit//2
        tail=parts[fixed:]
        return parts[:fixed]+sample_parts(tail,limit-fixed)
    fixed=limit//2
    return sample_parts(parts[:-fixed],limit-fixed)+parts[-fixed:]


def sample_parts(parts, count):
    if count<=0:
        return []
    if len(parts)<=count:
        return parts
    if count==1:
        return parts[:1]
    return [parts[i*(len(parts)-1)//(count-1)] for i in range(count)]


def excerpts(parts, spread, report=None):
    if not spread:
        for part in reversed(parts):
            for quote in passages(part['text']):
                yield part, quote
        return
    # Allocate coverage across parts before favoring the latest text. Include
    # the end of long parts; a large recent chapter cannot consume all slots.
    quota=max(1,MAX_PASSAGES//max(1,len(parts)))
    for part in parts:
        quotes=list(passages(part['text'],cut=None))
        if report is not None and len(quotes)>quota:
            report['sampled']=True
        # Sample in manuscript order so the first and last passages survive.
        for quote in sample_parts(quotes,quota):
            yield part, quote


def rank(current, cue, graph=None, limit=4, *, spread=False, report=None):
    cue=scene_memory.norm(cue)
    terms=scene_memory.words(cue)
    semantic=concepts(cue)
    if not terms and not semantic:
        return []
    anchors=graph_anchors(graph or {},cue)
    accepted=current.get('parts',[])
    window=search_window(accepted,False,MAX_PARTS) if spread else accepted[-MAX_PARTS:]
    within={p['id'] for p in window}
    # A direct reference from the graph can recall a part outside the bounded scan.
    extra=[p for p in accepted if p['id'] in anchors and p['id'] not in within][:12]
    parts=extra+window
    if report is not None and len(parts)<len(accepted):
        report['sampled']=True
    corpus=[]
    df=Counter()
    scanned=0
    for part,quote in islice(excerpts(parts,spread,report),MAX_PASSAGES):
        scanned+=1
        normal=scene_memory.norm(quote)
        kw=set(terms).intersection(scene_memory.words(normal))
        meaning=semantic & concepts(normal) if semantic else set()
        inferred=(semantic & indirect_events(normal))-meaning if spread and semantic & _INDIRECT.keys() and (semantic & _ROLES)<=meaning else set()
        df.update(kw)
        if kw or meaning or inferred or part['id'] in anchors:
            corpus.append((part,quote,kw,meaning,inferred))
    n=max(1,scanned)
    result={}
    for part,quote,kw,meaning,inferred in corpus:
        edge=anchors.get(part['id'])
        score=sum(1+math.log((n+1)/(df[k]+1)) for k in kw)+3.5*len(meaning)+2.8*len(inferred)
        if spread and (meaning-_ROLES or inferred):
            # Put evidence of the action ahead of mere co-occurrence of names.
            score+=6
        if edge:
            score+=1.3
        mode='semantic' if meaning and not kw else 'hybrid' if meaning else 'lexical' if kw else 'graph'
        why=[]
        if kw:
            why.append('Слова задания: '+', '.join(terms[k] for k in terms if k in kw)[:130])
        if meaning:
            why.append('Смысловое совпадение по локальному словарю')
        if inferred:
            mode='indirect'
            why.append('Возможное совпадение по поступку, не подтверждение события')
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


def recall(current, cue, graph=None, limit=4, *, include_ending=False, demoted=()):
    """Prepare a few explainable sources for the next scene, not an answer."""
    scan={}
    rows=rank(current,cue,graph,limit=limit*4,spread=True,report=scan)
    lower=set(demoted)
    if lower:
        rows.sort(key=lambda row:row['partId'] in lower)
        rows=[dict(row,reason=row['reason']+' · Раньше читатель отмечал источник как не по сюжету')
              if row['partId'] in lower else row for row in rows]
    accepted=current.get('parts',[])
    last=accepted[-1] if accepted else {}
    tail=last.get('text','')[-7000:]
    keys=scene_memory.words(cue).keys()
    relevant=[]
    seen=set()
    for row in rows:
        quote=row['quote']
        if not quote or quote in seen:
            continue
        if not include_ending and row['partId']==last.get('id') and row['kind']=='memory' and quote in tail:
            continue  # This is already a separately selectable source.
        if row['match']=='indirect':
            shared=keys & scene_memory.words(quote).keys()
            roles=concepts(scene_memory.norm(cue)) & _ROLES
            if not shared and len(roles)<2:
                continue  # A similar gesture alone does not connect two scenes.
            row=dict(row,evidence='косвенный отрывок; не подтверждение события')
        seen.add(quote)
        relevant.append(row)
        if len(relevant)==limit:
            break
    return relevant, bool(scan.get('sampled'))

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
    window=search_window(parts,chronological,limit)
    report={}
    rows=rank(dict(current,parts=window),cue,graph,limit=20,spread=True,report=report)
    terms=set(scene_memory.words(cue))
    meanings=concepts(cue)
    event=meanings-_ROLES
    def support(ref):
        evidence=scene_memory.norm(ref.get('quote',''))
        overlap=terms & scene_memory.words(evidence).keys()
        shared=meanings & concepts(evidence)
        if event:
            if event & shared and (overlap or shared & _ROLES):
                return True
            return bool(event & indirect_events(evidence) and meanings & _ROLES and
                        (meanings & _ROLES) <= shared and ref.get('kind')=='memory')
        return bool(len(overlap)>=2 or (len(terms)==1 and overlap) or (overlap and shared))
    strong = [ref for ref in rows if support(ref)]
    if chronological:
        strong.sort(key=lambda row:(row['chapter'],row['partId']))
    refs=(strong or rows)[:5]
    indirect_only=bool(strong and refs and all(ref['match']=='indirect' for ref in refs))
    if not refs:
        msg='Подходящего источника не найдено. Попробуй имя, предмет или конкретное действие.'
    elif not strong:
        msg='Есть похожие места, но совпадение слабое. Открой отрывок и проверь сам.'
    elif indirect_only:
        msg='Нашлись косвенные признаки. Проверь отрывки: они не доказывают событие.'
        if chronological:
            msg+=' Поиск не доказывает, что это первое событие.'
    elif chronological:
        msg='Ранние совпадения среди найденных отрывков. Поиск не доказывает, что это первое событие.'
    else:
        msg='Найденные отрывки, не вывод о сюжете.'
    bounded = len(parts)>limit or report.get('sampled',False)
    if bounded:
        msg+=' Поиск ограничен размером подборки.'
    return dict(references=refs,uncertain=not strong or indirect_only,message=msg,chronological=chronological,bounded=bounded)

"""Small deterministic working-title picker. No requests outside the local app."""
import re
import unicodedata


def key(text):
    return ' '.join(unicodedata.normalize('NFKC',text).casefold().replace('ё','е').split())


# Editorial titles for motifs that really occur in the author's notes. Use
# combined titles first, then single motifs, without copying private prose.
THEMES = {name:re.compile(expr) for name,expr in {
    'crown': r'\b(?:королев\w*|корон\w*|трон\w*|дворц\w*|дворец)\b',
    'family': r'\b(?:мать|матери|доч\w*|сестр\w*|наследниц\w*)\b',
    'flame': r'\b(?:огон\w*|огн\w*|пламен\w*|сжиг\w*)\b',
    'letter': r'\b(?:писем|письм\w*|печат\w*|конверт\w*)\b',
    'night': r'\b(?:ноч\w*|полуноч\w*|сумер\w*|закат\w*)\b',
    'space': r'\b(?:космос\w*|космическ\w*|орбит\w*|звездолет\w*|планет\w*|галактик\w*)\b',
    'secret': r'\b(?:тайн\w*|заговор\w*|секрет\w*|улика\w*|улик\w*|детектив\w*|расслед\w*)\b',
    'sea': r'\b(?:море|моря|морем|морск\w*|океан\w*|берег\w*|волн\w*|корабл\w*)\b',
    'winter': r'\b(?:зим\w*|снег\w*|мороз\w*|север\w*|лед\w*)\b',
    'forest': r'\b(?:лес|лесу|лесн\w*|роща|рощ\w*|чащ\w*)\b',
    'travel': r'\b(?:путешеств\w*|странств\w*|дорог\w*|портал\w*|переход\w*)\b',
    'love': r'\b(?:любов\w*|влюб\w*|свидан\w*|расставан\w*|влюблен\w*)\b',
}.items()}

OPTIONS = (
    (('crown','flame','family'),('Пламя двух корон','Наследница огня','Огонь под короной')),
    (('crown','letter'),('Письмо под королевской печатью','Печать у трона','Конверт для королевы')),
    (('crown','flame'),('Огонь под короной','Трон из пепла','Коронованное пламя')),
    (('crown','family'),('По обе стороны трона','Две стороны короны','Наследие короны')),
    (('space','secret'),('Тайна пустой орбиты','Сигнал за последней звездой','Молчание орбиты')),
    (('sea','winter'),('Берег подо льдом','Северный прилив','Море до оттепели')),
    (('sea','love'),('Там, где ждут корабли','Любовь по ту сторону моря','Берег для двоих')),
    (('forest','night'),('Сумерки в чаще','Лес после заката','Где темнеет роща')),
    (('letter','secret'),('Тайна запечатанного письма','Письмо без подписи','Чужая печать')),
    (('crown',),('В тени короны','По ту сторону трона','За дверями тронного зала')),
    (('space',),('По ту сторону звёзд','Дальняя орбита','До последней звезды')),
    (('letter',),('Письмо с рассветом','Неотправленное письмо','След печати')),
    (('secret',),('То, что осталось тайной','По следу тишины','Чужой секрет')),
    (('sea',),('За чертой прилива','Другой берег','Море перед рассветом')),
    (('winter',),('До первой оттепели','После первого снега','Холодное утро')),
    (('forest',),('За последней сосной','Голос старой рощи','По ту сторону леса')),
    (('travel',),('Туда, где кончается дорога','Дорога без карты','За следующим поворотом')),
    (('flame',),('Там, где остаётся пепел','Нить огня','Последнее пламя')),
    (('love',),('Между двумя встречами','Одна встреча спустя','Когда мы останемся вдвоём')),
    (('night',),('До первого света','После заката','Тишина сумерек')),
)


def pick(premise, occupied=()):
    normalized=key(premise)
    matched={name for name,pattern in THEMES.items() if pattern.search(normalized)}
    reserved={key(title) for title in occupied}
    for motifs,titles in OPTIONS:
        if not matched.issuperset(motifs):
            continue
        for title in titles:
            code=key(title)
            if code not in reserved:
                return title
    fallback='Новая история'
    if key(fallback) not in reserved:
        return fallback
    i=2
    while key(f'{fallback} {i}') in reserved:
        i+=1
    return f'{fallback} {i}'

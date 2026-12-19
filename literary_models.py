"""Cloud.ru literary profiles. Only read the public catalogue before consent."""
from decimal import Decimal
from html.parser import HTMLParser
from http.client import HTTPException
import re
from threading import Lock
from time import monotonic
from urllib.parse import parse_qs, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


CATALOG = 'https://cloud.ru/products/evolution-ai-factory/catalog-foundation-models'
PROFILES = {
    'free': ('GigaChat/GigaChat-4-708B-A41','GigaChat 4 708B','Русская проза и диалоги'),
    'deepseek': ('deepseek-ai/DeepSeek-V4.1-Flash-1214','DeepSeek V4.1 Flash-1214','Сложная сцена'),
    'qwen': ('qwen/qwen3.7-flash','Qwen3.7 Flash','Быстрый набросок'),
}
_IDS = {row[0] for row in PROFILES.values()}
_LABELS = ('Входные токены, 1 млн','Генерируемые токены, 1 млн')


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _price(text):
    if text=='Бесплатно':
        return '0'
    compact=''.join(text.split()).replace(',','.')
    match=re.fullmatch(r'(\d{1,8}(?:\.\d{1,8})?)₽',compact)
    return format(Decimal(match[1]).normalize(),'f') if match else None


class _Cards(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth=0
        self.text=[]
        self.ids=set()
        self.result={}
        self.conflicts=set()

    def handle_starttag(self,tag,attributes):
        attrs=dict(attributes)
        if tag=='div':
            if self.depth:
                self.depth+=1
            elif attrs.get('data-test-id')=='foundation-model':
                self.depth=1
                self.text=[]
                self.ids=set()
        if self.depth and tag=='a':
            link=urlsplit(attrs.get('href') or '')
            if link.scheme=='https' and link.netloc=='console.cloud.ru' and link.path=='/spa/ml-foundation-models/models':
                self.ids.update(x for x in parse_qs(link.query).get('model-id',[]) if x in _IDS)

    def handle_data(self,value):
        if self.depth and value.strip():
            segment=value.strip()
            # A price may arrive in two data events split by an HTML comment.
            if segment=='₽' and self.text:
                self.text[-1]+=' ₽'
            else:
                self.text.append(segment)

    def handle_endtag(self,tag):
        if tag!='div' or not self.depth:
            return
        self.depth-=1
        if self.depth or len(self.ids)!=1:
            return
        ident=next(iter(self.ids))
        try:
            if any(self.text.count(label)!=1 for label in _LABELS):
                return
            values=tuple(_price(self.text[self.text.index(label)+1]) for label in _LABELS)
        except IndexError:
            return
        if None in values:
            return
        if ident in self.result and self.result[ident]!=values:
            self.conflicts.add(ident)
        self.result[ident]=values


def parse_catalog(page):
    parser=_Cards()
    parser.feed(page)
    parser.close()
    return {ident:prices for ident,prices in parser.result.items() if ident not in parser.conflicts}


_cache=({},0.)
_lock=Lock()


def rates():
    global _cache
    with _lock:
        if monotonic()<_cache[1]:
            return _cache[0]
        try:
            # No API key, query or manuscript data travels in this GET.
            req=Request(CATALOG,headers={'Accept':'text/html','User-Agent':'Tenmireika/1'})
            with build_opener(_NoRedirect).open(req,timeout=6) as response:
                raw=response.read(2_000_001)
            found=parse_catalog(raw.decode('utf-8')) if len(raw)<=2_000_000 else {}
        except (OSError,ValueError,HTTPException):
            found={}
        _cache=(found,monotonic()+(45 if found else 8))
        return found


def options(prices):
    rows=[]
    for key,(ident,label,note) in PROFILES.items():
        rate=prices.get(ident)
        known=rate is not None
        paid=bool(known and any(value!='0' for value in rate))
        allowed=known and (key!='free' or not paid)
        message=('Тариф не подтверждён в каталоге.' if not known else
                 'Модель больше не указана как бесплатная. Запрос отключён.' if key=='free' and paid else
                 f'{rate[0]} ₽ вход / {rate[1]} ₽ выход за 1 млн токенов.' if paid else
                 'По текущему публичному каталогу бесплатно.')
        rows.append(dict(key=key,id=ident,label=label,note=note,allowed=allowed,paid=paid,
                         rate=list(rate) if known else None,message=message))
    return rows

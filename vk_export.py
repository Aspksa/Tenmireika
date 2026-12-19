"""Small dependency-free XLSX writer for the fixed VK report columns."""
from io import BytesIO
import re
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile


def sheets(group, report):
    yield 'Сводка', [
        ['Группа', group['name'], group['id']], ['Дата отчёта', report['today']],
        ['Дней', 'Прирост', 'Сумма охватов', 'Вступления', 'Выходы', 'Лайки', 'Комментарии', 'Репосты'],
        *[[d[k] for k in ('days','delta','reach','subscribed','unsubscribed','likes','comments','copies')]
          for d in report['digests']],
        [], ['Прогноз на дату', 'Участники', 'Недель истории'],
        *[[d['date'], d['estimate'], d['weeks']] for d in report['projections']],
        *[[alert] for alert in report['alerts']]]
    keys = ('day','members','reach','reach_subscribers','mobile_reach','visitors','views','mobile_views',
            'likes','comments','copies','hidden','subscribed','unsubscribed')
    yield 'Динамика', [
        ['Дата','Участники','Охват','Охват подписчиков','Моб. охват','Посетители','Просмотры',
         'Моб. просмотры','Лайки','Комментарии','Репосты','Скрытия','Вступления','Выходы'],
        *[[r.get(k) for k in keys] for r in report['daily']]]
    wall = report['wall']
    yield 'Посты', [
        ['Дата замера', wall.get('day'), 'Участники', wall.get('members')],
        ['ID','Дата','Час МСК','Формат','Охват','Охват подписчиков','Вирусный охват','Рекламный охват','Просмотры','Лайки','Комментарии','Репосты','ER, %','Темы'],
        *[[r.get(k) for k in ('id','day','hour','format','reach','reach_subscribers','reach_viral','reach_ads','views','likes','comments','reposts','er')]
          + [', '.join(r['topics'])] for r in wall.get('posts', [])],
        [], ['Позитивные','Негативные','Без явной оценки'],
        [wall.get('tone', {}).get(k) for k in ('positive','negative','mixed')]]
    rows = [['Дата','Категория','Название','Человек','База']]
    for sample in report['samples'][-1:]:
        groups = {'Интересы': (sample['topics'], sample['filled']), 'Города': (sample['cities'], sample['located'])}
        for key, label in [('ages','Возраст'),('countries','Страны'),('sexes','Пол'),('activity','Вход в ВК')]:
            data = sample.get('demographics', {}).get(key)
            if data:
                groups[label] = (data['items'], data['total'])
        for label, (items, total) in groups.items():
            rows.extend([sample['day'], label, item['name'], item['count'], total] for item in items)
        rows.append([sample['day'], 'Статус', 'Заблокированы', sample.get('blocked'), sample['requested']])
    yield 'Аудитория', rows


def cell(value):
    if value is None:
        return '<c/>'
    if type(value) in (float, int):
        return f'<c><v>{value}</v></c>'
    # Always inline text, including names beginning with Excel formula characters.
    safe = escape(re.sub(r'[\x00-\x1f\ud800-\udfff\ufffe\uffff]', ' ', str(value)))
    return f'<c t="inlineStr"><is><t>{safe}</t></is></c>'


def workbook(group, report):
    stream = BytesIO()
    base = 'http://schemas.openxmlformats.org/'
    ns = base + 'spreadsheetml/2006/main'
    rel = base + 'officeDocument/2006/relationships'
    relationships = '<Relationships xmlns="' + base + 'package/2006/relationships">'
    mime = 'application/vnd.openxmlformats-officedocument.spreadsheetml.'
    types = ['<Types xmlns="' + base + 'package/2006/content-types">',
             '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
             f'<Override PartName="/xl/workbook.xml" ContentType="{mime}sheet.main+xml"/>']
    book = [f'<workbook xmlns="{ns}" xmlns:r="{rel}"><sheets>']
    refs = [relationships]
    with ZipFile(stream, 'w', ZIP_DEFLATED) as archive:
        archive.writestr('_rels/.rels', relationships +
                         f'<Relationship Id="r1" Type="{rel}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        for i, (name, rows) in enumerate(sheets(group, report), 1):
            path = f'worksheets/sheet{i}.xml'
            types.append(f'<Override PartName="/xl/{path}" ContentType="{mime}worksheet+xml"/>')
            refs.append(f'<Relationship Id="r{i}" Type="{rel}/worksheet" Target="{path}"/>')
            book.append(f'<sheet name="{name}" sheetId="{i}" r:id="r{i}"/>')
            content = ''.join('<row>' + ''.join(map(cell, row)) + '</row>' for row in rows)
            archive.writestr('xl/' + path, f'<worksheet xmlns="{ns}"><cols><col min="1" max="14" '
                             f'width="21" customWidth="1"/></cols><sheetData>{content}</sheetData></worksheet>')
        archive.writestr('[Content_Types].xml', ''.join(types) + '</Types>')
        archive.writestr('xl/workbook.xml', ''.join(book) + '</sheets></workbook>')
        archive.writestr('xl/_rels/workbook.xml.rels', ''.join(refs) + '</Relationships>')
    return stream.getvalue()

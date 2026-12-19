// Aggregate data only. The server handles VK credentials and the collection schedule.
const favoritesKey = 'tenmireika.vk.favorites';
let favorites = new Set();
try { favorites = new Set(JSON.parse(localStorage.getItem(favoritesKey))); } catch {}
const signed = n => (n > 0 ? '+' : '') + vkNumber(n);
const percent = n => n == null ? '—' : n.toLocaleString('ru-RU', {maximumFractionDigits:3})+'%';
const trend = n => n > 0 ? 'gain' : n < 0 ? 'loss' : '';

function drawStar() {
  const active = favorites.has(groupId);
  $('vkStar').textContent = active ? '★ В избранном' : '☆ В избранное';
  $('vkStar').setAttribute('aria-pressed', active);
}
$('vkStar').onclick = () => {
  if (favorites.has(groupId)) favorites.delete(groupId);
  else favorites.add(groupId);
  try { localStorage.setItem(favoritesKey, JSON.stringify([...favorites])); }
  catch { vkNote('vkFeedback','Избранное доступно до перезагрузки.'); }
  drawStar();
};

function setFullReport(full) {
  prefs.classList.toggle('report-full',full);
  $('vkFull').setAttribute('aria-pressed',full);
  $('vkFull').title = $('vkFull').ariaLabel = full ? 'Свернуть отчёт' : 'На весь экран';
  $('vkFull').innerHTML = icon(full ? 'shrink':'expand');
}
$('vkFull').onclick = () => setFullReport(!prefs.classList.contains('report-full'));
$('goWall').onclick = () => {
  $('wallPanel').open = true;
  $('wallPanel').scrollIntoView({block:'start'});
  if (!vkReport?.wall.posts) $('wallKey').focus();
};
$('wallForm').onsubmit = event => {
  event.preventDefault();
  vkAction('wall');
};

function cards(root, values) {
  root.replaceChildren();
  for (const [label,value] of values) {
    const card = element('div',label);
    card.append(element('strong',value));
    root.append(card);
  }
}

let comparisonRows = [];
$('compareGroups').onclick = async () => {
  comparisonRows = [];
  $('compareQuery').value = '';
  $('compareSummary').replaceChildren();
  $('compareRows').textContent = 'Загрузка…';
  $('comparison').showModal();
  try {
    comparisonRows = (await api('vk',{action:'compare'})).groups;
    drawComparison();
  } catch (error) { $('compareRows').textContent = error.message; }
};
$('closeCompare').onclick = () => $('comparison').close();
for (const id of ['compareQuery','starsOnly','sortGroups']) $(id).oninput = drawComparison;

function drawComparison() {
  const root = $('compareRows'), key = $('sortGroups').value;
  const query = normalize($('compareQuery').value.trim());
  const rows = comparisonRows.filter(g => (!$('starsOnly').checked || favorites.has(g.id)) &&
    normalize(g.name+' '+g.id).includes(query));
  rows.sort((a,b) => key === 'name' ? a.name.localeCompare(b.name,'ru') :
    (b[key] ?? -Infinity) - (a[key] ?? -Infinity) || a.id-b.id);
  const sum = field => {
    const known = rows.filter(g => g[field]!=null);
    if (!known.length) return '—';
    const value = known.reduce((n,g) => n + g[field],0);
    return (field === 'growth' ? signed(value) : vkNumber(value)) +
      (known.length === rows.length ? '' : ' ('+known.length+' гр.)');
  };
  cards($('compareSummary'), [['Группы',rows.length],['Подписки',sum('members')],
    ['Прирост',sum('growth')],['Охват · 7 дн.',sum('reach')]]);
  root.replaceChildren();
  if (!rows.length) return root.append(element('p','Группы не найдены'));
  const head = element('div',null,'compare-row');
  for (const label of ['Группа','Участники','Прирост','Охват','ER']) head.append(element('span',label));
  root.append(head);
  rows.forEach((g,i) => {
    const button = element('button',null,'compare-row');
    const label = element('span',(i+1)+'. '+(favorites.has(g.id) ? '★ ' : '')+g.name);
    label.append(element('small','ID '+g.id+(g.observed ? ' · '+vkDate(g.observed) : '')));
    if (vk.failed?.includes(g.id)) label.append(element('small','Ошибка фонового замера','loss'));
    if (g.alerts.length) label.append(element('small','⚠ '+g.alerts.join(' '),'loss'));
    const rate = element('span',percent(g.er));
    if (g.postDay) rate.append(element('small',vkDate(g.postDay)));
    button.append(label,element('span',vkNumber(g.members)),element('span',signed(g.growth),trend(g.growth)),
      element('span',vkNumber(g.reach)),rate);
    button.onclick = () => {
      $('comparison').close();
      groupId = g.id;
      $('vkSearch').value = '';
      renderVk();
    };
    root.append(button);
  });
}

function inspectChart(root, svg, series, key) {
  const output = element('output');
  const slider = element('input');
  slider.type = 'range';
  slider.min = 0;
  slider.max = slider.value = series.length-1;
  slider.setAttribute('aria-label','Дата на графике');
  const dots = svg.querySelectorAll('circle');
  let active;
  function select(index) {
    active?.classList.remove('hot');
    active = dots[index];
    active.classList.add('hot');
    slider.value = index;
    const row = series[index];
    output.textContent = vkDate(row.day)+' · '+metrics[key]+' — '+vkNumber(row[key]);
    slider.setAttribute('aria-valuetext',output.textContent);
  }
  slider.oninput = () => select(Number(slider.value));
  svg.onpointermove = svg.onclick = e => {
    const box = svg.getBoundingClientRect();
    const x = (e.clientX-box.left)*500/box.width;
    let nearest = 0;
    dots.forEach((dot,i) => {
      if (Math.abs(dot.cx.baseVal.value-x)<Math.abs(dots[nearest].cx.baseVal.value-x)) nearest=i;
    });
    select(nearest);
  };
  select(series.length-1);
  root.prepend(output);
  root.append(slider);
}

const weekdays = ['Пн','Вт','Ср','Чт','Пт','Сб','Вс'];
function drawCalendar(series, metric, today, period) {
  const root = $('calendar');
  root.replaceChildren();
  const values = new Map(series.map(r => [r.day,r[metric]]));
  const high = Math.max(1,...values.values());
  const end = dayNumber(today) - (metric === 'members' ? 0 : 1);
  const grid = element('div',null,'day-grid');
  for (const name of weekdays) grid.append(element('small',name));
  const output = element('output',metrics[metric]+' · нажмите на дату. Тире означает пропуск.');
  for (let i=end-period+1; i<=end; i++) {
    const date = new Date(i*86400000), stamp = date.toISOString().slice(0,10);
    const value = values.get(stamp);
    const cell = element('button',stamp.slice(8));
    cell.style.gridColumn = (date.getUTCDay()+6)%7+1;
    cell.title = cell.ariaLabel = vkDate(stamp)+' · '+metrics[metric]+' — '+vkNumber(value);
    if (value != null) cell.style.background = 'rgba(55,211,183,'+(.10+.38*value/high)+')';
    cell.append(element('small',vkNumber(value)));
    cell.onclick = () => output.textContent = cell.title;
    grid.append(cell);
  }
  root.append(output,grid);
}

function table(headers, rows) {
  const wrap = element('div',null,'table-wrap');
  const node = element('table');
  const head = node.createTHead().insertRow();
  for (const title of headers) head.append(element('th',title));
  const body = node.createTBody();
  for (const values of rows) {
    const tr = body.insertRow();
    for (const value of values) tr.insertCell().append(value);
  }
  wrap.append(node);
  return wrap;
}

function drawDemographics(root,data) {
  if (!data.demographics) return;
  for (const [key,label] of [['sexes','Пол'],['ages','Возраст'],['countries','Страны'],['activity','Последний вход в ВК']]) {
    const {items,total} = data.demographics[key];
    const section = element('div');
    section.append(element('b',label+' · '+total));
    if (!items.length) section.append(element('p','Нет категорий от 5 человек.'));
    else {
      const colors = ['#62ebcb','#92a9ff','#f9b676','#e39afb','#68c9fc','#ec8888','#b9ce7a','#aa8fe6','#f5e192','#99b0c9'];
      const ring = element('div',null,'distribution');
      const stops = [];
      let start = 0;
      items.forEach((item,i) => {
        const pct = 100*item.count/total;
        stops.push(colors[i]+' '+start+'% '+(start+pct)+'%');
        start += pct;
        const line = element('div',null,'vk-line');
        const dot = element('i');
        dot.style.background = colors[i];
        line.append(dot,element('span',item.name),element('span',vkNumber(pct)+'%'));
        section.append(line);
      });
      ring.style.background = 'conic-gradient('+stops.join(',')+', #243048 '+Math.min(start,100)+'% 100%)';
      section.insertBefore(ring,section.children[1]);
    }
    root.append(section);
  }
  root.append(element('p','Доли рассчитаны среди анкет с известным значением. Серый сектор — остальные категории. Вход в ВК не означает посещение группы.'));
  root.append(element('p','Заблокированы ВК — '+(data.blocked == null ? 'менее пяти анкет' :
    data.blocked+' из '+data.requested+' ('+vkNumber(100*data.blocked/data.requested)+'%)')+
    '. Это косвенный сигнал, по нему нельзя определить долю ботов.'));
}

function rankByRate(posts, field) {
  const groups = new Map();
  for (const post of posts) {
    for (const label of [post[field]].flat()) {
      if (!groups.has(label)) groups.set(label,[]);
      groups.get(label).push(post.er);
    }
  }
  return Array.from(groups, ([label,rates]) => {
    const known = rates.filter(v => v!=null);
    return {label, count:rates.length, measured:known.length,
      rate:known.length ? known.reduce((a,b)=>a+b,0)/known.length : null};
  }).sort((a,b) => (b.rate ?? -1)-(a.rate ?? -1));
}

function heatmap(posts) {
  const wrap = element('div',null,'table-wrap');
  const grid = element('div',null,'heat-grid');
  const output = element('output','День и час публикации · Москва');
  grid.append(element('span'));
  for (let h=0; h<24; h++) grid.append(element('small',h));
  const high = Math.max(.001,...posts.map(p=>p.er ?? 0));
  weekdays.forEach((day,i) => {
    grid.append(element('small',day));
    for (let hour=0; hour<24; hour++) {
      const bucket = posts.filter(p=>p.weekday===i && p.hour===hour);
      const cell = element(bucket.length ? 'button':'span');
      if (bucket.length) {
        const {rate} = rankByRate(bucket,'hour')[0];
        cell.title = cell.ariaLabel = day+' '+hour+':00 · постов '+bucket.length+' · ER '+percent(rate);
        cell.dataset.er = rate == null ? '—' : vkNumber(rate);
        if (rate!=null) cell.style.background = 'rgba(86,236,202,'+(.18+.82*rate/high)+')';
        else cell.style.background = '#64738b';
        cell.onclick = cell.onfocus = cell.onpointerenter = () => output.textContent = cell.title;
      }
      grid.append(cell);
    }
  });
  wrap.append(output,grid);
  return wrap;
}

function drawWall(wall) {
  const root = $('wallStats');
  root.replaceChildren();
  const posts = wall.posts || [];
  const formats = rankByRate(posts,'format'), topics = rankByRate(posts,'topics');
  const hours = rankByRate(posts,'hour').filter(b => b.measured >= 2);
  const hour = hours.length >= 2 && hours[0].rate > hours.at(-1).rate ? hours[0] : null;
  if (!posts.length) return {};
  const ranked = posts.slice().sort((a,b) => (b.er ?? -1)-(a.er ?? -1));
  const known = ranked.filter(p=>p.er!=null);
  root.append(element('h4','Стена · '+vkDate(wall.day)+' · '+posts.length+' постов'));
  for (const warning of wall.warnings) root.append(element('p',warning,'loss'));
  root.append(element('p','ER = (лайки + комментарии + репосты) / '+vkNumber(wall.members)+
    ' участников на дату замера × 100%. У новых записей было меньше времени собрать реакции.'));
  if (known.length >= 2) {
    const first = known[0], last = known.at(-1);
    root.append(element('p',first.er === last.er ? 'У всех измеренных постов одинаковый ER.' :
      'Максимальный ER — №'+first.id+' ('+percent(first.er)+'). Минимальный — №'+last.id+' ('+percent(last.er)+').'));
  }
  root.append(table(['Пост','Дата МСК','Формат','Охват','Подписчики','Вирусный','Рекламный','Просмотры','Лайки','Комм.','Репосты','ER'], ranked.map(p=>{
    const link = element('a','№'+p.id);
    link.href = 'https://vk.com/wall-'+groupId+'_'+p.id;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    return [link,vkDate(p.day)+' '+(p.time || p.hour+':00'),p.format,...['reach','reach_subscribers','reach_viral','reach_ads','views','likes','comments','reposts'].map(k=>vkNumber(p[k])),percent(p.er)];
  })));
  root.append(element('h4','Эффективность по времени выхода'),
    element('p','Яркость показывает средний ER. Серые ячейки — посты без ER. Пустые — нет постов.'),
    heatmap(posts),element('p',hour ? 'Лучший час среди часов с двумя и более замерами — '+hour.label+':00 МСК, ER '+percent(hour.rate)+'.' :
      'Для сравнения нужны разные часы с двумя и более замерами и различающимся ER.'));
  for (const [label,groups] of [['Формат',formats],['Тема',topics]]) {
    if (groups.length) root.append(table([label,'Постов','С данными','Средний ER'],
      groups.map(b=>[b.label,b.count,b.measured,percent(b.rate)])));
  }
  if (!topics.length) root.append(element('p','Не удалось распознать темы по ключевым словам.'));
  const {positive=0,negative=0,mixed=0} = wall.tone;
  root.append(element('h4','Тон комментариев'));
  if (positive+negative+mixed) {
    root.append(element('p','Позитивных — '+positive+' · негативных — '+negative+' · без явной оценки — '+mixed+
      '. Локальный словарь учитывает слова и эмодзи, может не распознать иронию.'));
  } else root.append(element('p','Нет доступных комментариев для оценки.'));
  return {hour, negative:negative>positive && negative>=3};
}

function drawDashboard(report) {
  const warnings = [...report.alerts];
  if (vk.failed?.includes(groupId)) warnings.push('Последний фоновый замер не удался. Проверьте ключ группы.');
  vkNote('vkAlerts',warnings.join(' '));
  const projections = $('vkProjection');
  cards(projections,report.projections.map(p=>[p.days+' дн. · '+vkDate(p.date),vkNumber(p.estimate)]));
  projections.append(element('p',report.projections.length ?
    'Участники по медиане недельных изменений. Это сценарий при сохранении темпа.' :
    'Для прогноза числа участников на 7, 30 и 90 дней нужны соответственно 8, 22 и 50 ежедневных замеров подряд, включая сегодня.'));
  const fields = [['delta','Прирост'],['reach','Сумма охватов'],['subscribed','Вступления'],
    ['unsubscribed','Выходы'],['likes','Лайки'],['comments','Комментарии'],['copies','Репосты']];
  $('digests').replaceChildren(table(['Показатель','Сутки','7 дней'],fields.map(([key,label])=>
    [label,...report.digests.map(d=>key==='delta'?signed(d[key]):vkNumber(d[key]))])),
    element('p','Прирост по замерам до сегодня. Остальные показатели за полные дни до вчера включительно. Тире — не хватает данных.'));
  const best = drawWall(report.wall);
  drawManager(report);
  const topic = report.manager.topic;
  const format = report.manager.preferred;
  const plan = $('planBody');
  const active = report.manager.log.find(t=>t.status==='active');
  plan.replaceChildren(element('p',active ? 'Идёт проверка. '+active.advice : report.manager.advice));
  if (best.negative) plan.append(element('p','В выборке преобладают негативные сигналы. Проверьте жалобы и подготовьте ответы.'));
  if (report.digests[1].delta < 0) plan.append(element('p','Аудитория сократилась. Сопоставьте дни выходов со сменой тем и частотой постов.'));
  const focus = topic ? '«'+topic+'»' : 'главная тема сообщества';
  plan.append(element('p',(topic ? 'Фокус недели — '+focus+'. ' : 'Загрузите посты или анализ аудитории для выбора темы. ')+
    (best.hour ? 'Проверьте время '+best.hour.label+':00 МСК на новых постах.' : 'Сравните два времени выхода постов.')));
  const list = element('ol');
  const ideas = ['Опрос о трудностях аудитории', 'Разбор частого вопроса', 'Короткая инструкция',
    'История подписчика с его согласия', 'Проверка популярного мифа', 'Обсуждение с примерами', 'Итоги и голосование за следующую тему'];
  ideas.forEach((idea,i)=>{
    const day = new Date((dayNumber(report.today)+i+1)*86400000).toISOString().slice(0,10);
    list.append(element('li',vkDate(day)+' · '+idea+(format && i%2===0 ? ' · '+format : '')));
  });
  plan.append(list);
}

$('vkExcel').onclick = async () => {
  const id = groupId;
  try {
    const response = await fetch('/api/vk',{method:'POST', headers:{'Content-Type':'application/json'},
      body:JSON.stringify({action:'export',id})});
    if (!response.ok) throw new Error();
    const link = element('a');
    link.href = URL.createObjectURL(await response.blob());
    link.download = 'VK-'+id+'.xlsx';
    link.click();
    setTimeout(()=>URL.revokeObjectURL(link.href),3000);
  } catch { vkNote('vkError','Не удалось выгрузить Excel. Проверьте соединение с сервером.'); }
};
$('vkPrint').onclick = () => {
  if (!vkReport) return vkNote('vkError','Дождитесь загрузки отчёта.');
  // Print a separate, read-only snapshot. Never include forms, tokens or chat.
  const snapshot = element('article',null,'print-report');
  snapshot.append(element('h1',currentGroup().name+' · '+vkDate(vkReport.today)),
    element('p',metrics[$('vkMetric').value]+' · '+$('vkRange').value+' дн.'));
  for (const id of ['vkAlerts','vkMetrics','vkInsight','vkProjection','vkChart','vkSummary',
                    'digests','vkAudience','wallStats','planBody']) {
    if ($(id).hidden || !$(id).childElementCount && !$(id).textContent) continue;
    const clone = $(id).cloneNode(true);
    clone.removeAttribute('id');
    clone.querySelectorAll('input').forEach(node=>node.remove());
    if (id === 'vkChart') clone.className = 'printed-chart';
    if (id === 'wallStats') {
      const grid = clone.querySelector('.heat-grid');
      if (grid) {
        grid.previousElementSibling.textContent = 'Средний ER, % по часам (МСК)';
        grid.parentElement.previousElementSibling.remove();
        grid.querySelectorAll('button').forEach(cell => cell.replaceWith(element('small',cell.dataset.er)));
      }
    }
    if (id === 'planBody') snapshot.append(element('h3','План на неделю'));
    snapshot.append(clone);
  }
  document.body.append(snapshot);
  try { window.print(); } finally { snapshot.remove(); }
};

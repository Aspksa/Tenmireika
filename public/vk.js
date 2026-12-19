// The catalogue contains only display metadata. Credentials stay on the local server.
let groupId = null, vkReport, reportRequest = 0, bulkRunning = false, stopBulk = false;
const vkNumber = value => value == null ? '—' : value.toLocaleString('ru-RU', {maximumFractionDigits: 1});
const vkDate = day => day.split('-').reverse().join('.');
const currentGroup = () => vk.groups.find(group => group.id === groupId);
const metrics = {
  members:'Участники', reach:'Охват', reach_subscribers:'Охват подписчиков', mobile_reach:'Мобильный охват',
  visitors:'Посетители', views:'Просмотры', mobile_views:'Мобильные просмотры', likes:'Отметки «Нравится»',
  comments:'Комментарии', copies:'Репосты', hidden:'Скрытия', subscribed:'Вступления', unsubscribed:'Выходы'
};
function vkNote(id, text = '') {
  $(id).hidden = !text;
  $(id).textContent = text;
}
function vkList() {
  const filter = normalize($('vkSearch').value.trim());
  $('vkList').replaceChildren();
  $('vkCount').textContent = vk.groups.length + ' / ' + vk.limit;
  $('vkAdd').disabled = vk.groups.length >= vk.limit || saving;
  $('autoInfo').hidden = $('vkAll').hidden = $('autoLabel').hidden = $('vkSearch').hidden = !vk.groups.length;
  vk.groups.forEach((g, index) => {
    if (!normalize(g.name+' '+g.id).includes(filter)) return;
    const button = element('button');
    button.setAttribute('aria-pressed', String(groupId === g.id));
    const label = element('span', g.name);
    label.append(element('small', vkNumber(g.members) + ' · ID ' + g.id));
    button.title = g.name + ' · ID ' + g.id;
    button.append(element('span', index+1, 'vk-num'), label);
    button.onclick = () => {
      if (saving) return;
      groupId = g.id;
      renderVk();
    };
    $('vkList').append(button);
  });
  if (filter && !$('vkList').childElementCount) $('vkList').append(element('p','Группы не найдены'));
}

function editToken(editing) {
  const group = currentGroup();
  $('vkCredentials').hidden = !editing;
  $('vkGroup').hidden = editing;
  $('vkCancel').hidden = !vk.groups.length;
  $('vkKey').value = '';
  $('vkKey').placeholder = group ? 'Новый ключ этой группы' : 'Вставьте ключ сообщества';
  $('vkConnect').textContent = group ? 'Заменить ключ' : 'Подключить';
}

function renderVk(adding = false) {
  if (!adding && !currentGroup()) groupId = vk.groups[0]?.id ?? null;
  const group = currentGroup();
  $('vkShow').hidden = !vk.groups.length;
  $('vkName').textContent = group?.name || 'Добавить сообщество';
  $('vkStatus').textContent = group ? 'ID ' + group.id + (group.observed ? ' · Замер ' + vkDate(group.observed) : '') : 'Не подключено';
  $('memberCount').textContent = vkNumber(group?.members);
  $('unreadCount').textContent = $('vkGrowth').textContent = '—';
  $('wallKey').value = '';
  $('wallPanel').open = false;
  $('lunaHistory').open = $('plan').open = false;
  $('vkAlerts').hidden = true;
  $('compareGroups').hidden = !vk.groups.length;
  $('vkAuto').checked = !!vk.daily;
  drawStar();
  $('vkStatsKey').value = '';
  $('vkAdvanced').open = false;
  $('vkStorage').textContent = preferences.windows ? 'Windows зашифрует ключ для вашей учётной записи.' :
    'Ключ хранится на этом компьютере в файле без шифрования с доступом для владельца.';
  vkNote('vkFeedback');
  vkNote('vkError', vk.readError ? 'Не удалось прочитать файл ВК. Проверьте права и резервную копию.' : '');
  vkList();
  editToken(!group);
  $('vkReport').hidden = true;
  vkReport = null;
  if (group) {
    readReport(group.id);
    requestAnimationFrame(() => {
      const button = $('vkList').querySelector('[aria-pressed=true]');
      if (button) button.scrollIntoView({block:'nearest',inline:'nearest'});
    });
  }
  prefs.scrollTop = 0;
}

async function readReport(id) {
  const ticket = ++reportRequest;
  try {
    const report = await api('vk', {action:'report', id});
    if (ticket === reportRequest && id === groupId) {
      showReport(report, vkReport ? $('vkMetric').value : 'members');
    }
  } catch (error) {
    if (ticket === reportRequest && id === groupId) vkNote('vkError', error.message);
  }
}

async function vkAction(action, extra = {}) {
  if (saving) return;
  const data = {...extra, action, id: groupId};
  if (action === 'connect') data.key = $('vkKey').value.trim();
  if (action === 'wall') {
    data.userKey = $('wallKey').value.trim();
    $('wallKey').value = '';
  }
  if (action === 'statistics') {
    data.userKey = $('vkStatsKey').value.trim();
    $('vkStatsKey').value = '';
  }
  saving = true;
  vkNote('vkError');
  vkNote('vkFeedback','Выполняю запрос…');
  const controls = $('vkForm').querySelectorAll('button, input, select');
  controls.forEach(control => control.disabled = true);
  try {
    const result = await api('vk', data);
    if (action === 'unread') {
      $('unreadCount').textContent = vkNumber(result.unread);
    } else if (['statistics','audience','wall','lunaSave','lunaStart','lunaCancel'].includes(action)) {
      ++reportRequest;
      const preferred = ['reach','visitors','views','likes','subscribed'].find(key=>result.daily.some(row=>row[key]!=null));
      showReport(result, action === 'statistics' ? preferred : $('vkMetric').value);
      $('vkAdvanced').open = false;
      if (action === 'lunaSave') $('lunaDialog').close();
      if (action === 'audience') $('vkAudience').scrollIntoView({block:'nearest'});
      if (action === 'wall') {
        $('wallPanel').open = true;
        $('wallStats').scrollIntoView({block:'nearest'});
      }
    } else {
      result.flagged = vk.flagged?.filter(id => result.groups.some(g=>g.id === id));
      vk = result;
      groupId = result.group?.id ?? null;
      $('groupQuery').value = '';
      $('vkSearch').value = '';
      renderVk();
    }
    vkNote('vkFeedback', {
      connect:'Группа подключена', disconnect:'Группа и её история удалены', refresh:'Замер сохранён',
      lunaSave:'Память обновлена', lunaStart:'Проверка началась', lunaCancel:'Проверка отменена',
      wall:'Публикации загружены', statistics:'Статистика загружена', audience:'Анализ завершён', unread:'Счётчик обновлён'
    }[action]);
  } catch (error) {
    vkNote('vkFeedback');
    if (action === 'lunaSave') $('lunaError').textContent = error.message;
    else vkNote('vkError', error.message);
  } finally {
    saving = false;
    controls.forEach(control => control.disabled = false);
    $('vkAdd').disabled = vk.groups.length >= vk.limit;
  }
}

function showReport(report, preferred = 'members') {
  vkReport = report;
  const flagged = new Set(vk.flagged);
  if (report.alerts.length) flagged.add(groupId);
  else flagged.delete(groupId);
  vk.flagged = [...flagged];
  $('vkReport').hidden = false;
  const keys = Object.keys(metrics).filter(key => key === 'members' || report.daily.some(day => day[key] != null));
  $('vkMetric').replaceChildren(...keys.map(k => new Option(metrics[k], k)));
  $('vkMetric').value = keys.includes(preferred) ? preferred : keys[0];
  drawReport();
  drawAudience(report.samples);
  drawDashboard(report);
}

const dayNumber = day => Date.parse(day)/86400000;
// Member counts include today. VK statistics cover the preceding complete days.
function reportRows({daily,today}, period) {
  const rows = [];
  for (const day of daily) {
    const age = dayNumber(today)-dayNumber(day.day);
    if (!Number.isInteger(age) || age < 0 || age > period) continue;
    const row = {day:day.day};
    for (const key of Object.keys(metrics)) {
      if (Number.isFinite(day[key]) && (key === 'members' ? age < period : age > 0)) row[key] = day[key];
    }
    if (Object.keys(row).length > 1) rows.push(row);
  }
  return rows;
}

$('askVk').onclick = () => {
  if (!vkReport || !currentGroup() || saving || busy) return;
  if (!cloudModel) {
    showPanel('cloud');
    return;
  }
  if (!$('attachment').hidden) {
    $('askVkHint').textContent = 'В чате уже есть вложение. Сначала отправьте или уберите его.';
    return;
  }
  const period = Number($('vkRange').value);
  const rows = reportRows(vkReport,period);
  if (!rows.length) {
    $('askVkHint').textContent = 'За этот период данных нет. Выберите другой период или обновите статистику.';
    return;
  }
  const metric = $('vkMetric').value;
  const keys = [metric,...Object.keys(metrics).filter(key=>key!==metric && rows.some(row=>row[key]!=null))];
  const label = 'ВК · '+period+' дн. · отчёт на '+vkDate(vkReport.today);
  const explanation = 'Участники на дату замера, остальные показатели за полные дни. Прочерк означает отсутствие данных.';
  const grid = [['Дата',...keys.map(key=>metrics[key])],
    ...rows.map(row=>[row.day,...keys.map(key=>row[key] ?? '—')])];
  const content = [explanation,...grid.map(row=>row.join(' | '))].join('\n');
  attachment = {kind:'vk', name:currentGroup().name+' · '+label, label, content, explanation, grid};
  $('attachment').hidden = false;
  updateAttachment();
  if (!query.value.trim()) {
    query.value = 'Как менялся показатель «'+metrics[metric]+'»? Приведи цифры и предложи, что проверить.';
    query.oninput();
  }
  prefs.close();
  choose(vkSection);
  showChat();
  notice('Проверьте вопрос. Перед отправкой откроется таблица данных.');
};

function drawReport() {
  if (!vkReport) return;
  const {today, models} = vkReport;
  const period = Number($('vkRange').value);
  const metric = $('vkMetric').value;
  const rows = reportRows(vkReport,period);
  $('askVk').querySelector('span').textContent = cloudModel ? 'Обсудить статистику с ИИ' : 'Настроить Cloud.ru для обсуждения';
  $('askVkHint').textContent = 'В чат можно добавить показатели за '+period+' дн. без ключей и названия группы.';
  const counts = rows.filter(row => row.members != null);
  const delta = counts.length > 1 ? counts.at(-1).members - counts[0].members : null;
  $('vkGrowth').textContent = (delta > 0 ? '+' : '') + vkNumber(delta);
  $('vkGrowth').className = delta > 0 ? 'gain' : delta < 0 ? 'loss' : '';
  $('vkGrowth').title = delta == null ? 'Нужны два замера за разные дни' :
    vkDate(counts[0].day) + ' – ' + vkDate(counts.at(-1).day);
  const series = metric === 'members' ? counts : rows.filter(row => row[metric] != null);
  drawSeries(series, metric);
  drawCalendar(series, metric, today, period);
  const summary = $('vkSummary');
  summary.replaceChildren();
  const card = (label, value) => {
    const box = element('div', label);
    box.append(element('strong',value));
    summary.append(box);
  };
  if (series.length) {
    const values = series.map(row => row[metric]);
    card('В среднем за день', vkNumber(values.reduce((a,b) => a+b,0)/values.length));
    card('Максимум', vkNumber(Math.max(...values)));
    card('Дней с данными', vkNumber(values.length));
  }
  const total = (list, key) => list.reduce((sum,row) => sum + row[key],0);
  const activityNow = rows.filter(row => row.views != null && row.visitors != null);
  const visits = total(activityNow, 'visitors');
  if (visits) card('Просмотров на посетителя', vkNumber(total(activityNow,'views')/visits));
  for (const [part,label] of [['reach_subscribers','Подписчики в охвате'], ['mobile_reach','Мобильный охват']]) {
    const pairs = rows.filter(row=>row.reach!=null && row[part]!=null);
    if (total(pairs,'reach')) card(label, vkNumber(100*total(pairs,part)/total(pairs,'reach'))+'%');
  }
  const engagement = rows.filter(r => ['likes','comments','copies','reach'].every(k => r[k]!=null));
  const reach = total(engagement,'reach');
  if (reach) {
    const actions = ['likes','comments','copies'].reduce((sum,k) => sum+total(engagement,k),0);
    card('Реакций на 100 охвата', vkNumber(actions*100/reach));
    card('Всего реакций', vkNumber(actions));
    card('Дней с реакциями и охватом', vkNumber(engagement.length));
  }
  const activity = rows.filter(r => r.subscribed != null && r.unsubscribed != null);
  if (activity.length) {
    const incoming = total(activity,'subscribed'), outgoing = total(activity,'unsubscribed');
    card('Вступления',vkNumber(incoming));
    card('Выходы',vkNumber(outgoing));
    card('Баланс',vkNumber(incoming-outgoing));
  }
  const insight = $('vkInsight');
  insight.replaceChildren();
  if (series.length >= 2) {
    const first = series[0], last = series.at(-1);
    const change = last[metric] - first[metric];
    const relative = first[metric] ? ' (' + vkNumber(100*change/first[metric]) + '%)' : '';
    insight.append(element('div', metrics[metric]+' с '+vkDate(first.day)+' по '+vkDate(last.day)+
      ' — '+(change > 0 ? '+' : '') + vkNumber(change) + relative + '.'));
  }
  const week = series.slice(-14);
  if (week.length === 14 && dayNumber(week.at(-1).day)-dayNumber(week[0].day) === 13) {
    const prior = total(week.slice(0,7),metric);
    const latest = total(week.slice(7),metric);
    if (prior) {
      const shift = (latest-prior)*100/prior;
      insight.append(element('p','Среднее за последние 7 дней с данными ' +
        (shift ? (shift > 0 ? 'выше' : 'ниже')+' предыдущей недели на '+vkNumber(Math.abs(shift))+'%.' : 'не изменилось.')));
    }
  }
  const forecast = models[metric];
  if (forecast && series.length) {
    const best = forecast.weights.indexOf(Math.max(...forecast.weights));
    const method = ['последний замер', 'среднее за три дня', 'трёхдневный тренд'][best];
    const target = dayNumber(forecast.date) < dayNumber(today) ? 'Последний прогноз' : 'Прогноз';
    insight.append(element('div', target+' на '+vkDate(forecast.date)+' — '+vkNumber(forecast.estimate)+'.'));
    insight.append(element('p','Проверок за всю историю — '+forecast.checks+
      '. Средняя абсолютная ошибка — '+vkNumber(forecast.mae)+
      '. Наибольший вес у метода «'+method+'» ('+vkNumber(forecast.weights[best]*100)+'%).'));
  } else {
    insight.append(element('p',['members','reach','visitors'].includes(metric)
      ? 'Луна начнёт прогнозировать после пяти последовательных дней с данными. Обновляйте замеры или загрузите статистику ВК.'
      : 'Прогноз доступен для участников, охвата и посетителей.'));
  }
}

function drawSeries(series, key) {
  const root = $('vkChart');
  root.replaceChildren();
  if (series.length < 2) {
    root.append(element('p', 'Для графика нужны замеры за два разных дня.'));
    return;
  }
  const svg = document.createElementNS('http://www.w3.org/2000/svg','svg');
  svg.setAttribute('viewBox','0 0 500 110');
  svg.setAttribute('preserveAspectRatio','none');
  svg.setAttribute('aria-label',metrics[key]+' по дням');
  const values = series.map(d => d[key]);
  const low = Math.min(...values), spread = Math.max(...values)-low;
  const start = dayNumber(series[0].day), span = dayNumber(series.at(-1).day)-start;
  function shape(tag, attrs) {
    const node = document.createElementNS(svg.namespaceURI,tag);
    for (const [k,v] of Object.entries(attrs)) node.setAttribute(k,v);
    svg.append(node);
    return node;
  }
  for (const y of [5,55,105]) shape('path',{d:'M0 '+y+' H500',stroke:'#27384b','stroke-dasharray':'4 4'});
  let prev;
  for (const row of series) {
    const x = 4+492*(dayNumber(row.day)-start)/span;
    const y = spread ? 105-100*(row[key]-low)/spread : 55;
    if (prev) shape('line',{x1:prev.x,y1:prev.y,x2:x,y2:y,stroke:'#67eccf','stroke-width':2,
      'stroke-dasharray': dayNumber(row.day)-prev.day>1 ? '3 5' : 'none'});
    const dot = shape('circle',{cx:x,cy:y,r:series.length > 35 ? 2 : 3.5, fill:'#71ffda'});
    const title = document.createElementNS(svg.namespaceURI,'title');
    title.textContent = vkDate(row.day)+' · '+vkNumber(row[key]);
    dot.append(title);
    prev = {x,y,day:dayNumber(row.day)};
  }
  const axis = element('small');
  for (const row of [series[0], series.at(-1)]) axis.append(element('span', vkDate(row.day)+' · '+vkNumber(row[key])));
  root.append(svg,axis);
  inspectChart(root, svg, series, key);
}

function drawAudience(samples) {
  const root = $('vkBreakdown');
  root.replaceChildren();
  const data = samples.at(-1);
  if (!data) {
    root.append(element('p','Нажмите «Анализ подписчиков», чтобы получить сводку по открытым профилям.'));
    return;
  }
  root.append(element('p',vkDate(data.day)+' · В выборке '+vkNumber(data.requested)+
    ', открытых анкет '+vkNumber(data.sample)+', с интересами '+vkNumber(data.filled)+
    ', с распознанными темами '+vkNumber(data.matched)+', с городом '+vkNumber(data.located)+'.'));
  for (const [field, title, denominator] of [['topics','Интересы','filled'],['cities','Города','located']]) {
    const section = element('div');
    section.append(element('b',title));
    if (!data[field].length) section.append(element('p','Нет категорий с пятью и более участниками.'));
    for (const item of data[field]) {
      const row = element('div',null,'vk-line');
      const pct = 100*item.count/data[denominator];
      row.append(element('span',item.name),element('span',item.count+' · '+vkNumber(pct)+'%'));
      const bar = element('progress');
      bar.max = 100;
      bar.value = pct;
      bar.setAttribute('aria-label',item.name);
      section.append(row,bar);
    }
    root.append(section);
  }
  drawDemographics(root, data);
  const top = data.topics[0];
  if (top) {
    const prev = samples[0];
    const earlier = samples.length > 1 && prev.topics.find(i=>i.name === top.name);
    const diff = earlier ? 100*(top.count/data.filled - earlier.count/prev.filled) : null;
    root.append(element('p','Ведущая тема выборки — «'+top.name+'».'+
      (earlier ? ' Изменение доли с '+vkDate(prev.day)+' — '+vkNumber(diff)+' п. п.' : '')+
      ' Сравните реакцию на публикацию по этой теме с обычным уровнем.'));
  }
}

async function collectGroups() {
  if (bulkRunning || saving || !serverMode) return;
  const ids = vk.groups.map(g => g.id);
  if (!ids.length) return;
  bulkRunning = true;
  stopBulk = false;
  $('vkAll').textContent = 'Остановить';
  const failed = [];
  let completed = 0;
  for (const id of ids) {
    if (stopBulk) break;
    const group = vk.groups.find(g=>g.id === id);
    if (!group) continue;
    vkNote('vkProgress','Замер '+(completed+1)+' из '+ids.length+' · '+group.name);
    try {
      const result = await api('vk',{action:'refresh',id});
      const index = vk.groups.findIndex(g=>g.id === id);
      if (index >= 0) vk.groups[index] = result.groups.find(g=>g.id === id);
      if (id === groupId && currentGroup()) {
        $('memberCount').textContent = vkNumber(currentGroup().members);
        $('vkName').textContent = currentGroup().name;
        $('vkStatus').textContent = 'ID '+id+' · '+(currentGroup().observed ? 'Замер '+vkDate(currentGroup().observed) : 'Нет данных');
        readReport(id);
      }
      vkList();
      renderGroups();
    } catch {
      failed.push(group.name);
    }
    completed++;
    if (completed < ids.length) await new Promise(resolve=>setTimeout(resolve,450));
  }
  bulkRunning = false;
  $('vkAll').textContent = 'Обновить все';
  vkNote('vkProgress','Обновлено '+(completed-failed.length)+' из '+ids.length+'.'+
    (failed.length ? ' Ошибки — '+failed.join(', ') : ''));
}
$('vkAuto').onchange = async () => {
  const box = $('vkAuto');
  box.disabled = true;
  try {
    const result = await api('vk', {action:'schedule', enabled:box.checked});
    vk.daily = result.daily;
    vkNote('vkProgress',vk.daily ? 'Ежедневный сбор включён на сервере' : 'Сбор отключён');
  } catch (error) {
    box.checked = !!vk.daily;
    vkNote('vkError', error.message);
  } finally {
    box.disabled = false;
  }
};
$('vkAll').onclick = () => {
  if (bulkRunning) stopBulk = true;
  else collectGroups();
};
$('vkSearch').oninput = vkList;
$('vkMetric').onchange = $('vkRange').onchange = drawReport;
$('vkAdd').onclick = () => {
  groupId = null;
  renderVk(true);
  $('vkKey').focus();
};
$('vkReplace').onclick = () => {
  editToken(true);
  $('vkKey').focus();
};
$('vkCancel').onclick = () => renderVk();
$('vkCredentials').onsubmit = event => {
  event.preventDefault();
  vkAction('connect');
};
$('vkStatsForm').onsubmit = event => {
  event.preventDefault();
  vkAction('statistics');
};
$('vkRefresh').onclick = () => vkAction('refresh');
$('vkUnread').onclick = () => vkAction('unread');
$('vkSample').onclick = () => vkAction('audience');
$('vkDisconnect').onclick = () => {
  if (confirm('Удалить подключение «'+currentGroup().name+'» и историю аналитики этой группы?')) vkAction('disconnect');
};
function showGroups() {
  if (prefs.open) {
    $('groupQuery').value = '';
    prefs.close();
  }
  showSidebar('vkPanel');
}
$('vkOrbit').onclick = $('vkShow').onclick = $('groupTab').onclick = showGroups;
$('manageGroups').onclick = () => openSettings('vk');
$('addGroup').onclick = () => {
  groupId = null;
  openSettings('vk', true);
};
$('groupQuery').oninput = renderGroups;

function renderGroups() {
  const count = vk.groups.length;
  const filter = normalize($('groupQuery').value.trim());
  const grid = $('groupGrid'), rows = $('groupRows');
  const matches = vk.groups.filter(g => normalize(g.name+' '+g.id).includes(filter));
  const summary = filter ? 'Найдено групп — '+matches.length :
    count ? 'Выберите группу для анализа' : 'До 100 сообществ';
  const alerts = new Set([...(vk.flagged || []), ...(vk.failed || [])]);
  $('groupAlerts').hidden = !alerts.size;
  $('groupAlerts').textContent = 'Предупреждения · ' + alerts.size + ' →';
  $('groupAlerts').onclick = () => {
    groupId = [...alerts][0];
    openSettings('vk');
  };
  $('groupCapacity').textContent = count+' / '+vk.limit;
  $('groupFilter').hidden = !count;
  $('addGroup').hidden = count >= vk.limit;
  $('groupEmpty').hidden = !!count;
  $('groupHint').hidden = !count;
  grid.hidden = !count;
  $('groupHint').textContent = summary;
  grid.replaceChildren();
  rows.replaceChildren();
  if (matches.length) {
    const heading = element('div',null,'vk-line');
    heading.append(element('span','Группа'),element('span','Участники'));
    rows.append(heading);
  }
  for (const group of matches) {
    const title = group.name+' · ID '+group.id+' · Участники '+vkNumber(group.members);
    const initials = group.name.split(/\s+/).slice(0,2).map(word=>Array.from(word)[0]).join('').toUpperCase();
    const dot = element('button', group.name.match(/\b\d{1,3}$/)?.[0] || initials || 'ВК');
    dot.onfocus = dot.onpointerenter = () => $('groupHint').textContent = title;
    dot.onblur = dot.onpointerleave = () => $('groupHint').textContent = summary;
    const row = element('button');
    const label = element('span',group.name);
    label.append(element('small',(alerts.has(group.id) ? '⚠ ' : '')+'ID '+group.id));
    row.append(label,element('span',vkNumber(group.members)));
    for (const button of [dot,row]) {
      button.title = title;
      button.setAttribute('aria-label',title);
      button.setAttribute('aria-current',String(group.id === groupId));
      button.onclick = () => {
        groupId = group.id;
        openSettings('vk');
      };
    }
    grid.append(dot);
    rows.append(row);
  }
  if (count && !filter) {
    const slots = Math.min(vk.limit,Math.max(28,count));
    for (let i=count; i<slots; i++) grid.append(element('span'));
  }
  if (filter && !matches.length) rows.append(element('p','Группы не найдены'));
}

prefs.addEventListener('close', () => {
  renderGroups();
  if (!$('communities').hidden) {
    $('groupGrid').querySelector('[aria-current=true]')?.scrollIntoView({block:'nearest'});
  }
});
initializeChat();
async function syncDaily() {
  if (!serverMode || !(vk.daily || vk.autopilot) || $('lab').open || document.hidden || saving || bulkRunning || $('vkAuto').disabled) return;
  try {
    const next = await api('vk', {action:'state'});
    if (saving || bulkRunning || $('lab').open || $('vkAuto').disabled) return;
    const previous = currentGroup();
    const statusChanged = vk.failed?.includes(groupId) !== next.failed?.includes(groupId);
    vk = next;
    renderGroups();
    if (prefs.open && !$('vkForm').hidden) {
      vkList();
      if (previous && currentGroup() && (statusChanged || previous.members !== currentGroup().members || previous.observed !== currentGroup().observed)) {
        $('memberCount').textContent = vkNumber(currentGroup().members);
        $('vkStatus').textContent = 'ID ' + groupId + (currentGroup().observed ? ' · Замер ' + vkDate(currentGroup().observed) : '');
        readReport(groupId);
      }
    }
  } catch (error) { vkNote('vkProgress', error.message); }
}
document.addEventListener('visibilitychange', syncDaily);
setInterval(syncDaily, 60000);

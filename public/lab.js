const lab = $('lab');
const taskLabels = {
  members:'Число участников',wall:'Публикации',stats:'Статистика',audience:'Аудитория',
  analyze:'Анализ', train:'Обучение', tests:'Гипотезы', strategy:'Стратегия',
  review:'Сравнение моделей',manual:'Ручное обучение'
};
const modelNames = {members:'Участники', reach:'Охват', views:'Просмотры', engagement:'Реакции на 100 охвата', unsubscribed:'Выходы'};
const traits = {format:'Формат',length:'Длина текста',headline:'Первая строка',emoji:'Эмодзи',hashtags:'Хештеги',slot:'Час выхода · МСК',weekday:'День выхода'};
const labTime = stamp => stamp ? new Date(stamp*1000).toLocaleString('ru-RU',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'}) : '—';
let labState, labId, labView='strategy', labMetric='members', labTicket=0, labBusy=false;
const labRoot = $('labMain');
function labBlock(title,desc='') {
  const block = element('section',null,'lab-block');
  block.append(element('h3',title));
  if (desc) block.append(element('p',desc));
  labRoot.append(block);
  return block;
}
function labList(root,items) {
  const list = element('ol');
  for (const text of items) list.append(element('li',text));
  root.append(list);
}
function showStrategy(run) {
  labList(labBlock('Сегодня'),run.plan.today);
  labBlock('На неделю',run.plan.week);
  labList(labBlock('На месяц'),run.plan.month);
  const history = labBlock('История обучения','Высота столбца — число последовательных дней с замерами участников, максимум 30. Последний расчёт за каждую дату.');
  const chart = element('div',null,'lab-bars');
  const label = element('output');
  for (const point of labState.history) {
    const button = element('button');
    button.title = button.ariaLabel = vkDate(point.day)+' · дней подряд '+point.points+' · постов '+point.count;
    button.style.height = (4+point.points*2)+'px';
    button.onclick = button.onfocus = button.onpointerenter = () => label.textContent = button.title;
    chart.append(button);
  }
  label.textContent = chart.lastElementChild?.title || '';
  history.append(chart,label);
  const peer = run.peers;
  const shared = labBlock('Опыт похожих групп','Совпадают размерная категория и хотя бы одна тема публикаций. Похожих групп — '+peer.similar+'.');
  for (const f of peer.formats) shared.append(element('p','«'+f.name+'» лидирует по медиане ER в группах ('+f.count+').'));
  if (!peer.formats.length) shared.append(element('p','Общий лидер по форматам пока не выявлен.'));
}
function showModels(run) {
  const box = labBlock('Прогноз по показателю');
  const select = element('select');
  select.ariaLabel = 'Показатель прогноза';
  for (const [k,v] of Object.entries(modelNames)) select.append(new Option(v,k));
  select.value = labMetric;
  const body = element('div');
  box.append(select,body);
  select.onchange = () => {
    labMetric = select.value;
    const m = run.models[labMetric];
    body.replaceChildren(element('p','На '+vkDate(m.end)+' дней с данными подряд — '+m.series+
      (m.drift==null ? '.' : '. Изменение за неделю к предыдущей — '+signed(m.drift)+'%.')));
    if (m.forecasts.length) {
      body.append(table(['Дней','Дата','Нижний','Базовый','Верхний','Ошибка','Метод'],
        m.forecasts.map(p=>[p.days,vkDate(p.target),vkNumber(p.low),vkNumber(p.estimate),vkNumber(p.high),
          vkNumber(p.mae),p.method+(p.rollback?' · откат':'')])));
      body.append(element('p','Ошибка — среднее абсолютное отклонение на прошлых датах. Границы — сценарии по ошибкам модели. Это не гарантия и не доверительный интервал.'));
      const details = element('details');
      details.append(element('summary','Сравнение ошибок моделей'),
        table(['Дней','Проверок','Последнее','Среднее','Цикл','Тренд','Смесь','Прошлая'],
          m.forecasts.map(p=>[p.days,p.checks,...Array.from({length:6},(_,i)=>vkNumber(p.scores[i]))])));
      body.append(details);
    }
    const missing = [1,3,7,14,30,90,365].filter(n=>!m.forecasts.some(f=>f.days===n));
    if (missing.length) body.append(element('p','Горизонт → минимум дней без пропусков. '+missing.map(n=>n+' → '+Math.max(28,2*n+26)).join(' · ')));
  };
  select.onchange();
  const checks = labBlock('Последние проверки по срокам прогноза');
  if (run.checked.length) checks.append(table(['Показатель','Дней','Дата','Прогноз','Факт','Ошибка'],run.checked.map(c=>
    [modelNames[c.metric],c.days,vkDate(c.target),vkNumber(c.predicted),vkNumber(c.actual),vkNumber(c.error)])));
  else checks.append(element('p','Проверка появится после сохранения модели и получения следующего фактического значения.'));
  const changes = labBlock('Решения Луны','Выбирается метод с наименьшей ошибкой. Если сохранённая версия точнее, Луна возвращает её веса.');
  for (const c of run.changes) changes.append(element('p',modelNames[c.metric]+' · '+c.days+' дн. · '+c.old+' → '+c.method+(c.rollback?' · откат':'')));
  if (!run.changes.length) changes.append(element('p','Смены метода при последнем расчёте нет.'));
}
function showContent(run) {
  if (run.measurements) {
    const {counts,recent} = run.measurements;
    const ages = [1,6,24,72];
    const block = labBlock('Первые трое суток','Замеры в течение 30 минут после срока; более полный замер может заменить первый. '+
      'Число замеров за год по возрасту поста — '+ages.map(h=>h+' ч · '+counts[h]).join(', ')+'.');
    if (recent.length) {
      block.append(element('p','Последние отслеживаемые посты. В ячейках — просмотры и фактический возраст в минутах. '+
        'В конце — реакции на 100 подписчиков и на 100 охваченных через сутки. Прочерк означает отсутствие данных.'));
      block.append(table(['Пост',...ages.map(h=>h+' ч'),'ER, %','На 100 охвата'],recent.map(post=>{
        const daily = post.points[24];
        return ['№ '+post.id,...ages.map(h=>{
          const point = post.points[h];
          return point ? vkNumber(point.views)+' · '+point.age+' мин' : '—';
        }),vkNumber(daily?.er),vkNumber(daily?.perReach)];
      })));
      const daily = recent.filter(post=>post.points[24]);
      if (daily.length) {
        const reach = labBlock('Первые 24 часа · охват','Охват по данным ВК. «Нет данных» не означает ноль. '+
          'Вирусный охват не показывает отдельно попадания в рекомендации.');
        const value = n=>n==null ? 'Нет данных' : vkNumber(n);
        reach.append(table(['Пост','Всего','Подписчики','Вирусный','Рекламный'],daily.map(post=>{
          const p = post.points[24];
          return ['№ '+post.id,...[p.reach,p.reach_subscribers,p.reach_viral,p.reach_ads].map(value)];
        })));
      }
    } else block.append(element('p','Первые замеры появятся после загрузки свежих публикаций.'));
  }
  const f = run.features;
  const box = labBlock('Что работает в публикациях','За 365 полных дней · '+f.measured+' постов с ER из '+f.count+
    '. Используется последний снимок каждого поста. Показаны категории от двух постов.');
  const rows = [];
  for (const [key,items] of Object.entries(f.features)) {
    for (const r of items) rows.push([traits[key],r.label,r.count,percent(r.er)]);
  }
  for (const t of f.topics) rows.push(['Тема',t.label,t.count,percent(t.er)]);
  if (rows.length) box.append(table(['Признак','Категория','Постов','Медиана ER'],rows));
  else box.append(element('p','Загрузите посты в разделе «Публикации» или подключите ключ к автопилоту.'));
  if (f.fatigue.length) box.append(element('p','Снижение ER более чем на 30% у трёх последних постов против трёх предыдущих по теме — '+f.fatigue.join(', ')+'. Проверьте возраст записей.'));
  if (run.wallDay) box.append(element('p','Последняя загрузка стены — '+vkDate(run.wallDay)+'.'));
  const rates = labBlock('Шанс превысить прежний ER','Оценка по второй половине выборки относительно медианы первой. Для формата нужно от 8 наблюдений во второй половине.');
  if (run.rates.length) rates.append(table(['Формат','Порог','Выше','Оценка','95% интервал'],run.rates.map(r=>
    [r.format,percent(r.threshold),r.wins+' / '+r.count,r.rate+'%',r.low+'–'+r.high+'%'])));
  else rates.append(element('p','Выборка пока мала.'));
  const a = run.audience;
  const audience = labBlock('Аудитория и реакция',a.day ? 'Открытые анкеты — '+a.sample+' из '+a.requested+' · '+vkDate(a.day)+'. Подробные сегменты в отчёте группы.' : 'Запустите анализ подписчиков.');
  if (a.day) audience.append(element('p','Заполнили интересы или другие тематические поля — '+a.filled+
    (a.blocked ? '. Заблокированы ВК — '+a.blocked+' из '+a.requested : '')+'.'));
  if (a.changes?.length) audience.append(table(['Общий интерес','Изменение с '+vkDate(a.since)],a.changes.map(c=>[c.name,signed(c.delta)+' п. п.'])));
  const tone = run.tone;
  if (Object.keys(tone).length) audience.append(element('p','Комментарии · позитивных '+(tone.positive||0)+', негативных '+(tone.negative||0)+', без оценки '+(tone.mixed||0)+'.'));
}
function showExperiments(run) {
  labBlock('Проверка гипотез','Пары постов одной темы, формата и времени суток в пределах 30 дней. '+
    (run.organicOnly ? 'Сравниваем ER в возрасте от 24 до 24,5 часа. Только посты, у которых рекламный охват явно равен нулю.' :
      run.measurements ? 'Архивный расчёт: рекламный охват не учитывался.' : 'Архивный расчёт без учёта возраста.')+
    ' Без случайного распределения нельзя доказать причинность.');
  for (const t of run.tests) {
    const box = labBlock(traits[t.feature]+' и вовлечённость',
      'A — признак отсутствует. B — присутствует. Сравните две версии материала, оставив остальные условия одинаковыми.');
    if (t.change) box.append(element('strong',t.change));
    const progress = element('progress');
    progress.max = t.needed;
    progress.value = t.pairs;
    progress.ariaLabel = traits[t.feature];
    box.append(progress,element('p','Пар с разным ER — '+t.pairs+' из '+t.needed+'. Побед B — '+t.wins+
      (t.p==null ? '.' : ' · p = '+t.p+'.')),element('strong',t.signal ? 'Наблюдаемая связь в пользу '+(t.wins>t.pairs/2?'B':'A') :
      t.pairs<t.needed ? 'Идёт накопление данных' : 'Убедительного различия нет'));
  }
  labBlock('Как читать результат','Двусторонний критерий знаков. Для двух гипотез применяется порог 0,025. Объём выборки рассчитан для вероятности победы 70% и мощности 80%. Повторные обзоры одних данных остаются разведочным анализом.');
}
function showSystem() {
  const s = labState;
  const freshness = labBlock('Свежесть данных','Дата покрытия и время последнего успешного сбора. Пропуски не считаются нулями.');
  freshness.append(table(['Источник','Обновлено','Данные по','Состояние'],['members','wall','stats'].map(kind=>{
    const src = s.sources[kind];
    const notes = [];
    if (s.enabled && !s.key && kind!=='members') notes.push('Нужен ключ');
    if (src?.failed) notes.push('Ошибка сбора');
    if (!src?.stamp) notes.push('Нет замеров');
    else if (Date.now()/1000-src.stamp>7200) notes.push('Старше 2 часов');
    if (src?.partial) notes.push('Частичные данные');
    if (src?.missing) notes.push(kind==='wall' ? 'Вне выборки постов — '+src.missing : 'Пропущено дней из 7 — '+src.missing);
    return [taskLabels[kind],labTime(src?.stamp),src?.covered ? vkDate(src.covered) : '—',notes.join(' · ') || 'Получены'];
  })));
  const health = labBlock('Сервер','Процесс Python · CPU '+vkNumber(s.cpu)+'% · память '+vkNumber(s.memory)+' МБ · база '+vkNumber(s.dbSize/1048576)+' МБ. Последняя проверенная резервная копия — '+labTime(s.backup)+'.');
  if (s.latest) health.append(table(['Источник','Пропуски за 30 дней'],s.latest.gaps.map(g=>[modelNames[g.key],g.missing])));
  const schedule = labBlock('Расписание','После ошибок сервер повторяет запрос с увеличенной задержкой. Задания выполняются по очереди.');
  if (s.enabled) schedule.append(table(['Задание','Следующий запуск','Ошибок подряд'],s.jobs.map(j=>
    [taskLabels[j.kind], !s.key && ['stats','wall'].includes(j.kind) ? 'Нужен ключ' : j.due*1000<=Date.now() ? 'В очереди' : labTime(j.due),j.retries])));
  else schedule.append(element('p','Автопилот выключен.'));
  const events = labBlock('Журнал');
  if (s.events.length) events.append(table(['Время','Задание','Результат'],s.events.map(e=>
    [labTime(e.stamp),taskLabels[e.kind],(e.status==='ok'?'Готово':'Ошибка')+' '+e.detail])));
  else events.append(element('p','Заданий пока не было.'));
}
function showLabView() {
  labRoot.replaceChildren();
  for (const tab of $('labTabs').children) tab.setAttribute('aria-pressed',String(tab.dataset.view===labView));
  if (labView==='system') return showSystem();
  if (!labState.latest) {
    labBlock('Первый расчёт','Нажмите «Обучить сейчас» для анализа сохранённых данных. Автопилот дополнительно обновляет счётчики и аудиторию по расписанию. Публикации и статистика требуют пользовательского ключа.');
    return;
  }
  ({strategy:showStrategy,models:showModels,content:showContent,experiments:showExperiments})[labView](labState.latest);
}
for (const tab of $('labTabs').children) tab.onclick = () => {
  labView = tab.dataset.view;
  showLabView();
};
function renderLab(s) {
  const prior = labState;
  labState = s;
  vk.autopilot = s.active;
  $('labBody').hidden = false;
  const running = s.current?.id===labId;
  $('labState').textContent = running ? taskLabels[s.current.kind] : s.queued ? 'Расчёт в очереди' :
    s.enabled ? 'Автопилот включён' : 'Ручной режим';
  const next = s.jobs.find(j=>s.key || !['wall','stats'].includes(j.kind));
  $('labWhen').textContent = 'Расчёт · '+labTime(s.latest?.stamp)+(s.enabled && next ?
    '   /   Далее · '+(next.due*1000<=Date.now()?'в очереди':labTime(next.due)) : '');
  $('labSwitch').textContent = s.enabled?'Остановить':'Включить автопилот';
  $('labSwitch').className = s.enabled?'stop':'';
  $('labRun').disabled = s.queued || running;
  $('labKeyForm').hidden = !s.enabled;
  $('labAccessTitle').textContent = s.key?'Ключ подключён до остановки сервера':s.enabled?'Подключить стену и статистику':'Какие данные собираются';
  $('labRevoke').hidden = !s.key;
  const run = s.latest;
  cards($('labMetrics'),[['Обучено групп',s.groups],['Постов группы',run?.features.count ?? '—'],
    ['Гипотез со связью',run ? run.tests.filter(t=>t.signal).length+' / '+run.tests.length:'—'],
    ['Улучшений при проверке',run?.measurements && run.trialCount ? run.wins+' / '+run.trialCount : '—']]);
  if (!prior || prior.latest?.stamp!==run?.stamp || labView==='system') showLabView();
  const failed = s.events.find((e,i)=>e.status==='error' &&
    (e.kind==='manual' || (s.enabled && (s.key || !['wall','stats'].includes(e.kind)))) &&
    !s.events.slice(0,i).some(a=>a.kind===e.kind));
  vkNote('labError',s.error || (failed ? taskLabels[failed.kind]+' · '+failed.detail : ''));
  updateOrbit(s);
}
async function labRequest(action, data={}) {
  if (!lab.open || (labBusy && (action==='labStatus' || labBusy!=='labStatus'))) return;
  const ticket = ++labTicket;
  labBusy = action;
  try {
    const result = await api('vk',{action,id:labId,...data});
    if (lab.open && ticket===labTicket) renderLab(result);
  } catch (error) {
    if (ticket===labTicket) vkNote('labError',error.message);
  } finally { if (ticket===labTicket) labBusy=false; }
}
$('openLab').onclick = () => {
  labId = groupId;
  labState = null;
  labView = 'strategy';
  $('labName').textContent = currentGroup().name;
  $('labBody').hidden = true;
  $('labAccess').open = false;
  vkNote('labError','');
  lab.showModal();
  labRequest('labStatus');
};
$('labClose').onclick = () => lab.close();
lab.onclose = () => {
  ++labTicket;
  labBusy = false;
  $('labKey').value = '';
  if (groupId===labId) readReport(groupId);
  syncDaily();
};
$('labRun').onclick = () => labRequest('labRun');
$('labSwitch').onclick = () => labRequest('labSwitch',{enabled:!labState.enabled});
$('labRevoke').onclick = () => labRequest('labKey',{key:''});
$('labKeyForm').onsubmit = event => {
  event.preventDefault();
  if (labBusy && labBusy!=='labStatus') return;
  const key = $('labKey').value.trim();
  $('labKey').value = '';
  labRequest('labKey',{key});
};
async function pollLab() {
  if (!serverMode || document.hidden) return;
  if (lab.open) return labRequest('labStatus');
  if (!vk.groups.length) return;
  try {
    const pulse = await api('vk',{action:'labPulse'});
    vk.autopilot = pulse.active;
    updateOrbit(pulse);
  } catch { updateOrbit({}); }
}
if (serverMode) {
  setInterval(()=>{ if (lab.open) pollLab(); },3000);
  setInterval(()=>{ if (!lab.open) pollLab(); },12000);
  document.addEventListener('visibilitychange',pollLab);
}

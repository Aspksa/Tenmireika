// The local VK API returns a private strategy for the selected group only.
const goalTitles = {growth:'Прирост подписчиков', reach:'Охват за неделю', engagement:'Реакции на 100 охвата'};
const goalHelp = {
  growth:'Нужны замеры числа участников за сегодня и семь дней назад. Включите «Ежедневный замер».',
  reach:'Загрузите углублённую статистику с охватом за семь полных дней.',
  engagement:'Загрузите охваты, лайки, комментарии и репосты за семь полных дней. Сумма охватов должна быть больше нуля.'
};
const goalValue = (goal,value) => goal==='growth' ? signed(value) : value.toLocaleString('ru-RU',{maximumFractionDigits:3});

$('lunaEdit').onclick = () => {
  const {profile} = vkReport.manager;
  $('lunaName').textContent = currentGroup().name;
  $('lunaGoal').value = profile.goal;
  $('lunaTopic').value = profile.topic;
  $('lunaNotes').value = profile.notes;
  $('lunaError').textContent = '';
  $('lunaDialog').showModal();
};
$('lunaClose').onclick = () => $('lunaDialog').close();
$('lunaDialog').oncancel = event => { if (saving) event.preventDefault(); };
$('lunaDialog').onclose = () => $('lunaForm').reset();
$('lunaForm').onsubmit = async event => {
  event.preventDefault();
  const profile = {goal:$('lunaGoal').value,topic:$('lunaTopic').value.trim(),notes:$('lunaNotes').value.trim()};
  $('lunaSave').disabled = $('lunaClose').disabled = true;
  try { await vkAction('lunaSave',{profile}); }
  finally { $('lunaSave').disabled = $('lunaClose').disabled = false; }
};

function renderTrial(manager, today) {
  const root = $('lunaTrial');
  root.replaceChildren();
  const active = manager.log.find(t=>t.status==='active');
  if (active) {
    root.append(element('b',(active.automatic ? 'Автопроверка · ' : '')+
      (active.end <= today ? 'Ждём данные до '+vkDate(active.deadline) : 'Проверяем до '+vkDate(active.end))+
      ' · '+goalTitles[active.goal]),
      element('p',active.advice), element('p','До начала — '+goalValue(active.goal,active.baseline)+'. '+
        (active.end <= today ? (active.goal==='growth' ? 'Нет замера за '+vkDate(active.end)+'.' :
          'Загрузите статистику за неделю проверки.') :
          'Для оценки нужны и результат недели, и признаки выполнения на стене.')));
    root.append(element('p','Луна только наблюдает. Отмена приостановит новые автопроверки на неделю.'));
    const cancel = buttonFor('Отменить проверку',()=>{
      if (confirm('Отменить проверку без оценки результата?')) vkAction('lunaCancel',{trial:active.id});
    });
    cancel.id = 'lunaCancel';
    root.append(cancel);
    return;
  }
  const {goal} = manager.profile;
  if (manager.baseline==null) {
    root.append(element('p','Для проверки совета нужны исходные данные. '+goalHelp[goal]));
    return;
  }
  const start = buttonFor('Проверить совет · 7 дней',()=>{
    vkAction('lunaStart',{advice:manager.advice,goal,baseline:manager.baseline,today});
  });
  start.id = 'lunaStart';
  root.append(element('p','Сейчас — '+goalValue(goal,manager.baseline)+
    '. Примените совет самостоятельно. Луна сравнит результат с предыдущими семью днями.'),start);
}

function renderLearning(manager) {
  const root = $('lunaLearned');
  const {memory,log,checks,profile} = manager;
  root.replaceChildren();
  if (profile.notes) root.append(element('b','Мои заметки'),element('p',profile.notes,'luna-notes'));
  root.append(element('b','Публикации за 90 полных дней · '+memory.posts),
    element('p','Каждый пост учитывается один раз. Для расчёта медианы ER нужны два поста с данными в категории.'));
  for (const [label, rows] of [['Формат',memory.formats],['Тема',memory.topics]]) {
    if (rows.length) root.append(table([label,'Постов','Медиана ER'],rows.map(r=>[r.name,r.count,percent(r.er)])));
  }
  if (!memory.formats.length) root.append(element('p','Загрузите публикации для анализа форматов.'));
  root.append(element('b','Общие закономерности'));
  if (!memory.peers.length) root.append(element('p','Пока нет формата, который лидирует хотя бы в двух других группах.'));
  for (const item of memory.peers) {
    root.append(element('p','«'+item.name+'» лидирует по медиане ER в других группах ('+item.groups+'). Проверьте этот формат на своей аудитории.'));
  }
  root.append(element('b','Результаты советов'));
  const finished = log.filter(t=>t.status!=='active');
  if (!finished.length) root.append(element('p','Здесь появятся результаты завершённых проверок.'));
  else {
    const scored = finished.filter(t=>t.status==='verified');
    root.append(element('p','С признаками выполнения — '+scored.length+'. Улучшений среди них — '+
      scored.filter(t=>t.actual>t.baseline).length+'. На итог могли повлиять реклама и сезонность.'));
    for (const t of finished) {
      const row = element('details');
      const label = t.status==='verified' ? 'Учтено' : t.status==='expired' ? 'Не хватило данных' : 'Действие не подтверждено';
      row.append(element('summary',vkDate(t.end)+' · '+goalTitles[t.goal]+' · '+label),
        element('p',vkDate(t.started)+' — '+vkDate(t.end)+'. '+t.advice),
        element('p',goalValue(t.goal,t.baseline)+' → '+(t.actual==null ? '—' : goalValue(t.goal,t.actual))+
          (t.status==='verified' ? '. Посты ВК № '+t.evidence.join(', ') : '. Без изменения рейтинга.')));
      if (t.late!=null) row.append(element('p','Поздний замер — '+goalValue(t.goal,t.late)+'. Исходный итог сохранён.'));
      root.append(row);
    }
  }
  root.append(element('b','Прогноз и факт · подписчики'));
  if (checks.length) {
    root.append(element('p','Последние сравнения с замерами на указанную дату. Ошибка показана в участниках.'));
    root.append(table(['Дата','Дней','Прогноз','Факт','Ошибка'],checks.map(c=>
      [vkDate(c.target),c.days,vkNumber(c.estimate),vkNumber(c.actual),vkNumber(Math.abs(c.actual-c.estimate))])));
  } else root.append(element('p','После пяти ежедневных замеров Луна сохранит прогноз. Когда наступит указанная дата, появится сравнение с фактом.'));
}

function drawManager(report) {
  const manager = report.manager;
  const {profile,topic,source,weekly,prior,log} = manager;
  $('lunaFocus').replaceChildren(element('span',goalTitles[profile.goal]),element('span',topic || 'Тема не определена'));
  const growth = $('lunaGrowth');
  growth.replaceChildren();
  if (source !== 'Ваша настройка') growth.append(element('p',topic ? 'Источник темы — '+source.toLowerCase()+'.' : source));
  if (weekly!=null) {
    const forecast = report.projections.find(p=>p.days===7);
    const latest = report.daily.at(-1).members;
    growth.append(element('p','Прирост за неделю — '+signed(weekly)+
      (prior==null ? '' : ', за предыдущую — '+signed(prior))+
      (forecast ? '. При сохранении темпа за следующие 7 дней — '+signed(forecast.estimate-latest)+'.' : '.')));
    if (weekly < 0) growth.append(element('p','Аудитория сокращается. Сравните дни выходов с изменениями тем и частоты публикаций.','loss'));
    else if (prior!=null && prior>weekly) growth.append(element('p','Рост замедлился. Проверьте, какие источники привели меньше новых подписчиков.','loss'));
  } else growth.append(element('p','Для оценки потенциала роста нужны замеры за сегодня и неделю назад.'));
  const {formats,peers} = manager.memory;
  if (manager.basis === 'local') {
    const top = formats[0], low = formats.at(-1);
    growth.append(element('p','«'+top.name+'» · медиана ER '+percent(top.er)+' по постам ('+top.count+'). '+
      (formats.length>1 ? 'Для сравнения, у формата «'+low.name+'» — '+percent(low.er)+' ('+low.count+').'
        : 'Другие форматы пока нельзя сравнить.')));
  } else if (manager.basis === 'peers') {
    growth.append(element('p','Формат для пробы выбран по другим группам ('+peers[0].groups+'). Своих данных пока мало.'));
  }
  for (const note of report.diagnostics) growth.append(element('p',note,'loss'));
  const history = log.filter(t=>t.status==='verified' && t.goal===profile.goal);
  const advice = $('lunaAdvice');
  advice.replaceChildren(element('b','Следующий шаг'),element('div',manager.advice));
  if (history.length) {
    const last = history[0];
    const reason = last.action!==manager.action ? 'Луна предлагает другой подход.' :
      'Луна предлагает повторить этот подход.';
    advice.append(element('p','Последняя проверка · '+goalValue(last.goal,last.baseline)+' → '+
      goalValue(last.goal,last.actual)+'. '+reason));
  }
  advice.hidden = log.some(t=>t.status==='active');
  renderTrial(manager,report.today);
  renderLearning(manager);
}

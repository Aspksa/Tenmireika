// Learned titles stay local. Keep the six built-in spokes and the cloud context stable.
const topicStorage = 'tenmireika.topics.v1';
const allTopics = section => section.topics.concat(section.learned);
const topicForms = new Intl.PluralRules('ru');
function topicCount(n) {
  return n+' '+({one:'тема',few:'темы',many:'тем'}[topicForms.select(n)] || 'тем');
}
function applyTopics(rows) {
  for (const section of sections) section.learned = [];
  for (const {section,title} of rows) {
    if (sections[section] && typeof title === 'string') sections[section].learned.push(title);
  }
  $('total').textContent = topicCount(sections.reduce((sum,s)=>sum+allTopics(s).length,0));
  render();
}

async function changeTopics(action, section, titles) {
  let rows;
  if (serverMode) {
    rows = await api('topics', {action,section:section.index,titles});
  } else {
    const updated = action === 'remove' ? section.learned.filter(t=>!titles.includes(t)) :
      section.learned.concat(titles).slice(0,12);
    rows = sections.flatMap(s=>(s === section ? updated : s.learned).map(title=>({section:s.index,title})));
    localStorage.setItem(topicStorage, JSON.stringify(rows));
  }
  applyTopics(rows);
  if ($('details').open) drawTopics();
}

function drawTopics() {
  const section = selected;
  const list = $('topicList');
  list.replaceChildren(...section.topics.map(topic=>element('li',topic)));
  for (const topic of section.learned) {
    const item = element('li', topic, 'learned');
    const remove = buttonFor('×', async () => {
      remove.disabled = true;
      try {
        await changeTopics('remove', section, [topic]);
      } catch {
        remove.disabled = false;
        $('learnHint').textContent = 'Не удалось удалить тему. Попробуйте ещё раз.';
      }
    });
    remove.ariaLabel = 'Убрать тему «'+topic+'»';
    item.append(remove);
    list.append(item);
  }
  $('learnHint').textContent = section.learned.length === 12 ?
    'Заняты все 12 мест. Уберите ненужную тему, чтобы добавить новую.' :
    'Карта запоминает темы из чата. Например, спросите «Что такое Kubernetes?» или укажите #тему.';
}

// Only infer short names, never entire messages, source files or VK tables.
function topicCandidates(text, answer) {
  const candidates = [];
  for (const match of text.matchAll(/(?:^|\s)#([\p{L}][\p{L}\d_-]*)|«([^»\n]+)»/gu)) {
    candidates.push(match[1] || match[2]);
  }
  const subject = text.match(/^(?:что такое|как работает|(?:расскажи|поговорим|давай поговорим) (?:про|об?)|объясни|изучаем|давай изучим|тема\s*[-:])\s+([^?!\n,]+?)[.?!]*$/iu);
  if (subject) candidates.push(subject[1]);
  else if (/^[\p{L}][\p{L}\d+.#-]{2,30}$/u.test(text) &&
           !/^(?:привет|спасибо|давай|дальше|продолжай|здравствуй(?:те)?|помоги|пока|проверка|темы|обзор|связи|разделы|карта|ещё|еще)$/i.test(text)) {
    candidates.push(text);
  }
  for (const match of answer.matchAll(/\*\*([^*\n]+)\*\*/g)) candidates.push(match[1]);
  const known = new Set(sections.flatMap(s=>[s.name,...allTopics(s)]).map(normalize));
  const titles = [];
  for (const raw of candidates) {
    const title = raw.trim().replace(/\s+/g,' ');
    if (!/^[\p{L}][\p{L}\d_ +.#-]{1,49}$/u.test(title) || title.split(' ').length > 5 ||
        (!/\p{L}{2}/u.test(title) && !['C++','C#'].includes(title)) ||
        /(?:password|токен|парол|секрет|ключ|vk1\.|sk-|[\w-]{25})/i.test(title) ||
        known.has(normalize(title))) continue;
    titles.push(title);
    known.add(normalize(title));
    if (titles.length === 3) break;
  }
  return titles;
}

async function learnTopics(scope, text, answer) {
  const titles = topicCandidates(text, answer);
  if (!titles.length) return;
  const matches = findSections(text);
  const section = sections[scope] || (matches.length === 1 ? matches[0] : sections[12]);
  if (section.learned.length >= 12) {
    notice('В разделе «'+section.name+'» уже 12 новых тем. Освободите место в списке тем.');
    return;
  }
  await changeTopics('add', section, titles);
  const added = titles.filter(title=>section.learned.includes(title));
  if (added.length) {
    notice('На карте · '+section.name+' → '+added.join(', '));
    $('notice').append(buttonFor('Открыть раздел', () => {
      choose(section);
      $('sectionInfo').click();
    }));
  }
}

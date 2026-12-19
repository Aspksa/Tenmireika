(() => {
  const panel = document.getElementById('bookReadAppearanceBody');
  const room = document.getElementById('booksRoom');
  if (!panel || !room) return;

  const key = 'tenmireika.reading.appearance.v1';
  const fields = [
    {name:'size', label:'Размер текста', attr:'bookReadSize', defaultValue:'regular',
      choices:[['small','Меньше'], ['regular','Обычный'], ['large','Крупнее']]},
    {name:'width', label:'Ширина строки', attr:'bookReadWidth', defaultValue:'regular',
      choices:[['narrow','Узкая'], ['regular','Обычная'], ['wide','Широкая']]},
    {name:'spacing', label:'Межстрочный интервал', attr:'bookReadSpacing', defaultValue:'regular',
      choices:[['compact','Компактный'], ['regular','Обычный'], ['loose','Свободный']]},
    {name:'theme', label:'Цвет страницы', attr:'bookReadTheme', defaultValue:'dark',
      choices:[['dark','Тёмный'], ['light','Светлый'], ['sepia','Сепия']]},
    {name:'layout', label:'Вид чтения', attr:'bookReadLayout', defaultValue:'desk',
      choices:[['desk','С полкой и навигатором'], ['text','Только текст']]}
  ];
  let stored;
  try { stored = JSON.parse(localStorage.getItem(key)); } catch {}
  const prefs = Object.fromEntries(fields.map(({name,defaultValue,choices}) => {
    const value = stored?.[name];
    return [name,choices.some(([allowed]) => allowed === value) ? value : defaultValue];
  }));
  function apply() {
    for (const {name,attr} of fields) room.dataset[attr] = prefs[name];
  }

  for (const {name,label,choices} of fields) {
    const wrapper = document.createElement('label');
    const caption = document.createElement('span');
    const select = document.createElement('select');
    caption.textContent = label;
    select.name = 'book-read-' + name;
    if (name==='layout') wrapper.className='book-read-layout-option';
    for (const [value,text] of choices) {
      const option = document.createElement('option');
      option.value = value;
      option.textContent = text;
      select.append(option);
    }
    select.value = prefs[name];
    select.addEventListener('change', () => {
      if (!choices.some(([value]) => value === select.value)) return;
      prefs[name] = select.value;
      const reader = window.tenBookReader;
      if (typeof reader?.reflow === 'function') reader.reflow(apply);
      else apply();
      try { localStorage.setItem(key,JSON.stringify(prefs)); } catch {}
    });
    wrapper.append(caption,select);
    panel.append(wrapper);
  }
  apply();
})();

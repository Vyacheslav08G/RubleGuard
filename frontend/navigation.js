/* Shared, offline-capable navigation index. No search queries leave the browser. */
(()=>{
 const groups=['Разделы сайта','Рабочая область','Шаблоны сделок','Помощь'];
 const entries=[
 ['Разделы сайта','Главная','Обзор платформы и интерактивная демонстрация','/','home','сайт демо цифровой рубль'],
 ['Разделы сайта','Как это работает','Проверить условия сделки','/#agent','flow','возможности продукт процесс дорожка'],
 ['Разделы сайта','Безопасность','Правила проверки и ограничения DSL','/advanced#auditpanel','shield','риски защита верификация'],
 ['Разделы сайта','Аналитика','Графики синтетического набора','/advanced#quality','chart','графики метрики результаты тесты'],
 ['Разделы сайта','Сравнение сценариев','Сравнение двух сценариев и рекомендация GigaChat','/advanced#quality','flow','compare сравнение рекомендации'],
 ['Рабочая область','AI-агент','Автоматическое создание, проверка и симуляция','agent','flow','agent ии агент'],
 ['Рабочая область','Мои сделки','Сохранённые черновики и результаты','/advanced#deals','file','история сохраненные сделки'],
 ['Рабочая область','Конструктор','Создание контракта и редактор DSL','/advanced','file','контракт создать json композер'],
 ['Рабочая область','Симулятор','Резервирование, выплата и возврат','/advanced#sim','flow','платежи деньги эскроу'],
 ['Рабочая область','Аудит','Проверка свойств и контрпримеры','/advanced#auditpanel','shield','верификатор критик риски безопасность'],
 ['Рабочая область','Лаборатория','Тестирование и эксперимент AI-критики','/advanced#quality','chart','аналитика графики тесты benchmark'],
 ['Шаблоны сделок','Поставка товара','Оплата после получения товара','/advanced?template=delivery','box','поставки доставка оборудование'],
 ['Шаблоны сделок','Услуги','Оплата после приёмки результата','/advanced?template=service','file','работа услуга приемка'],
 ['Шаблоны сделок','Этап работ','Расчёт после подтверждения этапа','/advanced?template=milestone','flow','этапы проект milestone'],
 ['Шаблоны сделок','Залог','Расчёт после возврата имущества','/advanced?template=deposit','shield','аренда имущество депозит'],
 ['Шаблоны сделок','Внешнее условие','Подтверждение доверенным источником','/advanced?template=conditional','box','оракул событие oracle'],
 ['Помощь','GigaChat Copilot','Задать вопрос о сделке','ai','chat','ии ai помощник гигачат гигачад чат нейросеть']
 ];
 const icons={home:'M3 10 12 3l9 7v10H3z M9 20v-7h6v7',flow:'M4 7h15l-4-4M20 17H5l4 4',shield:'M12 3l8 3v6c0 5-8 9-8 9s-8-4-8-9V6z M8 12l3 3 5-6',chart:'M4 20V4 M4 20h17 M9 15v-4 M14 15V7 M19 15V4',file:'M5 3h10l4 4v14H5z M15 3v5h4 M8 12h8 M8 16h8',box:'M3 7l9-4 9 4-9 4z M3 7v10l9 4 9-4V7 M12 11v10',chat:'M4 4h16v12H9l-5 4z M8 9h8 M8 12h5'};
 const dialog = document.getElementById('labSearch');
 const trigger = document.querySelector('[data-search]');
 if (!dialog || !trigger) return;
 const input = dialog.querySelector('input');
 const results = dialog.querySelector('.lab-search-results');
 const status = dialog.querySelector('.lab-search-status');
 let previousFocus;

 function normalize(text) {
   return text.toLocaleLowerCase('ru-RU').replace(/ё/g, 'е').trim();
 }
 function select(entry) {
   dialog.close();
   const destination = entry[3];
   if (destination === 'agent') {
     window.RGAgent?.open();
   } else if (destination === 'ai') {
     if (document.getElementById('rgChatPanel')?.hidden) document.getElementById('rgChatOpen')?.click();
     else document.getElementById('rgChatInput')?.focus();
   } else {
     const url = new URL(destination, location.origin);
     if (url.href === location.href) document.querySelector(url.hash || 'main')?.scrollIntoView();
     else location.assign(url.href);
   }
 }
 function resultButton(entry) {
   const button = document.createElement('button');
   button.type = 'button';
   button.className = 'rg-result';
   button.innerHTML = `<span class="rg-result-icon"><svg aria-hidden="true" viewBox="0 0 24 24"><path d="${icons[entry[4]]}"/></svg></span><span class="rg-result-text"><b></b><small></small></span>`;
   button.querySelector('b').textContent = entry[1];
   button.querySelector('small').textContent = entry[2];
   button.addEventListener('click', () => select(entry));
   return button;
 }
 function search() {
   results.replaceChildren();
   status.textContent = '';
   const query = normalize(input.value);
   if (!query) return;
   const terms = query.split(/\s+/);
   const matches = entries.filter(entry => {
     const translated = entry.map(value => window.RG?.t(value) || value);
     const searchable = normalize([...entry, ...translated].join(' '));
     return terms.every(term => searchable.includes(term));
   });
   status.textContent = matches.length ? `Найдено: ${matches.length}` : 'Ничего не найдено';
   for (const group of groups) {
     const rows = matches.filter(entry => entry[0] === group);
     if (!rows.length) continue;
     const heading = document.createElement('h3');
     heading.textContent = group;
     results.append(heading, ...rows.map(resultButton));
   }
 }
 function openSearch() {
   if (!dialog.open) {
     previousFocus = document.activeElement;
     input.value = '';
     search();
     dialog.showModal();
   }
   input.focus();
 }
 trigger.addEventListener('click', openSearch);
 input.addEventListener('input', search);
 dialog.querySelector('[data-search-close]').addEventListener('click', () => dialog.close());
 dialog.addEventListener('close', () => {
   if (document.activeElement === document.body || dialog.contains(document.activeElement)) previousFocus?.focus();
 });
 dialog.addEventListener('click', event => {
   if (event.target !== dialog) return;
   const rect = dialog.getBoundingClientRect();
   if (event.clientX < rect.left || event.clientX > rect.right ||
       event.clientY < rect.top || event.clientY > rect.bottom) dialog.close();
 });
 document.addEventListener('keydown', event => {
   if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k' && !document.querySelector('dialog[open]')) {
     event.preventDefault();
     openSearch();
   }
 });
 dialog.addEventListener('keydown', event => {
   const buttons = [...results.querySelectorAll('button')];
   if (!buttons.length) return;
   if (event.key === 'Enter' && event.target === input) {
     event.preventDefault();
     buttons[0].click();
   } else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
     event.preventDefault();
     const current = buttons.indexOf(document.activeElement);
     const next = event.key === 'ArrowDown' ? current + 1 : (current <= 0 ? buttons.length - 1 : current - 1);
     buttons[next % buttons.length].focus();
   }
 });
})();

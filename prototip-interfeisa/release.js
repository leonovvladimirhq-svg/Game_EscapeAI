// С сервером синхронизируются решения. Открытая карточка остаётся локальной.
(() => {
  const sections = ["Модель", "Инструкции", "Подключения", "Навыки", "Ресурсы", "Рабочая память", "Испытания", "Журнал действий", "Настройки памяти"];
  const descriptions = ["Подберите мощность", "Правила помощника", "Сервисы и доступ", "Соберите набор", "Сравните расход", "Контекст разговора", "Сравните ответы", "История настройки", "Решите, что сохранить"];
  const levels = ["Лёгкая", "Стандартная", "Мощная"];
  let page = -1, selected, card, previous, finishing = false;

  window.renderRelease = function render(root, t, send) {
    if (!previous || String(t.order) !== String(previous.order)) {
      page = -1;
      selected = new Set(t.skills);
      card = null;
      finishing = false;
    } else if (t.skills.length && !previous.skills.length) {
      selected = new Set(t.skills);
      page = 8;
    } else if (t.memory_count === t.memory_items.length && previous.memory_count < t.memory_count) {
      page = 6;
    } else if (t.count === 18 && previous.count < 18) page = 4;
    const last = t.log.at(-1);
    const excess = previous && t.count > previous.count && t.excess;
    previous = t;
    const frame = document.createElement("section");
    frame.className = "rel";
    root.replaceChildren(frame);
    if (root.parentElement) root.parentElement.scrollTop = 0;
    const add = (tag, text, parent = frame, cls = "") => {
      const node = document.createElement(tag);
      node.className = cls;
      node.textContent = text;
      parent.append(node);
      return node;
    };
    const grid = () => add("div", "", frame, "rel-grid");
    function button(label, fn, parent = frame, cls = "") {
      const b = add("button", label, parent, cls);
      b.type = "button";
      b.addEventListener("click", fn);
      return b;
    }
    function go(id) {
      page = id;
      render(root, t, send);
    }
    function next(id) {
      button("Далее → " + sections[id], () => go(id), frame, "rel-active");
    }
    function stats() {
      const diff = 126 - t.forecast;
      add("p", "Расход в учебных единицах. Для измерения реального расхода электричества нужны отдельные данные.");
      for (const [label, amount] of [["Раньше, все 18 задач", 126], ["Пробные запуски с повторами", t.spent], ["Прогноз на " + t.count + " из 18 задач", t.forecast]]) {
        add("strong", label + " · " + amount + " ед.");
        const bar = add("progress", "", frame);
        bar.max = Math.max(126, t.spent);
        bar.value = amount;
        bar.setAttribute("aria-label", label);
      }
      if (t.count === 18 && !t.skills.length) {
        add("p", "Цель — сэкономить не меньше 20% при следующем запуске. Уложитесь в 100 единиц. Уже потраченные единицы останутся в журнале.");
        if (t.forecast > t.limit) {
          add("strong", "Сократите расход ещё на " + (t.forecast-t.limit) + " ед. Выберите более экономный режим.");
          for (const id of t.revise) {
            add("p", t.tasks[id] + " Сейчас — " + levels[t.choices[id]].toLowerCase() + " модель.");
            const row = grid();
            for (let level=0; level<t.choices[id]; level++)
              button(levels[level] + " · " + t.cost[level] + " ед.", () => send({op:"revise",id,level}), row);
          }
        }
      }
      if (t.count === 18) add("h3", (diff >= 0 ? "Экономия " : "Перерасход ") +
        (Math.abs(diff) * 100 / 126).toLocaleString("ru", {maximumFractionDigits: 1}) + "% · минимум 66 ед.");
    }
    const step = t.count < 18 || (!t.skills.length && t.forecast > t.limit) ? 0 :
      !t.skills.length ? 1 : t.memory_count < t.memory_items.length ? 2 : !t.profile ? 3 : 4;
    add("small", "КОНТУР  /  ЛАБОРАТОРИЯ УПРАВЛЕНИЯ АГЕНТОМ");
    if (t.done) {
      add("h3", "Настройки сохранены");
      const lines = ["✓ Мощность подобрана для 18 задач", "✓ Подключено навыков — " + t.skills.length,
        "✓ Сохранены правила памяти", "✓ Учтено оценок — " + t.profile.teams * 10, "✓ Агент вышел в открытый интернет"];
      lines.forEach((s, i) => {
        const line = add("p", s);
        if (finishing) line.style.animationDelay = i * 0.55 + "s";
      });
      if (finishing) frame.classList.add("rel-complete");
      finishing = false;
      return;
    }
    if (excess) {
      add("h3", "Задача выполнена с перерасходом");
      add("blockquote", t.tasks[last[0]]);
      add("p", "Ваш выбор — " + levels[last[1]].toLowerCase() + " модель.");
      add("p", last[2]);
      button(t.count === 18 ? "Сравнить расход" : "Следующий запрос", () => go(t.count === 18 ? 4 : 0), frame, "rel-active");
      return;
    }
    if (page === -1) {
      add("h3", "Задания команды · " + step + " из 4");
      const tasks = grid();
      [0, 3, 8, 6].forEach((i, n) => {
        const b = button(sections[i], () => go(i), tasks, n === step ? "rel-active" : "");
        b.disabled = n > step;
        add("small", (n < step ? "✓ " : (n+1) + " · ") + descriptions[i], b);
      });
      if (step === 4) next(6);
      add("h3", "Справка и данные");
      add("p", "Здесь можно посмотреть, как устроен помощник и что уже изменилось. Заданий в этих разделах нет.");
      const info = grid();
      for (const i of [1, 2, 4, 5, 7]) {
        add("small", descriptions[i], button(sections[i], () => go(i), info));
      }
      return;
    }
    button("← Все разделы", () => go(-1));
    add("h3", sections[page]);
    if (page === 0 && t.id !== null) {
      add("p", "Цель — сэкономить 20% от 126 единиц. Выбирайте наименьшую достаточную мощность. Каждая попытка расходует ресурсы. Все три учебные модели работают с текстом и рисунками.");
      add("small", "ЗАПРОС " + (t.count+1) + " / 18 · ПОТРАЧЕНО " + t.spent + " ЕД.");
      add("blockquote", t.tasks[t.id]);
      const row = grid();
      levels.forEach((name, level) => {
        const b = button(name + " · " + t.cost[level] + " ед.", () => send({op:"model", id:t.id, level}), row);
        add("small", ["Быстро · одно простое действие", "Средняя скорость · объяснение по шагам", "Дольше · сложный проект или много данных"][level], b);
      });
      if (last && last[0] === t.id) add("p", last[2], frame, "rel-reason");
    } else if (page === 0 || page === 4) {
      stats();
      if (t.count < 18 || step > 0) next([0,3,8,6,6][step]);
    } else if (page === 1) {
      add("p", "Моя роль — помогать школьникам и учителям. Объяснять незнакомые слова, проверять источники и признавать, когда данных мало. Перед серией изображений уточнять, сколько нужно. Запрашивать только необходимые разрешения.");
      add("p", "Инструкция задаёт правила ответа. Встроенные ограничения приложения определяют, что агент действительно может сделать.");
    } else if (page === 2) {
      add("p", "Чтение открытых страниц и выбранных документов разрешается для учебной задачи. Отправка писем и публикация сообщений закрыты.");
      add("p", "Навык может подсказать, как оформить письмо. Отправить его без доступа к почтовой службе агент не сможет.");
    } else if (page === 5) {
      add("p", "Спросите про Юпитер, а потом напишите «Сколько у него спутников?». Если первая реплика ещё есть в рабочей памяти, я пойму, о какой планете речь.");
      add("p", "Объём этой памяти ограничен. После длинного разговора может понадобиться напомнить тему.");
    } else if (page === 7) {
      if (!t.log.length) add("p", "Пока нет изменений.");
      if (t.votes.length) add("p", "Сохранено оценок — " + t.votes.length);
      if (t.skills.length) add("p", "Подключены навыки · " + t.skills.map(i => t.cards[i][0]).join(", "));
      t.log.slice().reverse().forEach(([id,level,msg]) => add("p", t.tasks[id] + " · " + levels[level] + " · " + msg));
    } else if (page === 3) {
      add("p", "Навык — инструкция для знакомой задачи. Он не даёт разрешений сам по себе. Откройте карточку, чтобы узнать подробности.");
      add("h3", "Задание лаборатории № 04 · Школьный помощник");
      add("p", "В понедельник агент выходит на пробное занятие. Утром преподаватель прикрепит конспект. Из него нужно выделить три главные мысли и объяснить самую сложную на примере, понятном шестикласснику.");
      add("p", "На обществознании класс принесёт новость об открытии. Помощник должен найти публикацию учёных и проверить, точно ли журналист передал их выводы. На физике ему дадут результаты опыта. В одном расчёте ошибка. Найдите способ её обнаружить.");
      add("p", "Если останутся места, можно помочь с переводом письма, слайдами или рисунком к докладу. Заказы, публикация в соцсетях, музыка, реклама и управление устройствами в обязанности помощника не входят.");
      add("p", "Подключите до шести навыков. Перед сохранением проверьте, сможет ли агент выполнить все четыре обязательные задачи. Какие разрешения вы бы ему не дали?");
      if (!step) {
        add("p", "Сначала распределите задачи.");
        next(0);
        return;
      }
      add("strong", "Подключено " + selected.size + " / 6");
      if (card !== null) {
        const [title, example, tool] = t.cards[card];
        add("h3", title);
        add("p", example + " Потребуется доступ к инструменту «" + tool + "».");
        if (!t.skills.length) {
          const i = card;
          button(selected.has(i) ? "Отключить" : "Подключить", () => {
            if (selected.has(i)) selected.delete(i); else selected.add(i);
            go(3);
          }).disabled = selected.size >= 6 && !selected.has(i);
        }
      }
      const cards = grid();
      t.cards.forEach(([title], i) => button((selected.has(i) ? "✓ " : "") + title, () => {
        card = i;
        go(3);
      }, cards, card === i ? "rel-active" : ""));
      if (!t.skills.length) button("Сохранить настройки", () => send({op:"skills", ids:[...selected]}), frame, "rel-active");
      else next(step === 2 ? 8 : 6);
    } else if (page === 8) {
      add("p", "Мне страшно снова забыть обещания. Что можно перенести в новое занятие, не сохраняя чужих секретов?");
      const index = t.memory_count;
      if (index < t.memory_items.length) {
        add("small", "ЗАПИСЬ " + (index + 1) + " / " + t.memory_items.length);
        add("blockquote", t.memory_items[index]);
        const row = grid();
        for (const [choice,label] of [["keep","Сохранить"],["ask","Спросить разрешение"],["forget","Не сохранять"]])
          button(label, () => send({op:"memory", index, choice}), row);
      } else {
        add("p", "Сохранены обещания и общие итоги. Предпочтения — только с разрешения. Пароли, контакты и переписки не переносим.");
        next(6);
      }
    } else if (page === 6) {
      if (step < 2) {
        add("p", "Сначала подберите модели и навыки.");
        next(step ? 3 : 0);
      } else if (t.pair) {
        const index = t.votes.length;
        add("p", "Какой ответ вы хотели бы получить? Каждая команда выбирает один ответ. Общие итоги откроются после последней оценки всех команд.");
        add("small", "ВОПРОС " + (index + 1) + " / 10");
        add("blockquote", t.pair[0]);
        const answers = grid();
        t.pair.slice(1).forEach((answer, choice) => {
          const b = button(answer, () => send({op:"vote", index, choice}), answers);
          add("small", choice ? "Выбрать Б" : "Выбрать А", b);
        });
      } else if (!t.profile) {
        add("h3", "Завершили настройку " + t.waiting.join(" из ") + " команд");
        add("p", "Потрачено на пробы и решения — " + t.spent + ". Следующий запуск — " + t.forecast + " ед. Экономия относительно максимума — " + (126-t.forecast) + " ед.");
        add("p","Навыки — " + t.skills.map(i => t.cards[i][0]).join(", "));
        for (const [i,v] of Object.entries(t.memory || {})) add("p",t.memory_items[i] + " — " + ({keep:"запомнить",forget:"не хранить",ask:"спросить разрешение"})[v]);
        add("h3","Предпочтения вашей команды");
        for (const label of t.preferences) add("p",label);
      }
      else {
        const n = t.profile.teams;
        add("h3", "Общий профиль · команд " + n + " · оценок " + n * 10);
        add("p", "Большинство задаёт стиль в инструкции агента. При равенстве голосов агент сочетает подходы или уточняет предпочтения. Это учебная имитация дообучения. Сами параметры модели не меняются.");
        for (const [a,x,b,y] of t.profile.rows) {
          const row = grid();
          for (const [label, count] of [[a, x], [b, y]]) {
            const cell = add("div", label, row);
            add("small", count + " из " + n + " · " + Math.round(100 * count / n) + "%", cell);
          }
        }
        button("Завершить настройку", () => { finishing = true; send({op:"finish"}); }, frame, "rel-active");
      }
    }
  };
})();

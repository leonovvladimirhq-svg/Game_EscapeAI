"use strict";

{
  const parts = {
    "Браузер": "На вашем компьютере показывает игру и отправляет запросы через интернет.",
    "Сервер": "Принимает запросы. Можно арендовать виртуальный сервер (VPS) на большом компьютере в центре обработки данных. Игра продолжит работать, даже когда разработчик выключит свой ноутбук.",
    "Программа агента": "Собирает сведения для модели и выполняет выбранные действия в пределах выданных прав. ИИ может подсказать человеку, как настроить сервер. Сам доступ к серверу нужно выдать отдельно.",
    "Инструкции": "Системный промпт задаёт роль помощника и правила ответа. Это текстовый файл.",
    "Память": "Сведения о предыдущих разговорах помогают продолжить беседу.",
    "База данных": "Хранит записи, например историю переписки и предпочтения пользователей.",
    "Навыки": "Описывают, как выполнить задачу, например сверить два источника.",
    "Модель": "Получает запрос и контекст. Предлагает ответ или следующий шаг. Здесь файлы с параметрами модели хранятся во внешнем сервисе. Удаление копии № 04 их не затронет."
  };
  const labels = {remove: "Удалить", archive: "В архив", keep: "Оставить"};
  const stages = ["Изучить устройство сервера", "Разобрать файлы агента", "Определить рабочие процессы", "Удалить ИИ-агента"];
  const references = ["Обзор сервера", "Журнал событий", "Архив"];
  // Координаты узлов на сетке. Между соседними узлами оставлена ячейка для стрелки.
  const nodes = {
    "Браузер": [1,1], "Сервер": [3,1], "Навыки": [5,1],
    "Инструкции": [1,3], "Программа агента": [3,3], "Память": [5,3],
    "Модель": [3,5], "База данных": [5,5],
  };
  const path = [
    ["Браузер", "Вы отправляете запрос «Найди второй источник»."],
    ["Сервер", "Сервер передаёт запрос программе агента."],
    ["Программа агента", "Агент собирает сведения для модели."],
    ["Инструкции", "По правилам помощника нужно сравнить два независимых источника."],
    ["Программа агента", "О чём вы говорили раньше? Агент запрашивает контекст."],
    ["Память", "Нужна ссылка из предыдущего сообщения."],
    ["База данных", "В истории беседы нашлась первая статья."],
    ["Память", "Ссылка добавлена к запросу."],
    ["Программа агента", "Агент выбирает навык проверки источников."],
    ["Навыки", "Найти независимую публикацию, сверить факт и указать ссылки."],
    ["Программа агента", "Агент передаёт модели вопрос, ссылку и правила проверки."],
    ["Модель", "Модель предлагает поисковый запрос."],
    ["Программа агента", "Агент выполняет разрешённый поиск и отправляет найденную статью модели."],
    ["Модель", "Модель сравнивает статьи и готовит ответ со ссылками."],
    ["Программа агента", "Агент возвращает результат."],
    ["Сервер", "Сервер отправляет ответ в браузер."],
    ["Браузер", "Ответ получен. Теперь вы можете сами сверить оба источника."],
  ];
  let previous, page, selected, animate;

  window.renderRemoval = (root, task, send) => {
    const {explored, files, marks, checked, flows, solved, done} = task;
    const complete = checked && solved.length === flows.length;
    const changed = !previous || previous.done !== done || previous.explored !== explored ||
      previous.checked !== checked || previous.solved.length !== solved.length;
    const step = done ? 4 : complete ? 3 : checked ? 2 : explored ? 1 : 0;
    const next = () => files.findIndex((_, i) => !marks[i]);
    if (changed) {
      root.parentElement.scrollTop = 0;
      animate = done && previous?.done === false;
      page = done || complete || !explored ? 0 : checked ? 3 : 2;
      selected = checked ? flows.findIndex((_, i) => !solved.includes(i)) : Math.max(0, next());

    } else if (page === 2 && !checked && previous.marks[selected] !== marks[selected] && next() >= 0) {
      selected = next();
    }
    previous = task;

    function el(parent, tag, text = "", cls = "") {
      const node = document.createElement(tag);
      node.className = cls;
      node.textContent = text;
      parent.append(node);
      return node;
    }
    function button(container, title, action, cls) {
      const node = el(container, "button", title, cls);
      node.type = "button";
      node.onclick = action;
      return node;
    }
    const grid = node => el(node, "div", "", "rm-grid");
    function go(index) {
      page = index;
      root.parentElement.scrollTop = 0;
      if (page === 2) selected = Math.max(0, next());
      if (page === 3) selected = Math.max(0, flows.findIndex((_, k) => !solved.includes(k)));

      render();
    }

    function render() {
      root.replaceChildren();
      const panel = el(root, "section", "", "rm-panel");
      el(panel, "div", "КОНТУР  /  Учебный сервер № 04   •   В сети", "rm-id");
      if (page) {
        button(panel, "← К заданиям", () => go(0));
        el(panel, "h3", page === 7 ? stages[3] : page === 6 ? references[0] : page >= 4 ? references[page-3] : stages[page-1]);
      }
      const main = el(panel, "div", "", "rm-main");
      if (page === 0) home(main);
      if (page === 6) overview(main);
      if (page === 7) confirmRemoval(main);
      if (page === 1) diagram(main);
      if (page === 2) explorer(main);
      if (page === 3) processes(main);
      if (page === 4) {
        const log = ["Доступ к учебному серверу открыт.", "Система перенесла help me.md с рабочего стола в архив."];
        if (explored) log.push("Начат разбор файлов.");
        if (files.length) log.push("Отмечено объектов — " + Object.keys(marks).length);
        if (checked) log.push("Список файлов проверен.");
        if (solved.length) log.push("Процессов разобрано — " + solved.length);
        if (done) log.push("Копия № 04 удалена. Остальные проекты работают.");
        log.forEach((line, i) => el(main, "p", "0" + (i+1) + "   /   " + line));
      }
      if (page === 5) {
        el(main, "h3", "help me.md");
        el(main, "div", task.note, "rm-note");
        task.archive.forEach(name => {
          if (name !== "help me.md") el(main, "p", (done ? "Сохранён • " : "Подготовлен • ") + name);
        });
      }
    }

    function home(main) {
      if (done) {
        el(main, "h3", "Копия № 04 удалена");
        const log = ["Программа остановлена", "Подключения закрыты", "Материалы дела в архиве", "Другие проекты работают"];
        log.forEach((text, i) => {
          el(main, "div", "✓  " + text, animate ? "rm-step" : "").style.animationDelay = i * .4 + "s";
        });
        if (!task.epilogue) {
          const next = button(main, "Перейти к эпилогу", () => send({op: "epilogue"}), "active rm-cta");
          if (animate) {
            next.disabled = true;
            setTimeout(() => { next.disabled = false; }, 1600);
          }
        } else if (task.epilogue === 2) el(main, "h3", "Дело закрыто");
        animate = false;
      } else {
        el(main, "h3", "Задания команды · " + step + " из 4");
        el(main, "p", "Удалите только копию № 04. Сохраните улики и оставьте другие проекты в работе.");
        const list = el(main, "div", "", "rm-stages");
        const counts = ["Схема запроса", Object.keys(marks).length + " из " + files.length,
          solved.length + " из " + flows.length, "Подтверждение"];
        stages.forEach((title, i) => {
          const row = button(list, "", () => go([1,2,3,7][i]), i === step ? "active" : "");
          row.disabled = i > step;
          el(row, "b", i < step ? "✓" : "0" + (i+1));
          el(row, "span", title);
          el(row, "small", i < step ? "Выполнено" : i > step ? "Пока закрыто" : counts[i] + " →");
        });
      }
      el(main, "h3", "Справочные материалы");
      const links = grid(main);
      references.forEach((title, i) => button(links, title, () => go([6,4,5][i])));
    }

    function overview(main) {
      el(main, "p", parts["Сервер"]);
      const gauges = grid(main);
      ["Процессор", "ОЗУ", "Хранилище"].forEach((name, i) => {
        const amount = [35, 65, 50][i];
        const tile = el(gauges, "div", name + "  " + amount + "%");
        const gauge = el(tile, "progress");
        gauge.max = 100;
        gauge.value = amount;
      });
    }

    function confirmRemoval(main) {
      for (const [action, title] of Object.entries(labels)) {
        el(main, "p", title + " • " + Object.values(marks).filter(x => x === action).length);
      }
      el(main, "p", "Переписка с копией № 04 станет недоступна. Удалить её из учебной системы?");
      button(main, "Подтвердить удаление", () => send({op: "finish"}), "danger");
    }

    function diagram(main) {
      el(main, "p", "Как проходит запрос «Найди второй источник»? Выберите узел или запустите показ.");
      const box = el(main, "div", "", "rm-map");
      const detail = el(main, "article", "", "rm-explanation");
      const buttons = {};
      const arrows = new Map();
      let timer, index = 0, playing = false, paused = false;
      function highlight(name, text) {
        for (const key of Object.keys(buttons)) buttons[key].classList.toggle("active", key === name);
        detail.textContent = text;
      }
      function position(node, x, y) {
        node.style.gridColumn = x;
        node.style.gridRow = y;
      }
      for (const [name, [x,y]] of Object.entries(nodes)) {
        const node = buttons[name] = button(box, name, () => {
          stop();
          highlight(name, parts[name]);
        });
        position(node, x, y);
      }
      for (let i = 1; i < path.length; i++) {
        const [x,y] = nodes[path[i-1][0]], [a,b] = nodes[path[i][0]];
        const key = (x+a) + "/" + (y+b);
        if (arrows.has(key)) continue;
        const arrow = el(box, "span", "↔", "rm-arrow");
        arrow.setAttribute("aria-hidden", "true");
        position(arrow, (x+a)/2, (y+b)/2);
        arrow.style.rotate = Math.atan2(b-y,a-x) + "rad";
        arrows.set(key, arrow);
      }
      function stop() {
        clearTimeout(timer);
        playing = paused = false;
        play.textContent = "Отправить запрос";
        for (const arrow of arrows.values()) {
          arrow.classList.remove("moving");
          arrow.textContent = "↔";
        }
      }
      function tick() {
        if (!box.isConnected) return;
        stop();
        const [name, text] = path[index];
        highlight(name, (index+1) + "/" + path.length + " · " + text);
        if (index === path.length-1) {
          index = 0;
          play.textContent = "Повторить показ";
          return;
        }
        const [x,y] = nodes[name], [a,b] = nodes[path[index+1][0]];
        const arrow = arrows.get((x+a) + "/" + (y+b));
        arrow.style.rotate = Math.atan2(b-y,a-x) + "rad";
        arrow.textContent = "→";
        arrow.classList.add("moving");
        playing = true;
        play.textContent = "Пауза";
        timer = setTimeout(() => { index++; tick(); }, 2300);
      }
      const play = button(main, "Отправить запрос", () => {
        if (playing) {
          playing = false;
          paused = true;
          box.querySelector(".moving")?.classList.remove("moving");
          clearTimeout(timer);
          play.textContent = "Продолжить показ";
        } else {
          if (!paused) index = 0;
          tick();
        }
      });
      highlight("Браузер", parts["Браузер"]);
      button(main, "Перейти к файлам", () => explored ? go(2) : send({op: "explore"}), "active");
    }

    function explorer(main) {
      el(main, "p", "Удалите личные файлы № 04. В архив отправьте улики без личных данных. Общие файлы и чужие проекты оставьте на месте.");
      el(main, "h3", "Отмечено " + Object.keys(marks).length + "/" + files.length);
      const layout = el(main, "div", "", "rm-layout");
      const list = el(layout, "div", "", "rm-list");
      const info = el(layout, "div");
      let group, last;
      files.forEach(([folder, name], i) => {
        if (last !== folder) {
          last = folder;
          group = el(list, "details");
          group.open = folder === files[selected][0];
          el(group, "summary", folder);
        }
        const title = name + (marks[i] ? "  ·  " + labels[marks[i]] : "");
        button(group, title, () => { selected = i; render(); }, selected === i ? "active" : "");
      });
      const [folder, name, size, body] = files[selected];
      el(info, "div", folder + " / " + name, "rm-id");
      el(info, "small", "Размер " + size + "  ·  Тип файла " + name.split(".").pop().toUpperCase());
      el(info, "article", body, "rm-note");
      const actions = grid(info);
      Object.entries(labels).forEach(([value, title]) => button(actions, title, () => {
        send({op: "mark", i: selected, value});
      }, marks[selected] === value ? "active" : ""));
      if (checked) button(info, complete ? "К завершению" : "К процессам", () => go(complete ? 0 : 3));
      else if (next() < 0) button(info, "Проверить список", () => send({op: "check"}), "active");
      else button(info, "Следующий без отметки", () => { selected = next(); render(); });
    }

    function processes(main) {
      el(main, "p", "Разделите процессы между участниками. Где модель сама выбирает следующие действия с учётом результата? Одиночный вызов нейросети в готовом сценарии считаем «декорацией».");
      const list = grid(main);
      flows.forEach(([name], i) => button(list, (solved.includes(i) ? "✓ " : "") + name, () => {
        selected = i;
        render();
      }, selected === i ? "active" : ""));
      const [name, steps] = flows[selected];
      el(main, "h3", name + "  ·  Разобрано " + solved.length + "/" + flows.length);
      el(main, "article", steps.join("  →  "));
      if (!solved.includes(selected)) {
        for (const [value, title] of [["agent", "ИИ-агент"], ["script", "Программа по заданному сценарию"]]) {
          button(main, title, () => send({op: "classify", i: selected, value}));
        }
      }
      if (complete) button(main, "К завершению", () => go(0), "active");
    }
    render();
  };
}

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
  const tabs = ["Обзор сервера", "Устройство агента", "Файловая система", "Рабочие процессы", "Журнал событий", "Архив"];
  const route = ["Браузер", "Сервер", "Программа агента", "Инструкции", "Память", "База данных", "Навыки", "Модель", "Программа агента", "Сервер", "Браузер"];
  let previous, page, selected, part, confirm, animate;

  window.renderRemoval = (root, task, send) => {
    const {explored, files, marks, checked, flows, solved, done} = task;
    const complete = checked && solved.length === flows.length;
    const changed = !previous || previous.done !== done || previous.explored !== explored ||
      previous.checked !== checked || previous.solved.length !== solved.length;
    const status = done ? "Копия удалена" : complete ? "Готово к удалению" : "Копия работает";
    const next = () => files.findIndex((_, i) => !marks[i]);
    if (changed) {
      animate = done && previous?.done === false;
      page = done || complete || !explored ? 0 : checked ? 3 : 2;
      selected = checked ? flows.findIndex((_, i) => !solved.includes(i)) : Math.max(0, next());
      confirm = false;
      part = 0;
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
      if (page === 2) selected = Math.max(0, next());
      if (page === 3) selected = Math.max(0, flows.findIndex((_, k) => !solved.includes(k)));
      confirm = false;
      render();
    }

    function render() {
      root.replaceChildren();
      const panel = el(root, "section", "", "rm-panel");
      el(panel, "div", "КОНТУР  /  Учебный сервер № 04   •   В сети", "rm-id");
      el(panel, "h3", status + "   ·   Этапы " + (+explored + Number(checked) + Number(complete)) + "/3");
      const nav = el(panel, "nav", "", "rm-nav");
      tabs.forEach((name, i) => {
        button(nav, name, () => go(i), i === page ? "active" : "").disabled = (i === 2 && (!explored || done)) || (i === 3 && (!checked || done));
      });
      const main = el(panel, "div", "", "rm-main");
      if (page === 0) overview(main);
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

    function overview(main) {
      if (done) {
        const log = ["Программа остановлена", "Подключения закрыты", "Материалы дела в архиве", "Копия № 04 удалена", "Другие проекты работают"];
        log.forEach((text, i) => {
          el(main, "div", "✓  " + text, animate ? "rm-step" : "").style.animationDelay = i * .4 + "s";
        });
        const letter = el(main, "article", "", animate ? "rm-step" : "");
        letter.style.animationDelay = "2s";
        el(letter, "h3", "Письмо лаборатории");
        el(letter, "p", task.letter?.body || task.letter?.[1] || "Копия остановлена. Протокол с вашими выводами принят. Спасибо, что довели дело до конца. Лаборатория закрывает дело.");
        animate = false;
        return;
      }
      const gauges = grid(main);
      ["Процессор", "ОЗУ", "Хранилище"].forEach((name, i) => {
        const amount = [35, 65, 50][i];
        const tile = el(gauges, "div", name + "  " + amount + "%");
        const gauge = el(tile, "progress");
        gauge.max = 100;
        gauge.value = amount;
      });
      if (complete) {
        el(main, "h3", "Проверка завершена. Рабочие процессы разобраны.");
        for (const [action, title] of Object.entries(labels)) {
          el(main, "p", title + " • " + Object.values(marks).filter(x => x === action).length);
        }
        if (confirm) {
          el(main, "p", "Переписка с копией № 04 станет недоступна. Удалить её из учебной системы?");
          button(main, "Вернуться", () => go(0));
          button(main, "Подтвердить удаление", () => send({op: "finish"}), "danger");
        } else button(main, "Удалить ИИ-агента", () => { confirm = true; render(); }, "danger");
      } else {
        el(main, "p", "На одном сервере работают три проекта. Удалите только копию № 04. Сохраните доказательства и оставьте другие приложения в рабочем состоянии.");
        button(main, !explored ? "Изучить схему" : checked ? "Разобрать процессы" : "Разобрать файлы", () => go(!explored ? 1 : checked ? 3 : 2), "active");
      }
    }

    function diagram(main) {
      el(main, "p", "Как проходит запрос «Найди второй источник»? Выберите компонент или запустите показ.");
      const box = grid(main);
      const detail = el(main, "article");
      const names = Object.keys(parts);
      function show(i) {
        part = i;
        [...box.children].forEach((b, k) => b.classList.toggle("active", i === k));
        detail.textContent = parts[names[i]];
      }
      let playing = false;
      names.forEach((name, i) => button(box, name, () => { if (!playing) show(i); }));
      show(part);
      const play = button(main, "Отправить запрос", () => {
        playing = play.disabled = true;
        let i = 0;
        function tick() {
          if (!box.isConnected) return;
          const name = route[i++];
          show(names.indexOf(name));
          play.textContent = route.slice(0, i).join(" → ");
          if (i < route.length) setTimeout(tick, 750);
          else {
            playing = play.disabled = false;
            detail.textContent = "Ответ вернулся в браузер. Можно сверить оба источника.";
          }
        }
        tick();
      });
      if (!done) button(main, "Перейти к файлам", () => explored ? go(2) : send({op: "explore"}), "active");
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
        for (const [value, title] of [["agent", "ИИ-агент"], ["script", "Декорация"]]) {
          button(main, title, () => send({op: "classify", i: selected, value}));
        }
      }
      if (complete) button(main, "К завершению", () => go(0), "active");
    }
    render();
  };
}

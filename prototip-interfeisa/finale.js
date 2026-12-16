"use strict";

{
  const launcher = document.querySelector("#open-finale");
  const dialog = document.querySelector("#finale-dialog");
  const content = document.querySelector("#finale-content");
  const feedback = document.querySelector("#finale-feedback");
  const preview = new URLSearchParams(location.search).get("proverka") === "agent";
  const endpoint = preview ? "/api/finale?preview=2" : "/api/finale";
  let state;
  let fingerprint;
  let busy = false;
  let queued;
  let poll;
  let announced = false;

  function element(tag, text, parent = content) {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    parent.append(node);
    return node;
  }

  function notify(text) {
    feedback.textContent = text;
    feedback.hidden = !text;
  }

  function actionButton(text, callback, parent = content) {
    const button = element("button", text, parent);
    button.type = "button";
    button.addEventListener("click", callback);
  }

  function choices(title, entries, submitText, action, field, selected = "") {
    const form = element("form", "", content);
    const group = element("fieldset", "", form);
    element("legend", title, group);
    for (const [value, text] of entries) {
      const label = element("label", "", group);
      const input = element("input", "", label);
      input.type = "radio";
      input.name = field;
      input.value = value;
      input.required = true;
      input.checked = value === selected;
      element("span", text, label);
    }
    const submit = element("button", submitText, form);
    submit.type = "submit";
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      const value = new FormData(form).get(field);
      if (value !== null) send({action, [field]: field === "answer" ? Number(value) : value, step: state.task?.step});
    });
  }

  function render(next) {
    const {result, feedback: detail, ...publicState} = next;
    const fingerprintNext = JSON.stringify(publicState);
    if (feedback.textContent && !dialog.open) notify("");
    if (detail || result !== "ok") {
      notify(detail || {
        submitted: "Тайный голос принят.",
        reopened: "Повторный тур открыт для всех команд из списка.",
        changed: "Состояние изменилось. Форма обновлена.",
        already_voted: "У вашей команды уже есть голос в этом туре.",
        unavailable: "Сейчас это действие недоступно.",
      }[result] || "");
    }
    if (fingerprintNext === fingerprint) return;
    const ballotChoice = state?.ballot === next.ballot && content.querySelector('[name="choice"]:checked')?.value;
    const taskChoice = state?.task?.step === next.task?.step && content.querySelector('[name="answer"]:checked')?.value;
    const focused = document.activeElement?.closest("#finale-content");
    const field = focused ? document.activeElement.name : "";
    const value = focused ? document.activeElement.value : "";
    state = next;
    fingerprint = fingerprintNext;
    content.replaceChildren();

    if (state.status !== "decided") {
      element("h3", "Краткая сводка");
      element("p", state.summary);
      element("h3", "Три позиции");
      const positions = element("dl");
      for (const [speaker, argument] of state.positions) {
        element("dt", speaker, positions);
        element("dd", argument, positions);
      }
      element("p", "Обсудите пользу, расход ресурсов и ответственность за доступ. Назовите по одному аргументу за каждый исход.");
    }
    if (state.status === "voting") {
      element("p", `Тур ${state.ballot} · Голоса получены от ${state.received} из ${state.total} команд`);
      if (state.submitted) element("p", "Ваш голос принят. Ждём остальные команды.");
      else if (!state.eligible) element("p", "Список команд для этого голосования уже сформирован. Здесь появится общий итог.");
      else choices("Один тайный голос от команды", Object.entries(state.options), "Отправить голос", "vote", "choice", ballotChoice);
    } else {
      const counts = Object.entries(state.options).map(([key, label]) => `${label} — ${state.counts[key]}`);
      element("p", counts.join(" · "));
      if (state.status === "tie") {
        element("h3", "Голоса разделились поровну");
        element("p", "Обсудите, какой риск для вас важнее. Когда все готовы, откройте новый тайный тур.");
        if (state.eligible) actionButton("Открыть переголосование", () => send({action: "revote"}));
      } else {
        if (!announced) {
          announced = true;
          window.dispatchEvent(new Event("gameai:finale-decided"));
        }
        element("h3", state.options[state.winner]);
        if (state.task) {
          const task = state.task;
          element("p", `Шаг ${task.step + 1} из ${task.total} · ${task.title}`);
          choices(task.question, task.answers.map((text, index) => [String(index), text]), "Подтвердить шаг", "task", "answer", taskChoice);
        } else if (state.letter) {
          const letter = element("article");
          letter.className = "finale-letter";
          element("h3", state.letter[0], letter);
          element("p", state.letter[1], letter);
        }
      }
    }
    if (focused && dialog.open) {
      const sameField = [...content.querySelectorAll("input")].find((input) => input.name === field && input.value === value);
      (sameField || content.querySelector("button") || dialog.querySelector("header button"))?.focus();
    }
  }

  async function request(command) {
    if (busy) {
      if (command && !queued) queued = command;
      return;
    }
    busy = true;
    content.setAttribute("aria-busy", "true");
    try {
      const response = await fetch(endpoint, command ? {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify(command),
      } : undefined);
      if (!response.ok) throw new Error();
      render(await response.json());
    } catch {
      notify("Не удалось обновить решение по делу. Попробуйте ещё раз.");
    } finally {
      busy = false;
      content.removeAttribute("aria-busy");
      if (queued) {
        const command = queued;
        queued = null;
        request(command);
      }
    }
  }

  function send(action) {
    return request(action && {round: state.round, day_revision: state.day_revision, ballot: state.ballot, ...action});
  }

  launcher.addEventListener("click", () => {
    if (dialog.open) return;
    if (!state) element("p", "Загружаем сводку…");
    dialog.showModal();
    send();
    poll = setInterval(() => send(), 2500);
  });
  dialog.addEventListener("close", () => clearInterval(poll));
  window.addEventListener("gameai:agent-phase", ({detail}) => { launcher.hidden = detail.day !== 3; });
}

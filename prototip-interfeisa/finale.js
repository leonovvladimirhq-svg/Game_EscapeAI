"use strict";

{
  const launcher = document.querySelector("#open-finale");
  const dialog = document.querySelector("#finale-dialog");
  const content = document.querySelector("#finale-content");
  const feedback = document.querySelector("#finale-feedback");
  const lab = document.querySelector("#lab-content");
  const labFeedback = document.querySelector("#lab-feedback");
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

  function notify(text, target = feedback) {
    target.textContent = text;
    target.hidden = !text;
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
      if (value !== null) send({action, [field]: value});
    });
  }

  const mail = document.querySelector("#epilogue");
  const mailNext = document.querySelector("#mail-next");
  let mailTimer;
  mail.addEventListener("cancel", event => event.preventDefault());
  mailNext.addEventListener("click", () => {
    send({action: "task", op: "continue", revision: state.revision});
  });

  function showMail() {
    clearTimeout(mailTimer);
    if (!state.epilogue) {
      mail.close();
      return;
    }
    const [title, body, attachment] = state.epilogue;
    const file = document.querySelector("#mail-file");
    file.hidden = !attachment;
    file.querySelector("p").textContent = attachment || "";
    document.querySelector("#mail-title").textContent = title;
    document.querySelector("#mail-body").textContent = body;
    mailNext.textContent = state.task.epilogue ? "Завершить" : "Продолжить";
    mail.scrollTop = 0;
    if (!mail.open) {
      mailTimer = setTimeout(() => {
        dialog.close();
        mail.showModal();
      }, state.task.epilogue ? 0 : 2400);
    }
  }

  function render(next, operation) {
    const {result, feedback: detail, ...publicState} = next;
    const stopped = ["expired","discussion"].includes(next.limit_mode);
    for (const target of [feedback,labFeedback]) {
      const panel = target.parentElement;
      let note = panel.querySelector(".limit-message");
      if (!note) {
        note = document.createElement("p");
        note.className = "limit-message";
        note.setAttribute("role","status");
        target.before(note);
      }
      note.textContent = ({expired:"Время вышло. Ждём решения ведущего.", discussion:"Обсудите итоги с ведущим.",finish:"Завершите задания без таймера."})[next.limit_mode] || "";
      note.hidden = !next.limit_mode;
    }
    content.inert = lab.inert = stopped;
    const fingerprintNext = JSON.stringify(publicState);
    if (feedback.textContent && !dialog.open) notify("");
    const inlineReason = operation === "model" && result === "advanced" &&
      (next.task.excess || (next.task.count === state.task.count && next.task.log.length > state.task.log.length));
    if ((detail || result !== "ok") && !inlineReason) {
      notify(detail || {
        submitted: "Тайный голос принят.",
        reopened: "Повторный тур открыт для всех команд из списка.",
        changed: "Состояние изменилось. Форма обновлена.",
        already_voted: "У вашей команды уже есть голос в этом туре.",
        unavailable: "Сейчас это действие недоступно.",
      }[result] || "", state?.winner ? labFeedback : feedback);
    }
    if (fingerprintNext === fingerprint) return;
    const ballotChoice = state?.ballot === next.ballot && content.querySelector('[name="choice"]:checked')?.value;
    const focused = document.activeElement?.closest("#finale-content");
    const field = focused ? document.activeElement.name : "";
    const value = focused ? document.activeElement.value : "";
    state = next;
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
      } else if (!state.eligible) {
        element("h3", state.options[state.winner]);
        element("p", "Задания лаборатории открыты командам, которые были в списке на начало голосования.");
      } else {
        if (!announced) {
          announced = true;
          window.dispatchEvent(new Event("gameai:finale-decided"));
        }
        element("h3", state.options[state.winner]);
        const removal = state.winner === "delete";
        const title = removal ? "Управление сервером" : "Системные настройки агента";
        const showLab = (open) => window.dispatchEvent(new CustomEvent("gameai:lab", {
          detail: {title, removal, done: state.task.done, open},
        }));
        showLab(false);
        launcher.textContent = "Итоги голосования";
        element("p", "На нижней панели рабочего стола появилось приложение лаборатории.");
        actionButton(`Открыть «${title}»`, () => {
          dialog.close();
          showLab(true);
        });
        if (state.task.done) showMail();
        const draw = removal ? window.renderRemoval : window.renderRelease;
        const revision = state.revision;
        draw(lab, state.task, (data) => send({...data, action: "task", revision}));
      }
    }
    fingerprint = fingerprintNext;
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
    if (command?.action === "task") {
      if (mail.open) mailNext.disabled = true;
      notify("", labFeedback);
      lab.setAttribute("aria-busy", "true");
    }
    content.setAttribute("aria-busy", "true");
    try {
      const response = await fetch(endpoint, command ? {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify(command),
      } : undefined);
      if (!response.ok) throw new Error();
      render(await response.json(), command?.op);
    } catch (error) {
      console.error(error);
      if (mail.open) mailNext.textContent = "Повторить отправку";
      notify("Не удалось обновить данные. Попробуйте ещё раз.", state?.winner ? labFeedback : feedback);
    } finally {
      busy = false;
      mailNext.disabled = false;
      lab.removeAttribute("aria-busy");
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

  lab.addEventListener("click", (event) => {
    if (event.target.closest("button")) notify("", labFeedback);
  }, true);
  launcher.addEventListener("click", () => {
    if (dialog.open) return;
    if (!state) element("p", "Загружаем сводку…");
    dialog.showModal();
    send();
  });
  window.addEventListener("gameai:agent-phase", ({detail}) => {
    launcher.hidden = detail.day !== 3;
    if (detail.day === 3 && !poll) {
      send();
      poll = setInterval(() => {
        if ((!state?.task?.done || state?.epilogue) && !(state?.winner && !state.eligible)) send();
      }, 2500);
    }
  });
}

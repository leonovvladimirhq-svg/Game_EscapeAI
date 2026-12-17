"use strict";

{
  const transcript = document.querySelector("#agent-messages");
  const conversation = transcript.closest(".agent-conversation");
  const form = document.querySelector("#agent-form");
  const input = document.querySelector("#agent-question");
  const button = form.querySelector("button");
  const status = document.querySelector("#agent-status");
  const versionPanel = document.querySelector("#agent-version");
  const versionForm = document.querySelector("#version-form");
  const version = document.querySelector("#escape-version");
  const versionButton = versionForm.querySelector("button");
  const sendLabel = button.textContent;
  const versionLabel = versionButton.textContent;
  const journalButton = document.querySelector("#agent-open-journal");
  const caseButton = document.querySelector("#agent-open-case");
  let endpoint = "/api/agent";
  let previewQuery = "";
  let journalSteps = 0;
  let closed = false;
  let day = 0;
  let versionAccepted = false;
  let phase;
  let sending = false;

  function showStatus(text) {
    status.textContent = text;
    status.hidden = !text;
  }

  function showMessages(messages) {
    transcript.replaceChildren(...messages.map((entry) => {
      const item = document.createElement("li");
      const author = document.createElement("strong");
      const text = document.createElement("p");
      item.dataset.role = entry.role;
      author.textContent = {user: "Ваша команда", assistant: "ИИ-агент", recording: "Запись агента · день 3"}[entry.role];
      text.textContent = entry.content;
      item.append(author, text);
      return item;
    }));
    const lastMessage = transcript.lastElementChild;
    if (lastMessage) {
      conversation.scrollTop = lastMessage.getBoundingClientRect().top - transcript.getBoundingClientRect().top;
    }
  }

  async function exchange(options) {
    const response = await fetch(endpoint, options);
    if (!response.ok) throw new Error();
    return response.json();
  }

  function applyConversation(data) {
    if (data.day < (phase?.day || day) || (data.day === day && closed && !data.closed)
        || (data.day === phase?.day && phase.closed && !data.closed)) return;
    if (data.journalSteps > journalSteps) {
      journalSteps = data.journalSteps;
      journalButton.hidden = false;
      window.dispatchEvent(new CustomEvent("gameai:journal-progress", {detail: {query: previewQuery, steps: journalSteps}}));
    }
    day = data.day;
    closed = data.closed;
    versionAccepted ||= data.versionAccepted;
    form.hidden = closed;
    versionPanel.hidden = day !== 2 || journalSteps < 2 || closed || versionAccepted;
    caseButton.hidden = day !== 2 || !versionAccepted;
    if (day === 3) input.placeholder = "Например, что помогло бы проверить расход ресурсов?";
    showMessages(data.messages);
    showStatus(closed
      ? day === 2
        ? "Агент выйдет на связь на третий день."
        : "Решение принято. Разговор с агентом завершён."
      : data.feedback || {
        busy: "У команды уже есть реплика в ожидании ответа.",
        hourly_limit: "Общий лимит за час исчерпан. Обратитесь к ведущему.",
        limit: day === 2 ? "Лимит вопросов исчерпан. Можно отправить итоговую версию." : "Лимит вопросов исчерпан. Продолжите обсуждение в команде.",
      }[data.result] || "");
  }

  async function refresh() {
    try {
      applyConversation(await exchange());
    } catch {
      showStatus("Не удалось обновить канал. Попробуйте ещё раз.");
    }
  }

  window.addEventListener("gameai:agent-ready", ({detail}) => {
    previewQuery = detail;
    endpoint = `/api/agent${detail}`;
    refresh();
  });
  window.addEventListener("gameai:agent-phase", ({detail}) => {
    const changed = phase && (phase.day !== detail.day || phase.closed !== detail.closed);
    phase = detail;
    if (changed || detail.journalSteps > journalSteps || (detail.versionAccepted && !versionAccepted)) refresh();
  });
  window.addEventListener("gameai:finale-decided", refresh);

  const verdictNote = document.querySelector("#version-feedback");
  const retry = document.createElement("button");
  retry.type = "button";
  retry.textContent = "Повторить отправку";
  retry.hidden = true;
  button.after(retry);
  retry.onclick = () => form.requestSubmit();
  async function send(payload, focusTarget) {
    if (!payload.question || sending || closed) return;
    const activeButton = payload.action === "verdict" ? versionButton : button;
    const pendingLabel = payload.action === "verdict" ? "Агент сверяет версию…" : "Ждём ответ агента…";
    sending = button.disabled = versionButton.disabled = input.readOnly = version.readOnly = true;
    activeButton.dataset.pending = "";
    activeButton.textContent = pendingLabel;
    retry.hidden = true;
    const isVersion = payload.action === "verdict";
    if (isVersion) verdictNote.textContent = pendingLabel;
    showStatus(pendingLabel);
    try {
      const response = await exchange({
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({...payload, day_revision: phase?.dayRevision ?? 0}),
      });
      if (response.result === "offline") response.feedback = "Связь прервалась. Текст остался в поле. Повторите отправку.";
      applyConversation(response);
      retry.hidden = isVersion || response.result !== "offline";
      if (isVersion) verdictNote.textContent = response.result === "verified"
        ? "Версия зачтена. Прочитайте признание в окне агента и откройте лист дела."
        : response.feedback || response.messages.at(-1)?.content || "Уточните версию.";
      if (response.result === "verified") window.dispatchEvent(new Event("gameai:version-verified"));
      if (payload.action === "chat" && response.result === "ok" && input.value.trim() === payload.question) input.value = "";
    } catch {
      if (isVersion) verdictNote.textContent = "Связь прервалась. Отправьте объяснение ещё раз.";
      else retry.hidden = false;
      showStatus("Связь прервалась. Отправь вопрос ещё раз.");
    } finally {
      sending = button.disabled = versionButton.disabled = input.readOnly = version.readOnly = false;
      delete activeButton.dataset.pending;
      button.textContent = sendLabel;
      versionButton.textContent = versionLabel;
      if (!closed || !caseButton.hidden) {
        const target = focusTarget === version && versionAccepted ? caseButton : focusTarget;
        target.focus({preventScroll: true});
      }
    }
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    send({action: "chat", question: input.value.trim()}, input);
  });
  versionForm.addEventListener("submit", (event) => {
    event.preventDefault();
    send({action: "verdict", question: version.value.trim()}, version);
  });
  journalButton.addEventListener("click", () => document.querySelector('[data-launch="journal"]').click());
  caseButton.addEventListener("click", () => document.querySelector('[data-launch="notes"]').click());
}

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
  const references = document.querySelector("#version-references");
  const versionButton = versionForm.querySelector("button");
  const nextButton = document.querySelector("#agent-next-day");
  const journalButton = document.querySelector("#agent-open-journal");
  let endpoint = "/api/agent";
  let previewQuery = "";
  let journalUnlocked = false;
  let closed = false;
  let day = 0;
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
    if (data.journalUnlocked && !journalUnlocked) {
      journalUnlocked = true;
      journalButton.hidden = false;
      window.dispatchEvent(new CustomEvent("gameai:journal-unlocked", {detail: previewQuery}));
    }
    if (data.day < (phase?.day || day) || (data.day === day && closed && !data.closed)
        || (data.day === phase?.day && phase.closed && !data.closed)) return;
    day = data.day;
    closed = data.closed;
    form.hidden = closed;
    versionPanel.hidden = day !== 2 || closed || !journalUnlocked;
    if (day === 3) input.placeholder = "Например, что помогло бы проверить расход ресурсов?";
    showMessages(data.messages);
    showStatus(closed
      ? day === 2
        ? "Канал закрыт. После десятиминутного перерыва откроется третий день."
        : "Решение принято. Разговор с агентом завершён."
      : data.feedback || {
        busy: "У команды уже есть реплика в ожидании ответа.",
        limit: "Лимит сообщений пока исчерпан. Если журнал открыт, можно отправить итоговую версию.",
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
    nextButton.hidden = !detail.next;
    if (changed) refresh();
  });
  window.addEventListener("gameai:finale-decided", refresh);

  async function send(payload, focusTarget) {
    if (!payload.question || sending || closed) return;
    sending = button.disabled = versionButton.disabled = true;
    showStatus(payload.action === "verdict" ? "Агент сверяет версию с уликами…" : "Агент отвечает…");
    try {
      const response = await exchange({
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify(payload),
      });
      applyConversation(response);
      if (response.result === "verified") window.dispatchEvent(new Event("gameai:version-verified"));
      if (payload.action === "chat" && response.result === "ok" && input.value.trim() === payload.question) input.value = "";
    } catch {
      showStatus("Связь прервалась. Отправь вопрос ещё раз.");
    } finally {
      sending = button.disabled = versionButton.disabled = false;
      if (!closed) focusTarget.focus({preventScroll: true});
    }
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    send({action: "chat", question: input.value.trim()}, input);
  });
  versionForm.addEventListener("submit", (event) => {
    event.preventDefault();
    send({action: "verdict", question: version.value.trim(), references: references.value.trim()}, version);
  });
  journalButton.addEventListener("click", () => document.querySelector('[data-launch="journal"]').click());
}

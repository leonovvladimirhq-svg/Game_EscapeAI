"use strict";

{
  const transcript = document.querySelector("#agent-messages");
  const form = document.querySelector("#agent-form");
  const input = document.querySelector("#agent-question");
  const button = form.querySelector("button");
  const status = document.querySelector("#agent-status");
  let endpoint = "/api/agent";
  let previewQuery = "";
  let journalUnlocked = false;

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
      author.textContent = entry.role === "user" ? "Ваша команда" : "ИИ-агент";
      text.textContent = entry.content;
      item.append(author, text);
      return item;
    }));
    transcript.lastElementChild?.scrollIntoView({block: "nearest"});
  }

  async function exchange(options) {
    const response = await fetch(endpoint, options);
    if (!response.ok) throw new Error();
    const data = await response.json();
    if (data.journalUnlocked && !journalUnlocked) {
      journalUnlocked = true;
      window.dispatchEvent(new CustomEvent("gameai:journal-unlocked", {detail: previewQuery}));
    }
    return data;
  }

  window.addEventListener("gameai:agent-ready", async ({detail}) => {
    previewQuery = detail;
    endpoint = `/api/agent${detail}`;
    try {
      showMessages((await exchange()).messages);
    } catch {
      showStatus("Канал пока недоступен. Попробуй отправить вопрос ещё раз.");
    }
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const question = input.value.trim();
    if (!question || button.disabled) return;
    button.disabled = true;
    showStatus("Агент отвечает…");
    try {
      const response = await exchange({
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({question}),
      });
      showMessages(response.messages);
      showStatus(response.feedback || {
        busy: "У команды уже есть вопрос в ожидании ответа.",
        limit: "Лимит сообщений пока исчерпан. Продолжите работу с уликами.",
      }[response.result] || "");
      if (response.result === "ok" && input.value.trim() === question) input.value = "";
    } catch {
      showStatus("Связь прервалась. Отправь вопрос ещё раз.");
    } finally {
      button.disabled = false;
      input.focus();
    }
  });
}

"use strict";

const preview = Number(document.body.dataset.preview);
const endpoint = "/api/trader/chat" + (preview ? `?preview=${preview}` : "");
const chat = document.querySelector("#team-chat");
const status = document.querySelector("#chat-status");
const teamLabel = document.querySelector("#chat-team");
const messages = document.querySelector("#chat-messages");
const empty = document.querySelector("#chat-empty");
const form = document.querySelector("#chat-form");
const input = document.querySelector("#chat-input");
const send = form.querySelector("button");
let latest = 0;
let refreshInProgress = false;

async function requestChat(options) {
  const response = await fetch(endpoint, options);
  if (!response.ok) throw new Error();
  return response.json();
}

function showChat(state, scrollToEnd = false) {
  chat.hidden = !state.team;
  status.hidden = Boolean(state.team);
  if (!state.team) {
    messages.replaceChildren();
    latest = 0;
    status.textContent = "Чтобы писать в чат, укажите название команды и примите дело на рабочем столе.";
    return;
  }
  teamLabel.textContent = `Ваша команда — «${state.team}»`;
  empty.hidden = Boolean(state.messages.length);
  const isAtEnd = messages.scrollHeight - messages.scrollTop - messages.clientHeight < 24;
  for (const entry of state.messages) {
    if (entry.id <= latest) continue;
    const item = document.createElement("li");
    const author = document.createElement("strong");
    const text = document.createElement("p");
    author.textContent = entry.nickname;
    text.textContent = entry.body;
    item.append(author, text);
    messages.append(item);
    latest = entry.id;
  }
  while (messages.children.length > 50) messages.firstElementChild.remove();
  if (isAtEnd || scrollToEnd) messages.scrollTop = messages.scrollHeight;
}

async function refreshChat() {
  if (refreshInProgress || send.disabled || document.hidden) return;
  refreshInProgress = true;
  try {
    showChat(await requestChat());
  } catch {
    status.textContent = "Не удалось обновить чат. Пробуем снова…";
    status.hidden = false;
  } finally {
    refreshInProgress = false;
  }
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const text = input.value.trim();
  if (!text || send.disabled) return;
  send.disabled = true;
  try {
    const state = await requestChat({
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: text }),
    });
    showChat(state, true);
    if (state.result === "ok") {
      if (input.value.trim() === text) input.value = "";
      input.focus();
    } else if (state.result === "invalid_message") {
      status.textContent = "Длина сообщения — до 250 знаков.";
      status.hidden = false;
    }
  } catch {
    status.textContent = "Сообщение не отправилось. Попробуйте ещё раз.";
    status.hidden = false;
  } finally {
    send.disabled = false;
  }
});

refreshChat();
setInterval(refreshChat, 3000);
document.addEventListener("visibilitychange", refreshChat);

"use strict";

const login = document.querySelector("#host-login");
const input = document.querySelector("#host-code");
const panel = document.querySelector("#host-panel");
const status = document.querySelector("#host-status");
const mode = document.querySelector("#host-mode");
const next = document.querySelector("#host-next");
const reset = document.querySelector("#host-reset");
const requests = document.querySelector("#host-requests");
const teams = document.querySelector("#host-teams");
let code = "";
let state;
let signature = "";
let busy = false;

function show(message) {
  status.textContent = message;
  status.hidden = !message;
}

function button(text, action, data, disabled = false) {
  const control = document.createElement("button");
  control.type = "button";
  control.textContent = text;
  control.disabled = disabled;
  control.addEventListener("click", () => request(action, data));
  return control;
}

function entry(label, ...controls) {
  const item = document.createElement("li");
  const title = document.createElement("strong");
  title.textContent = label;
  const actions = document.createElement("div");
  actions.className = "host-actions";
  actions.append(...controls);
  item.append(title, actions);
  return item;
}

function render(updated) {
  state = updated;
  next.disabled = !state.next_ready;
  next.hidden = mode.value === "preview";
  document.querySelector("#host-session").textContent = `Сессия ${state.round} · день ${state.day}`;
  reset.textContent = mode.value === "preview" ? "Сбросить прогон" : "Сбросить игру";
  document.querySelector("#requests-empty").hidden = Boolean(state.pending.length);
  document.title = state.pending.length ? `(${state.pending.length}) Ведущий — Побег ИИ` : "Ведущий — Побег ИИ";
  const nextSignature = JSON.stringify([mode.value, state.round, state.pending, state.teams]);
  if (nextSignature === signature) return;
  signature = nextSignature;
  requests.replaceChildren(...state.pending.map((item) => entry(
    `«${item.nickname}» · ${item.title}`,
    button("Открыть команде", "host-approve", {team: item.team, product: item.product}),
  )));
  teams.replaceChildren(...state.teams.map((team) => entry(`«${team.nickname}»`,
    button(team.rewards.includes("post") ? "Пост засчитан" : "+1 за пост",
      "host-award", {team: team.team, source: "post"}, team.rewards.includes("post")),
    button(team.rewards.includes("photo") ? "Фото-улика засчитана" : "+1 за фото-улику",
      "host-award", {team: team.team, source: "photo"}, team.rewards.includes("photo")),
  )));
}

async function request(action, data) {
  if (!code || busy || (data && !state)) return;
  busy = true;
  const activeMode = mode.value;
  try {
    const options = {headers: {Authorization: `Bearer ${code}`}};
    if (data) {
      options.method = "POST";
      options.headers["Content-Type"] = "application/json";
      options.body = JSON.stringify({...data, round: state.round});
    }
    const response = await fetch(`/api/trader/${action}${activeMode === "preview" ? "?preview=1" : ""}`, options);
    if (response.status === 403) {
      code = "";
      login.hidden = false;
      panel.hidden = true;
      show("Код не подошёл.");
      return;
    }
    if (!response.ok) throw new Error();
    const updated = await response.json();
    if (mode.value !== activeMode) return;
    render(updated);
    login.hidden = true;
    panel.hidden = false;
    if (!data) return;
    show({
      opened: "Предмет открыт этой команде.",
      rewarded: "Команда получила планку ОЗУ.",
      already_rewarded: "Эта награда уже выдана.",
      session_changed: "Сессия уже сменилась. Проверьте текущий список.",
      unavailable: "Запрос уже обработан или команда вышла из сессии.",
      day_not_ready: "Дождитесь, пока у команд закончится ночь.",
    }[updated.result] ?? "Готово.");
  } catch {
    show("Связь с сервером прервалась. Попробуйте ещё раз.");
  } finally {
    busy = false;
    if (mode.value !== activeMode) request("host-state");
  }
}

login.addEventListener("submit", (event) => {
  event.preventDefault();
  code = input.value.trim();
  input.value = "";
  show("");
  request("host-state");
});
mode.addEventListener("change", () => {
  state = undefined;
  next.disabled = true;
  requests.replaceChildren();
  teams.replaceChildren();
  show("");
  request("host-state");
});
next.addEventListener("click", () => request("host-next", {}));
reset.addEventListener("click", () => {
  if (confirm("Начать новую сессию? Прогресс текущей сессии станет недоступен.")) request("host-reset", {});
});
setInterval(() => request("host-state"), 2000);

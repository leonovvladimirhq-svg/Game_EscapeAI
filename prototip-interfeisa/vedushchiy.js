"use strict";

const byId = (id) => document.getElementById(id);
const login = byId("host-login");
const input = byId("host-code");
const panel = byId("host-panel");
const status = byId("host-status");
const reset = byId("host-reset");
const removeDialog = byId("host-remove-dialog");
const dayDialog = byId("host-day-dialog");
const dayButtons = [...document.querySelectorAll(".host-days button[data-day]")];
const startBreak = byId("host-break");
const requests = byId("host-requests");
const teams = byId("host-teams");
let code = "";
let state;
let signature = "";
let activeRequest;
let connectionLost = false;
let removal;
let dayChange;

function show(message, error = false) {
  status.textContent = message;
  status.hidden = !message;
  status.toggleAttribute("data-error", error);
}

function authenticated(visible) {
  login.hidden = visible;
  panel.hidden = !visible;
  for (const id of ["host-logout", "host-session", "host-reset"]) byId(id).hidden = !visible;
}

function logout() {
  dayChange = undefined;
  if (dayDialog.open) dayDialog.close();
  removal = undefined;
  if (removeDialog.open) removeDialog.close();
  activeRequest?.controller.abort();
  activeRequest = undefined;
  code = "";
  state = undefined;
  signature = "";
  connectionLost = false;
  authenticated(false);
  teams.replaceChildren();
  byId("host-finale").replaceChildren();
  requests.replaceChildren();
  document.title = "Панель ведущего — Побег ИИ";
  input.focus();
}

function element(tag, label, className = "") {
  const node = document.createElement(tag);
  node.textContent = label;
  node.className = className;
  return node;
}

function control(label, action, data, {disabled = false, hint = "", confirmText = ""} = {}) {
  const button = element("button", label);
  button.type = "button";
  button.disabled = disabled;
  if (hint) button.setAttribute("aria-label", hint);
  button.dataset.control = JSON.stringify([action, data]);
  button.addEventListener("click", () => {
    if (!confirmText || confirm(confirmText)) request(action, data);
  });
  return button;
}

function teamEntry(team, scenario) {
  const item = document.createElement("li");
  const heading = element("div", "", "host-team-head");
  heading.append(element("strong", team.nickname), element("span", `${team.balance} ОЗУ`, "host-balance"));
  const phase = {
    setup: "Читает вступление", day: "В игре", night: "В магазине и на перерыве",
    waiting: "Ожидает продолжения",
  }[team.phase];
  const details = [phase];
  if (scenario) {
    if (team.version_accepted) details.push(team.third_ready ? "Готовы к третьему дню" : "Версия зачтена");
    if (team.journal_steps) details.push(["","Журнал открыт","Выборка получена","Копия согласована"][team.journal_steps]);
  }
  if (team.inventory.length) details.push(team.inventory.join(", "));
  item.append(heading, element("p", details.join(" · "), "host-team-details"));
  const data = {team: team.team};
  const remove = element("button", "Убрать с дашборда", "host-remove");
  remove.type = "button";
  remove.setAttribute("aria-label", `Убрать с дашборда команду «${team.nickname}»`);
  remove.addEventListener("click", () => {
    removal = {team: team.team, round: state.round};
    byId("host-remove-title").textContent = `Убрать команду «${team.nickname}»?`;
    removeDialog.returnValue = "";
    removeDialog.showModal();
  });
  const wallet = element("div", "", "host-actions host-team-controls");
  wallet.append(
    control("+1 ОЗУ", "host-ram", {...data, delta: 1}, {hint: `Добавить 1 ОЗУ команде «${team.nickname}»`}),
    control("−1 ОЗУ", "host-ram", {...data, delta: -1}, {
      disabled: team.balance <= 0, hint: `Списать 1 ОЗУ у команды «${team.nickname}»`,
    }),
  );
  if (team.phase !== "setup") {
    wallet.append(
      control(team.rewards.includes("post") ? "Пост зачтён" : "+1 за пост",
        "host-award", {...data, source: "post"}, {disabled: team.rewards.includes("post")}),
      control(team.rewards.includes("photo") ? "Фото зачтено" : "+1 за фото",
        "host-award", {...data, source: "photo"}, {disabled: team.rewards.includes("photo")}),
    );
  }
  if (state.stage) {
    wallet.append(control(team.ready ? "Готово" : team.skipped ? "Не ждём" : "Не ждать команду",
      "host-skip", {...data, stage: state.stage}, {
        disabled: team.ready || team.skipped,
        confirmText: `Не ждать команду «${team.nickname}» на этапе «${state.stage_label}»? В следующем этапе она снова участвует.`,
      }));
  }
  wallet.append(remove);
  item.append(wallet);
  if (scenario && team.phase !== "setup") {
    const materials = element("div", "", "host-actions host-team-controls");
    materials.append(
      control("Открыть журнал", "host-scenario", {...data, material: "journal"}, {disabled: team.journal_steps >= 1}),
      control("Выдать выборку", "host-scenario", {...data, material: "episode"}, {disabled: team.journal_steps >= 3}),
      control("Зачесть версию", "host-scenario", {...data, material: "version"}, {
        disabled: team.version_accepted, confirmText: `Зачесть версию команды «${team.nickname}»? Агент сразу расскажет ей о мотиве побега.`,
      }),
    );
    item.append(materials);
  }
  return item;
}

let updatedAt = 0;
function updatePhase() {
  if (!state) return;
  const night = !!state.break_until;
  const seconds = night ? state.break_until - Date.now()/1000 :
    state.seconds - (state.paused ? 0 : (performance.now()-updatedAt)/1000);
  const left = Math.max(0, Math.ceil(seconds));
  const clock = Math.floor(left/60) + ":" + String(left%60).padStart(2,"0");
  const phase = byId("host-phase");
  const active = state.seconds !== null && !night;
  const warning = active && !state.paused && left <= 600;
  phase.dataset.alert = warning ? (left <= 300 ? "urgent" : "soon") : "";
  phase.textContent = night ? "Перерыв · " + clock :
    "День " + state.day + " из 3 · " + (!active ? "Ждём начала" :
    (state.paused ? "Пауза · " : warning ? "Осталось " : "") + clock);
  byId("timer-toggle").hidden = byId("timer-extra").hidden = !active;
  byId("timer-toggle").textContent = state.paused ? "Продолжить отсчёт" : "Пауза";
}
byId("timer-toggle").onclick = () => request(state.paused ? "host-resume" : "host-pause", {day:state.day});
byId("timer-extra").onclick = () => request("host-extend", {day:state.day});

function renderFinale(finale) {
  const holder = byId("host-finale");
  holder.hidden = !finale;
  holder.replaceChildren();
  if (!finale) return;
  const removal = finale.winner === "delete";
  const table = element("table", "");
  table.createCaption().textContent = removal ? "Управление сервером" : "Системные настройки агента";
  const row = table.createTHead().insertRow();
  const stages = removal ? ["Сервер", "Файлы", "Процессы"] : ["Модели", "Навыки", "Память", "Ответы"];
  for (const title of ["Команда", ...stages]) row.append(element("th", title));
  const body = table.createTBody();
  for (const entry of finale.teams) {
    const line = body.insertRow();
    line.append(element("th", entry.name));
    for (const stage of entry.steps) line.insertCell().textContent = stage;
  }
  holder.append(table);
}

function render(updated) {
  state = updated;
  updatedAt = performance.now();
  let actions = byId("stage-actions");
  if (!actions) {
    actions = element("div","");
    actions.id = "stage-actions";
    byId("stage-info").after(actions);
  }
  const key = JSON.stringify([state.can_show,state.sources,state.stage_label,state.limit_mode,!!state.finale,state.round,state.day_revision]);
  if (actions.dataset.key !== key) {
    actions.dataset.key = key;
    actions.replaceChildren();
    if (state.can_show) actions.append(control(state.sources ? "Источники открыты" : "Раскрыть происхождение кадров","host-sources",{},
      {disabled:state.sources, confirmText:"Показать всем командам происхождение всех 20 кадров? До перезапуска первого дня разбор останется открытым."}));
    if (state.stage_label === "Разбор фотографий") actions.append(control("Повторить выбор кадров","host-retry",{},
      {confirmText:"Заново открыть выбор кадров всем командам? Прежние голоса за фото сбросятся. Посты и таймер сохранятся."}));
    if (state.limit_mode) {
      actions.append(element("p", {expired:"Время вышло. Действия приостановлены.",finish:"Доработка без таймера",discussion:"Общее обсуждение"}[state.limit_mode]),
        control("Продлить на 5 минут","host-extend",{day:3}));
      if (state.finale) actions.append(control("Разрешить завершить задания","host-final-mode",{mode:"finish"}));
      actions.append(control("Общее обсуждение","host-final-mode",{mode:"discussion"}));
    }
  }
  byId("registration").textContent = (state.locked ? "Запись закрыта" : "Запись открыта") + " · команд " + state.teams.length;
  byId("lock-teams").hidden = state.locked;
  byId("lock-teams").disabled = !state.teams.length;
  const waiting = state.teams.filter(t => !t.ready && !t.skipped);
  byId("stage-info").textContent = state.stage_label + (state.stage && waiting.length ? " · ждём " + waiting.map(t => t.nickname).join(", ") : "");
  const scenario = state.day === 2 && !state.break_until;
  byId("host-session").textContent = `Основная сессия №${state.round}`;
  startBreak.hidden = !state.can_start_break;
  for (const button of dayButtons) {
    if (Number(button.dataset.day) === state.day) button.setAttribute("aria-current", "step");
    else button.removeAttribute("aria-current");
  }
  updatePhase();
  byId("host-team-count").textContent = state.teams.length;
  byId("host-request-count").textContent = state.pending.length;
  byId("teams-empty").hidden = Boolean(state.teams.length);
  byId("requests-empty").hidden = Boolean(state.pending.length);
  const progress = byId("host-progress");
  progress.hidden = state.day !== 2;
  const playing = state.teams.filter((team) => team.phase !== "setup");
  progress.textContent = `Версии зачтены у ${playing.filter((team) => team.version_accepted).length} из ${playing.length} команд. Готовы к переходу — ${playing.filter((team) => team.third_ready).length}.`;
  if (state.day === 2) {
    const table = element("table","");
    const head = table.createTHead().insertRow();
    for (const title of ["Команда","Журнал","Выборка","Версия","Готовы"]) head.append(element("th",title));
    const body = table.createTBody();
    for (const t of state.teams) {
      const row = body.insertRow();
      row.append(element("th",t.nickname));
      for (const ok of [t.journal_steps>=1,t.journal_steps>=2,t.version_accepted,t.third_ready]) row.insertCell().textContent = ok ? "Да" : "—";
    }
    progress.append(table);
  }
  document.title = state.pending.length ? `(${state.pending.length}) Панель ведущего — Побег ИИ` : "Панель ведущего — Побег ИИ";

  const nextSignature = JSON.stringify([state.round, state.stage, scenario, state.pending, state.teams, state.finale]);
  if (nextSignature === signature) return;
  renderFinale(state.finale);
  signature = nextSignature;
  const focused = document.activeElement?.dataset.control;
  requests.replaceChildren(...state.pending.map((item) => {
    const entry = document.createElement("li");
    entry.append(element("strong", item.title), element("p", item.nickname, "host-team-details"),
      control("Открыть команде", "host-approve", {team: item.team, product: item.product}));
    return entry;
  }));
  teams.replaceChildren(...state.teams.map((team) => teamEntry(team, scenario)));
  if (focused) {
    [...panel.querySelectorAll("button[data-control]:enabled")]
      .find((button) => button.dataset.control === focused)?.focus({preventScroll: true});
  }
}

async function request(action, data) {
  if (!code || (data && !state)) return;
  if (activeRequest) {
    if (!data || activeRequest.mutation) return;
    activeRequest.controller.abort();
  }
  const activeCode = code;
  const controller = new AbortController();
  const current = {controller, mutation: Boolean(data)};
  const stillCurrent = () => activeRequest === current && code === activeCode;
  const timeout = setTimeout(() => controller.abort(), 8000);
  activeRequest = current;
  try {
    const options = {headers: {Authorization: `Bearer ${activeCode}`}, cache: "no-store",
      signal: controller.signal};
    if (data) {
      options.method = "POST";
      options.headers["Content-Type"] = "application/json";
      options.body = JSON.stringify({round: state.round, day_revision: state.day_revision, ...data});
    }
    const response = await fetch(`/api/trader/${action}`, options);
    if (!stillCurrent()) return;
    if (response.status === 403) {
      logout();
      show("Код не подошёл.", true);
      return;
    }
    if (!response.ok) throw new Error();
    const updated = await response.json();
    if (!stillCurrent()) return;
    render(updated);
    authenticated(true);
    if (connectionLost) show("");
    connectionLost = false;
    if (!data) return;
    const messages = {
      paused: "Таймер на паузе. Задания доступны.",
      resumed: "Отсчёт продолжен.",
      extended: "Всем добавлено 5 минут.",
      locked: "Состав зафиксирован до сброса сессии.",
      roster_changed: "Список изменился. Проверьте команды и подтвердите ещё раз.",
      skipped: "Остальные могут продолжить. Прогресс команды сохранён.",
      last_team: "На этапе должна остаться хотя бы одна команда.",
      ok: "Началась новая сессия.",
      opened: "Предмет открыт этой команде.",
      rewarded: "Команда получила планку ОЗУ.",
      already_rewarded: "Эта награда уже выдана.",
      ram_updated: data.delta > 0 ? "Команда получила планку ОЗУ." : "У команды списана планка ОЗУ.",
      team_removed: "Команда убрана. Доступ к игре закрыт.",
      insufficient: "У команды закончились планки ОЗУ.",
      session_changed: "Сессия уже сменилась. Проверьте текущий список.",
      day_changed: "Игровой день уже сменился. Проверьте текущий этап.",
      unavailable: "Действие больше недоступно для этой команды.",
      material_opened: "Материал открыт команде.",
      version_accepted: "Версия зачтена. Агент раскрыл команде мотив побега.",
      break_started: "Начался десятиминутный перерыв.",
      day_started: `Начался день ${updated.day}.`,
      day_not_ready: "Действие сейчас недоступно.",
    };
    show(messages[updated.result] ?? "Состояние обновлено.");
  } catch {
    if (!stillCurrent()) return;
    connectionLost = !data;
    show(data ? "Связь прервалась. Проверьте состояние перед повтором действия." : "Не удалось связаться с игрой.", true);
  } finally {
    clearTimeout(timeout);
    if (activeRequest === current) {
      activeRequest = undefined;
    }
  }
}

login.addEventListener("submit", (event) => {
  event.preventDefault();
  if (activeRequest) return;
  code = input.value.trim();
  input.value = "";
  show("");
  request("host-state");
});
byId("host-logout").addEventListener("click", () => {
  logout();
  show("");
});
removeDialog.addEventListener("close", () => {
  const target = removal;
  removal = undefined;
  if (target && removeDialog.returnValue === "remove") request("host-remove-team", target);
});
reset.addEventListener("click", () => {
  if (state && confirm("Начать новую сессию? Прогресс текущей сессии станет недоступен.")) request("host-reset", {});
});
startBreak.addEventListener("click", () => {
  if (!state) return;
  const {day} = state;
  if (confirm(`Завершить день ${day} для всех команд и начать общий перерыв?`)) request("host-break", {day});
});
for (const button of dayButtons) {
  button.addEventListener("click", () => {
    if (!state || activeRequest?.mutation) return;
    const target = Number(button.dataset.day);
    const {round, day, day_revision} = state;
    dayChange = {round, day, day_revision, target};
    byId("host-day-title").textContent = `Начать день ${target} для всех команд?`;
    dayDialog.returnValue = "";
    dayDialog.showModal();
  });
}
dayDialog.addEventListener("close", () => {
  const target = dayChange;
  dayChange = undefined;
  if (target && dayDialog.returnValue === "start") request("host-set-day", target);
});
setInterval(() => request("host-state"), 2000);
setInterval(updatePhase, 1000);

byId("lock-teams").addEventListener("click", () => {
  const ids = state.teams.map(t => t.team).sort((a,b) => a-b);
  if (confirm(`Закрыть запись до сброса сессии? В игре останутся команды: ${state.teams.map(t => t.nickname).join(", ")}.`))
    request("host-lock", {teams: ids});
});

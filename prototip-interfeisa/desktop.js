"use strict";

const workspace = document.querySelector(".workspace");
const desktopButton = document.querySelector(".show-desktop");
const desktopLabel = desktopButton.querySelector(".show-desktop-label");
const discovery = workspace.querySelector("[data-discovery]");
const discoveryEntry = workspace.querySelector("[data-discovery-entry]");
const discoveryDocument = document.querySelector("#discovery-document");
const toast = workspace.querySelector(".toast");
const compact = window.matchMedia("(max-width: 800px)");

const windows = [...workspace.querySelectorAll("[data-window]")].map((element) => {
  const key = element.dataset.window;

  return {
    key,
    element,
    launcher: document.querySelector(`[data-launch="${key}"]`),
    bar: element.querySelector(".window-bar"),
    maximizeButton: element.querySelector('[data-action="maximize"]'),
    title: element.querySelector("h2").textContent,
    state: element.hidden ? "closed" : "open",
    maximized: false,
  };
});

const evidence = windows.find((entry) => entry.key === "evidence");
const stacking = [...windows].reverse();
let activeWindow = windows[0];
let desktopSnapshot = null;
let toastTimeout;
let helpArchived = false;
let agentDeleted = false;

function renderState() {
  stacking.forEach((entry, index) => {
    const isActive = entry === activeWindow;
    const visible = entry.state === "open";
    entry.element.style.zIndex = index + 3;
    entry.element.hidden = !visible;
    entry.element.classList.toggle("is-active", isActive);
    entry.element.classList.toggle("is-maximized", entry.maximized);
    entry.element.inert = visible && compact.matches && !isActive;

    entry.launcher.dataset.state = entry.state;
    entry.launcher.setAttribute("aria-pressed", String(isActive));
    const actions = {
      closed: "Открыть",
      minimized: "Вернуть",
      open: isActive ? "Свернуть" : "Вывести вперёд",
    };
    entry.launcher.title = `${actions[entry.state]} окно «${entry.title}»`;

    const maximizeAction = entry.maximized ? "Вернуть размер окна" : "Развернуть окно";
    entry.maximizeButton.title = maximizeAction;
    entry.maximizeButton.setAttribute("aria-label", `${maximizeAction} «${entry.title}»`);
    entry.maximizeButton.setAttribute("aria-pressed", String(entry.maximized));
    entry.maximizeButton.textContent = entry.maximized ? "❐" : "□";
  });

  discovery.hidden = helpArchived || evidence.state === "open";
  desktopButton.setAttribute("aria-pressed", String(Boolean(desktopSnapshot)));
  desktopButton.title = desktopSnapshot ? "Вернуть окна" : "Показать стол";
  desktopButton.setAttribute("aria-label", desktopButton.title);
  desktopLabel.textContent = desktopButton.title;
}

function activate(entry, { focus = false } = {}) {
  if (entry !== activeWindow) {
    stacking.splice(stacking.indexOf(entry), 1);
    stacking.push(entry);
    activeWindow = entry;
    renderState();
  }
  if (focus) entry.element.focus({ preventScroll: true });
}

function restore(entry) {
  desktopSnapshot = null;
  entry.state = "open";
  activate(entry, { focus: true });
  fitMovedWindow(entry);
}

function hideWindow(entry, nextState) {
  entry.state = nextState;
  if (nextState === "closed") {
    entry.maximized = false;
    for (const property of ["left", "top", "width", "height", "right", "bottom"]) {
      entry.element.style.removeProperty(property);
    }
  }
  activeWindow = [...stacking].reverse().find((item) => item.state === "open");
  renderState();
  entry.launcher.focus({ preventScroll: true });
}

function toggleDesktop() {
  if (desktopSnapshot) {
    for (const entry of desktopSnapshot) entry.state = "open";
    activeWindow = desktopSnapshot.at(-1);
    desktopSnapshot = null;
  } else {
    const open = stacking.filter((entry) => entry.state === "open");
    if (!open.length) return;
    desktopSnapshot = open;
    for (const entry of open) entry.state = "minimized";
    activeWindow = undefined;
  }
  renderState();
  for (const entry of windows) fitMovedWindow(entry);
}

function fitWindow(entry, left, top) {
  const { element } = entry;
  const width = Math.min(element.offsetWidth, workspace.clientWidth);
  const height = Math.min(element.offsetHeight, workspace.clientHeight);

  Object.assign(element.style, {
    left: `${Math.max(0, Math.min(left, workspace.clientWidth - width))}px`,
    top: `${Math.max(0, Math.min(top, workspace.clientHeight - height))}px`,
    width: `${width}px`,
    height: `${height}px`,
    right: "auto",
    bottom: "auto",
  });
}

function fitMovedWindow(entry) {
  const { element } = entry;
  if (!compact.matches && entry.state === "open" && !entry.maximized && element.style.left) {
    fitWindow(entry, element.offsetLeft, element.offsetTop);
  }
}

for (const entry of windows) {
  const { element, launcher, bar } = entry;
  launcher.addEventListener("click", () => {
    if (entry.state === "open" && activeWindow === entry) {
      hideWindow(entry, "minimized");
    } else {
      restore(entry);
    }
  });

  element.addEventListener("pointerdown", () => activate(entry));
  element.addEventListener("focusin", () => activate(entry));
  bar.addEventListener("click", (event) => {
    const action = event.target.closest("[data-action]")?.dataset.action;
    switch (action) {
      case "minimize":
        hideWindow(entry, "minimized");
        break;
      case "close":
        hideWindow(entry, "closed");
        break;
      case "maximize":
        entry.maximized = !entry.maximized;
        if (!entry.maximized && element.style.left) {
          element.classList.remove("is-maximized");
          fitWindow(entry, element.offsetLeft, element.offsetTop);
        }
        renderState();
        break;
    }
  });

  let drag;
  bar.addEventListener("pointerdown", (event) => {
    if (event.button !== 0 || event.target.closest("button") || entry.maximized || compact.matches) return;
    bar.setPointerCapture(event.pointerId);
    drag = {
      pointerId: event.pointerId,
      x: event.clientX - element.offsetLeft,
      y: event.clientY - element.offsetTop,
    };
  });

  bar.addEventListener("pointermove", (event) => {
    if (drag?.pointerId !== event.pointerId) return;
    fitWindow(entry, event.clientX - drag.x, event.clientY - drag.y);
  });

  bar.addEventListener("lostpointercapture", () => { drag = undefined; });
}

new ResizeObserver(() => {
  renderState();
  for (const entry of windows) fitMovedWindow(entry);
}).observe(workspace);

function setTab(selected, tabList) {
  for (const button of tabList.querySelectorAll('[role="tab"]')) {
    const isSelected = button === selected;
    button.setAttribute("aria-selected", String(isSelected));
    button.tabIndex = isSelected ? 0 : -1;
    const panel = document.getElementById(button.getAttribute("aria-controls"));
    panel.hidden = !isSelected;
  }
}

for (const tabList of workspace.querySelectorAll('[role="tablist"]')) {
  tabList.addEventListener("click", (event) => {
    const button = event.target.closest('[role="tab"]');
    if (button) setTab(button, tabList);
  });

  tabList.addEventListener("keydown", (event) => {
    const tabs = [...tabList.querySelectorAll('[role="tab"]')];
    const index = tabs.indexOf(event.target);
    if (index === -1) return;
    const vertical = tabList.getAttribute("aria-orientation") === "vertical";
    const previousKey = vertical ? "ArrowUp" : "ArrowLeft";
    const nextKey = vertical ? "ArrowDown" : "ArrowRight";
    const destinations = {
      [previousKey]: (index + tabs.length - 1) % tabs.length,
      [nextKey]: (index + 1) % tabs.length,
      Home: 0,
      End: tabs.length - 1,
    };
    if (!Object.hasOwn(destinations, event.key)) return;
    event.preventDefault();
    const selected = tabs[destinations[event.key]];
    setTab(selected, tabList);
    selected.focus();
  });
}

function showToast(message) {
  toast.textContent = message;
  toast.hidden = false;
  clearTimeout(toastTimeout);
  toastTimeout = setTimeout(() => { toast.hidden = true; }, 5000);
}

desktopButton.addEventListener("click", toggleDesktop);
renderState();

const intro = document.querySelector("#intro");
const welcome = document.querySelector("#welcome");
const letter = document.querySelector("#case-letter");
const desktop = document.querySelector(".desktop");
const countdown = document.querySelector("#day-countdown");
const phaseLabel = document.querySelector("#day-phase");
const clockLabel = document.querySelector(".clock-label");
const acceptCase = document.querySelector("#accept-case");
const startError = document.querySelector("#start-error");
const shopOpen = document.querySelector("#shop-open");
const shopClosed = document.querySelector("#shop-closed");


const ageForm = document.querySelector("#age-form");
const ageMessage = document.querySelector("#age-message");
const askMerchant = document.querySelector("#ask-merchant");
const ageQuestion = document.querySelector("#merchant-question");
const purchaseMessage = document.querySelector("#purchase-message");
const buyButtons = [...document.querySelectorAll("[data-buy]")];
const inventoryWindow = windows.find((entry) => entry.key === "inventory");
const inventoryItems = document.querySelector("#inventory-items");
const inventoryEmpty = document.querySelector("#inventory-empty");
const inventoryStatus = document.querySelector("#inventory-status");
const itemPanel = document.querySelector("#inventory-content");
const itemTitle = document.querySelector("#item-title");
const itemBody = document.querySelector("#item-body");
const welcomeForm = document.querySelector("#welcome-form");
const welcomeButton = document.querySelector("#accept-welcome");
const teamName = document.querySelector("#team-name");
const desktopTeam = document.querySelector("#desktop-team");
const ramCount = document.querySelector("#ram-count");
const introTeamMenu = intro.querySelector(".team-menu");
const introBrandMark = intro.querySelector(".brand > .brand-mark");
const teamError = document.querySelector("#team-error");
const preview = {magazin: 1, agent: 2}[new URLSearchParams(location.search).get("proverka")] || 0;
const previewQuery = preview ? `?preview=${preview}` : "";
const agentWindow = windows.find((entry) => entry.key === "agent");
let agentIntroduced = false;
let agentPhaseKey = "";
const networkError = "Связь с сервером прервалась. Попробуй ещё раз.";
const ageSuccess = "Точно, 67! Спасибо, что напомнили. Вы получили планку ОЗУ!";
let team;
let phaseDeadline = null;
let requestInProgress = false;
let refreshInProgress = false;
let pendingTraderWrites = 0;
let stateVersion = 0;
let eventHead;
let inventoryState = "";
let pollTimer;
let clockTimer;
let returningToWelcome = false;

function message(element, value) {
  element.textContent = value;
  element.hidden = !value;
}

function renderClock() {
  if (!team) return;
  const ends = phaseDeadline === null ? null : phaseDeadline - performance.now();
  const remaining = team.paused ? Math.ceil(team.remaining) : ends === null ? null : Math.max(0, Math.ceil(ends / 1000));
  const night = team.phase === "night" && (remaining === null || remaining > 0);
  const day = team.phase === "day";
  const reviewing = day && team.day === 2 && remaining === 0;
  const label = reviewing ? "Разбор версии" : day ? "До конца дня" : "До конца ночи";
  const afterNight = team.auto_next_day ? `Переход к дню ${team.day + 1}` :
    !preview && team.day === 1 ? "Завершите расследование" : "Ожидание";
  phaseLabel.textContent = preview === 1 ? "Проверка" : day ? `День ${team.day} из 3` :
    night ? `Ночь ${team.day}` : team.day === 3 ? "День 3 · подведение итогов" : afterNight;
  if (team.paused) phaseLabel.textContent = "День " + team.day + " · пауза таймера";
  clockLabel.textContent = label;
  countdown.setAttribute("aria-label", label);
  const clockHidden = remaining === null || (!day && !night) || reviewing;
  if (reviewing) phaseLabel.textContent = "День 2 · разбор версии";
  countdown.parentElement.hidden = clockHidden;
  if (!clockHidden) {
    const minutes = String(Math.floor(remaining / 60)).padStart(2, "0");
    const seconds = String(remaining % 60).padStart(2, "0");
    countdown.textContent = `${minutes}:${seconds}`;
  }
  shopOpen.hidden = !night;
  shopClosed.hidden = night;
  shopClosed.textContent = day ? "Магазин открывается ночью, после окончания дня." :
    "Торговец закрыл магазин до следующей ночи.";
}

function updateTrader(state) {
  if (returningToWelcome) return;
  const previous = team;
  team = state.team;
  if (previous && team && previous.day_revision !== team.day_revision) {
    returningToWelcome = true;
    clearInterval(pollTimer);
    clearInterval(clockTimer);
    location.reload();
    return;
  }
  teamName.readOnly = Boolean(team?.nickname);
  introTeamMenu.hidden = !teamName.readOnly;
  introBrandMark.hidden = teamName.readOnly;
  if (team?.nickname) {
    teamName.value = team.nickname;
    desktopTeam.textContent = `Команда «${team.nickname}»`;
    desktopTeam.title = desktopTeam.textContent;
  }
  if (!team) {
    if (previous || !desktop.hidden) {
      returningToWelcome = true;
      clearInterval(pollTimer);
      clearInterval(clockTimer);
      location.replace("/");
    }
    return;
  }
  notesRound = state.round;
  if (!previous) notes.value = team.notes || "";
  updateDossier();
  const frame = document.querySelector(".messenger-frame");
  if (team.dossier.sources && previous && !previous.dossier.sources) {
    showToast("Ведущий открыл происхождение кадров. Разбор доступен в «Уликах».");
    if (frame.contentWindow?.location.pathname === "/messenger/gallery") frame.src = "/messenger/gallery" + previewQuery;
  }
  if (previous && (previous.day !== team.day || previous.phase !== team.phase) && previous.phase !== "setup") {
    const current = frame.contentWindow?.location.pathname;
    if (current?.startsWith("/messenger") && current !== "/messenger/teams") frame.contentWindow.location.reload();
  }
  updateHelp();
  frame.contentWindow?.postMessage({events:state.events}, location.origin);
  phaseDeadline = team.remaining === null ? null : performance.now() + team.remaining * 1000;
  renderClock();
  syncAgentWindow();
  const balance = String(team.balance);
  if (ramCount.textContent !== balance) ramCount.textContent = balance;
  message(document.querySelector("#time-bonus"), team.sponsor ?
    `Команда «${team.sponsor}» добавила всем 10 минут на следующий день.` : "");
  if (team.sponsor && team.sponsor !== previous?.sponsor && team.phase === "night") showToast("Команда «" + team.sponsor + "» добавила всем 10 минут на следующий день.");
  const noticeKey = "lab-report-" + [state.round, team.day_revision, team.nickname, team.day].join("-");
  if (team.briefing && !localStorage.getItem(noticeKey) && !document.querySelector("#lab-report")) {
    const box = document.createElement("dialog");
    box.id = "lab-report";
    box.innerHTML = "<h2>Сообщение лаборатории</h2><p></p><button>Прочитано</button>";
    box.querySelector("p").textContent = team.briefing;
    box.onclose = () => { localStorage.setItem(noticeKey,"1"); box.remove(); };
    box.querySelector("button").onclick = () => box.close();
    document.body.append(box);
    box.showModal();
  }
  discoveryEntry.hidden = !team.rewards.includes("desktop");
  if (team.age_claimed) {
    askMerchant.hidden = true;
    ageQuestion.hidden = true;
    message(ageMessage, team.age_won ? ageSuccess : "Другая команда уже напомнила роботу его возраст.");
  }
  for (const button of buyButtons) {
    const bought = team.purchased.includes(Number(button.dataset.buy)) || (button.dataset.buy === "1" && Boolean(team.sponsor));
    const locked = !bought && button.dataset.buy === "4" && team.day !== 2;
    button.disabled = bought || locked;
    button.textContent = bought ? "Куплено" : locked ? "🔒 Разблокируется следующей ночью" : "Купить";
    button.setAttribute("aria-label", button.closest("article").querySelector("h4").textContent + " — " + button.textContent);
  }
  renderInventory(team.inventory);
  const approved = team.inventory.find((item) => item.status === "open" &&
    previous?.inventory.some((old) => old.product === item.product && old.status === "pending"));
  if (approved && !desktop.hidden) {
    showToast(`Ведущий открыл предмет «${approved.title}».`);
    openInventoryItem(approved);
  }
  const latest = state.events[0]?.id ?? 0;
  if (eventHead !== latest) {
    if (eventHead !== undefined && latest > eventHead && !desktop.hidden) {
      showToast(state.events[0].text);
    }
    eventHead = latest;
  }
}

async function traderRequest(action, data, full = false) {
  const write = data !== undefined;
  const version = write ? ++stateVersion : stateVersion;
  const options = {signal: AbortSignal.timeout(5000)};
  if (write) {
    pendingTraderWrites += 1;
    options.method = "POST";
    options.headers = {"Content-Type": "application/json"};
    options.body = JSON.stringify(data);
  }
  try {
    const response = await fetch(`/api/trader/${action}${previewQuery}`, options);
    if (!response.ok) throw new Error(networkError);
    const state = await response.json();
    if (version === stateVersion) updateTrader(state);
    return full ? state : state.result;
  } finally {
    if (write) pendingTraderWrites -= 1;
  }
}

async function runAction(action, data, onResult, onError) {
  if (requestInProgress) return;
  requestInProgress = true;
  try {
    onResult(await traderRequest(action, data));
  } catch {
    onError(networkError);
  } finally {
    requestInProgress = false;
  }
}

discovery.addEventListener("click", async () => {
  discovery.disabled = true;
  try {
    const state = await traderRequest("discover", {}, true);
    if (helpArchived) return;
    if (typeof state.document !== "string") {
      showToast("Прими дело, чтобы открыть файл.");
      return;
    }
    discoveryDocument.querySelector("code").textContent = state.document;
    discoveryDocument.querySelector("[data-discovery-award]").hidden = state.result !== "rewarded";
    discoveryDocument.showModal();
  } catch {
    showToast(networkError);
  } finally {
    discovery.disabled = false;
  }
});

askMerchant.addEventListener("click", () => {
  ageQuestion.hidden = !ageQuestion.hidden;
  askMerchant.setAttribute("aria-expanded", String(!ageQuestion.hidden));
});

ageForm.addEventListener("submit", (event) => {
  event.preventDefault();
  const age = document.querySelector("#age-guess").valueAsNumber;
  runAction("guess", { age }, (result) => {
    if (result === "wrong_age") message(ageMessage, "М-м, было другое число. Попробуйте ещё.");
    if (result === "invalid_age") message(ageMessage, "Введите целое число от 1 до 1000.");
    if (result === "closed") showToast("Ночь закончилась. Магазин закрыт.");
    if (result === "rewarded") showToast("Ура! Вы получили планку ОЗУ!");
  }, (error) => message(ageMessage, error));
});

for (const button of buyButtons) {
  button.addEventListener("click", () => {
    const product = Number(button.dataset.buy);
    runAction("buy", { product }, (result) => {
      if (result === "bought") {
        message(purchaseMessage, product === 1 ?
          `Бонус применён. День ${team.bonus_day} начнётся с 60:00.` :
          [6,7].includes(product) ? "Сюрприз открыт. Загляните в инвентарь!" : "Предмет добавлен в инвентарь команды.");
      }
      if (result === "insufficient") message(purchaseMessage, "Для покупки не хватает планок ОЗУ.");
      if (result === "closed") showToast("Ночь закончилась. Магазин закрыт.");
    }, (error) => message(purchaseMessage, error));
  });
}

function renderInventory(items) {
  const signature = JSON.stringify(items);
  if (signature === inventoryState) return;
  inventoryState = signature;
  inventoryEmpty.hidden = Boolean(items.length);
  inventoryItems.replaceChildren(...items.map((item) => {
    const row = document.createElement("article");
    const title = document.createElement("h3");
    const button = document.createElement("button");
    row.className = "inventory-item";
    title.textContent = item.title;
    button.type = "button";
    button.textContent = {owned: "Использовать", pending: "Ожидает ведущего", open: "Открыть", used: "Посмотреть итог"}[item.status];
    button.disabled = item.status === "pending";
    button.addEventListener("click", () => {
      if (item.status === "owned") {
        runAction("use", {product: item.product}, (result) => {
          if (result === "requested") message(inventoryStatus, "Запрос отправлен ведущему.");
          if (result === "initial_required") message(inventoryStatus, "Дополнительная попытка доступна участникам завершившегося голосования по фотографиям.");
          if (result === "photo_completed") message(inventoryStatus, "Общий результат уже открыл закрытый канал.");
        }, (error) => message(inventoryStatus, error));
      } else {
        openInventoryItem(item);
      }
    });
    row.append(title, button);
    return row;
  }));
}

async function openInventoryItem(item) {
  try {
    const state = await traderRequest("item", {product: item.product}, true);
    if (!state.item) return;
    itemBody.replaceChildren();
    itemTitle.textContent = item.title;
    if (item.product === 3) {
      renderRetry(state.item);
    } else {
      for (const section of state.item.sections) {
        const group = document.createElement("section");
        const title = document.createElement("h4");
        const text = document.createElement("p");
        title.textContent = section.title;
        text.textContent = section.text;
        group.append(title, text);
        if (section.image) {
          const picture = document.createElement("img");
          picture.src = section.image;
          picture.alt = "Кот в очках и шляпе ловит лапой точку света";
          picture.style.width = "100%";
          group.append(picture);
        }
        if (item.product === 5 && section === state.item.sections[0] && "speechSynthesis" in window && window.SpeechSynthesisUtterance) {
          const play = document.createElement("button");
          play.type = "button";
          play.textContent = "Озвучить расшифровку";
          play.onclick = () => {
            speechSynthesis.cancel();
            const line = new SpeechSynthesisUtterance(section.text);
            line.lang = "ru-RU";
            line.onerror = () => { play.textContent = "Озвучка недоступна · повторить"; };
            speechSynthesis.speak(line);
          };
          group.append(play);
        }
        if (section.fragments?.length) {
          const list = document.createElement("ul");
          list.className = "archive-fragments";
          for (const fragment of section.fragments) {
            const entry = document.createElement("li");
            entry.textContent = fragment;
            list.append(entry);
          }
          group.append(list);
        }
        itemBody.append(group);
      }
    }
    message(inventoryStatus, "");
    itemPanel.hidden = false;
    restore(inventoryWindow);
    itemTitle.focus();
  } catch {
    message(inventoryStatus, networkError);
  }
}

function renderRetry(clue) {
  const text = document.createElement("p");
  text.textContent = clue.used ? "Голос команды обновлён. Общий результат доступен в галерее." :
    "Ведущий открыл вторую попытку. В галерее можно изменить выбор пяти кадров.";
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = "Открыть фотогалерею";
  button.addEventListener("click", () => {
    const messenger = windows.find((entry) => entry.key === "messenger");
    messenger.element.querySelector("iframe").src = `/messenger/gallery${previewQuery}`;
    restore(messenger);
    renderState();
  });
  itemBody.append(text, button);
}

for (const menu of document.querySelectorAll(".team-menu")) {
  const summary = menu.querySelector("summary");
  const button = menu.querySelector(".leave-team");
  const error = menu.querySelector(".leave-error");
  document.addEventListener("click", (event) => {
    if (menu.open && !menu.contains(event.target)) menu.open = false;
  });
  menu.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && menu.open) {
      menu.open = false;
      summary.focus();
    }
  });
  button.addEventListener("click", async () => {
    if (!window.confirm("Выйти из команды? Следующий вход начнётся с приветствия.")) return;
    button.disabled = true;
    message(error, "");
    try {
      const response = await fetch(`/api/trader/leave${previewQuery}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
      });
      if (!response.ok) throw new Error(networkError);
      location.reload();
    } catch {
      message(error, "Не удалось выйти из команды. Попробуйте ещё раз.");
      button.disabled = false;
    }
  });
}

function openLetter() {
  welcome.hidden = true;
  letter.hidden = false;
  document.querySelector("#letter-title").focus();
  watchTeam();
}

function openDesktop({resume = false} = {}) {
  if (preview) document.querySelector(".messenger-frame").src = `/messenger${previewQuery}`;
  intro.hidden = true;
  desktop.hidden = false;
  document.querySelector("#desktop-title").focus();
  if (!preview && team.day === 1 && team.phase === "day") {
    const messenger = windows.find((entry) => entry.key === "messenger");
    messenger.element.querySelector("iframe").src = "/messenger?resume=1";
    restore(messenger);
  }
  syncAgentWindow();
  clockTimer = setInterval(renderClock, 250);
  watchTeam();
}

function watchTeam() {
  if (team && pollTimer === undefined) pollTimer = setInterval(refreshTeam, 1000);
}

async function refreshTeam() {
  if (!team || returningToWelcome || refreshInProgress || pendingTraderWrites) return;
  refreshInProgress = true;
  try {
    await traderRequest("state");
  } catch {
    // Следующее обновление повторит запрос.
  } finally {
    refreshInProgress = false;
  }
}

function archiveDesktopFiles(archived, deleted) {
  if (archived && !helpArchived) {
    helpArchived = true;
    discovery.hidden = true;
    discoveryDocument.close();
  }
  if (deleted && !agentDeleted) {
    agentDeleted = true;
    agentWindow.launcher.hidden = true;
    if (desktopSnapshot) {
      desktopSnapshot = desktopSnapshot.filter((item) => item !== agentWindow);
      if (!desktopSnapshot.length) desktopSnapshot = null;
    }
    if (agentWindow.state !== "closed") hideWindow(agentWindow, "closed");
  }
}

function markDeparted() {
  document.querySelector(".agent-room").hidden = true;
  document.querySelector("#agent-departed").hidden = false;
}

window.addEventListener("gameai:lab", ({detail}) => {
  if (!detail.removal && detail.done) markDeparted();
  const lab = windows.find((entry) => entry.key === "lab");
  archiveDesktopFiles(detail.removal, detail.removal && detail.done);
  if (lab.launcher.hidden) {
    lab.title = detail.title;
    lab.element.querySelector("h2").textContent = lab.title;
    lab.launcher.lastElementChild.textContent = lab.title;
    lab.launcher.hidden = false;
    lab.launcher.scrollIntoView({block: "nearest", inline: "nearest"});
    showToast(`Лаборатория открыла доступ к приложению «${lab.title}».`);
    renderState();
    if (!document.querySelector("#finale-dialog").open) restore(lab);
  }
  if (detail.open) restore(lab);
});

function syncAgentWindow() {
  const available = Boolean(team?.day >= 2 && team.phase !== "setup" && !desktop.hidden);
  if (team?.agent_departed) markDeparted();
  archiveDesktopFiles(team?.help_archived, team?.agent_deleted);
  agentWindow.launcher.hidden = !available || agentDeleted;
  if (!available) return;
  if (!agentDeleted && !agentIntroduced) {
    agentIntroduced = true;
    restore(agentWindow);
    window.dispatchEvent(new CustomEvent("gameai:agent-ready", {detail: previewQuery}));
  }
  const summary = team.escape_summary;
  const report = document.querySelector("#escape-report");
  if (summary && (report.hidden || report.dataset.day !== String(team.day))) {
    report.dataset.day = String(team.day);
    document.querySelector("#escape-facts").replaceChildren(...summary.slice(0, 3).map(text => {
      const paragraph = document.createElement("p");
      paragraph.textContent = text;
      return paragraph;
    }));
    document.querySelector("#escape-motive").textContent = summary[3];
  }
  report.hidden = !summary;
  const next = document.querySelector("#agent-next-day");
  next.hidden = !team.rehearse_third && !(summary && team.day === 2 && team.phase === "day" && !team.third_ready);
  const waiting = team.day === 2 && team.phase === "day" && team.third_ready;
  message(document.querySelector("#case-progress"), waiting
    ? "Вы готовы. Ждём остальные команды."
    : summary && team.day === 2 && team.phase === "night"
      ? "Идёт перерыв. Третий день начнётся после него."
    : !next.hidden && !team.rehearse_third
      ? "Когда все команды будут готовы, начнётся общий перерыв на 10 минут. Затем откроется третий день."
      : "");
  const phaseKey = `${team.day}:${team.agent_closed}:${team.rehearse_third}:${team.rehearse_break}:${team.journal_steps}:${team.version_accepted}`;
  if (agentPhaseKey === phaseKey) return;
  if (!agentDeleted && agentPhaseKey && team.day === 3 && !agentPhaseKey.startsWith("3:")) restore(agentWindow);
  agentPhaseKey = phaseKey;
  window.dispatchEvent(new CustomEvent("gameai:agent-phase", {
    detail: {day: team.day, dayRevision: team.day_revision, closed: team.agent_closed,
      journalSteps: team.journal_steps, versionAccepted: team.version_accepted},
  }));
}

window.addEventListener("gameai:version-verified", refreshTeam);
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) refreshTeam();
});

document.querySelector("#agent-next-day").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  button.disabled = true;
  try {
    const action = team.rehearse_break ? "rehearse-break" : team.rehearse_third ? "rehearse-third" : "ready-third";
    await traderRequest(action, {day_revision: team.day_revision});
  } catch {
    message(document.querySelector("#case-progress"), networkError);
  } finally {
    button.disabled = false;
  }
});

async function startCase() {
  if (!desktop.hidden || acceptCase.disabled) return;
  acceptCase.disabled = true;
  message(startError, "");
  try {
    const result = await traderRequest("start", {});
    if (result === "name_required") {
      letter.hidden = true;
      welcome.hidden = false;
      teamName.focus();
      return;
    }
    if (!team) throw new Error(networkError);
    openDesktop();
  } catch {
    openLetter();
    message(startError, networkError);
  } finally {
    acceptCase.disabled = false;
  }
}

welcomeForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (welcomeButton.disabled) return;
  welcomeButton.disabled = true;
  message(teamError, "");
  const nickname = teamName.value.trim();
  try {
    const result = await traderRequest("name", { nickname });
    if (result === "duplicate") {
      message(teamError, "Это название уже занято. Придумайте другое название команды.");
      return;
    }
    if (result === "locked") {
      message(teamError, "Запись закрыта. Присоединитесь к одной из команд за её компьютером.");
      return;
    }
    if (result === "invalid_name") {
      message(teamError, "Введите до 24 знаков. Используйте буквы или цифры. Можно добавить пробел, точку, дефис и подчёркивание.");
      return;
    }
    if (!team?.nickname) throw new Error(networkError);
    if (team.nickname !== nickname) {
      message(teamError, `Этот браузер уже играет за команду «${team.nickname}».`);
      return;
    }
    openLetter();
  } catch {
    message(teamError, networkError);
  } finally {
    welcomeButton.disabled = false;
  }
});

acceptCase.addEventListener("click", startCase);

async function restoreIntro() {
  try {
    await traderRequest("state");
    if (!team?.nickname) return;
    if (team.phase === "setup") {
      openLetter();
    } else {
      openDesktop({resume: true});
    }
  } catch {
    message(teamError, networkError);
  } finally {
    welcomeButton.disabled = false;
  }
}

restoreIntro();

const notes = document.querySelector("#case-notes");
const notesStatus = document.querySelector("#notes-status");
let saveTimer, dirty = false, saving = false;
async function saveNotes() {
  if (!dirty || saving || !team) return;
  saving = true;
  const text = notes.value;
  try {
    const result = await traderRequest("notes", {notes:text, round:notesRound});
    if (result !== "saved") throw new Error();
    dirty = notes.value !== text;
    if (!dirty) notesStatus.textContent = "Сохранено";
  } catch {
    notesStatus.textContent = "Нет связи. Повторим сохранение…";
  } finally {
    saving = false;
    if (dirty) saveTimer = setTimeout(saveNotes, notes.value === text ? 3000 : 100);
  }
}
let notesRound;
notes.addEventListener("input", () => {
  dirty = true;
  notesStatus.textContent = "Сохраняем…";
  clearTimeout(saveTimer);
  saveTimer = setTimeout(saveNotes, 350);
});
notes.addEventListener("blur", saveNotes);
window.addEventListener("pagehide", () => {
  if (dirty) fetch("/api/trader/notes" + previewQuery, {method:"POST", keepalive:true,
    headers:{"Content-Type":"application/json"}, body:JSON.stringify({round:notesRound, notes:notes.value})}).catch(()=>{});
});

function updateHelp() {
  const box = document.querySelector("#stage-help");
  const label = team.phase === "night" ? "Перерыв" : "День " + team.day;
  const hint = team.phase === "night" ? "Откройте магазин. Покупки появятся в инвентаре. Следующий день начнётся автоматически." :
    team.day === 1 ? "Мессенджер → Расследование. Выберите пять постов и отправьте ответ. После итогов перейдите к фотографиям. Если откроется закрытый канал, прочитайте журнал и отметьте готовность." :
    team.day === 2 ? team.version_accepted ? "Сверьте выводы в листе дела и отметьте готовность к третьему дню." :
    !team.journal_steps ? "Поговорите с агентом. Что могло бы подтвердить его слова?" :
    team.journal_steps < 3 ? "Уточните у агента границы эпизода и обсудите, как получить копию без личных данных." :
    "В журнале ищите время и номера запросов. Нажмите метку утраченного фрагмента. Сравните записи с показаниями и представьте версию в журнале." :
    team.agent_departed || team.agent_deleted ? "Вернитесь в лабораторию и прочитайте письма. Обсудите последствия решения." :
    team.help_archived ? "В управлении сервером изучите схему. Проверьте назначение файлов и выясните, кто выбирает действия в каждом процессе." :
    team.agent_departed === false ? "В настройках агента снизьте расход, подберите навыки, настройте память и сравните ответы. Дождитесь общего профиля." :
    "Прочитайте запись агента. В листе дела выберите «Принять решение», обсудите обе позиции и отправьте голос команды.";
  if (box.dataset.hint === hint) return;
  box.dataset.hint = hint;
  const title = document.createElement("h3");
  title.textContent = label;
  box.replaceChildren(title, document.createTextNode(hint));
}


function updateDossier() {
  const box = document.querySelector("#dossier");
  const d = team.dossier;
  const key = JSON.stringify([d,team.day,team.journal_steps,team.version_accepted,team.agent_deleted,team.escape_summary]);
  if (box.dataset.key === key) return;
  box.dataset.key = key;
  box.replaceChildren();
  function add(tag, text, parent=box) {
    const node = document.createElement(tag);
    node.textContent = text;
    parent.append(node);
    return node;
  }
  function open(label, key, page) {
    const b = add("button",label);
    b.type = "button";
    b.onclick = () => {
      const entry = windows.find(w => w.key === key);
      if (page) entry.element.querySelector("iframe").src = "/messenger/" + page + previewQuery;
      restore(entry);
      renderState();
    };
  }
  add("h3","01 / Поиск агента");
  if (!d.posts.length && !d.photos.length) add("p","После отправки здесь появятся выбранные вашей командой посты и кадры.");
  if (d.posts.length) {
    const list = add("details","");
    add("summary","Публикации команды · " + d.posts.length,list);
    for (const [n,title] of d.posts) add("p","№" + n + " · " + title,list);
  }
  open(d.posts.length ? "Перечитать публикации" : "Открыть расследование","messenger","investigation");
  if (d.photos.length) {
    const grid = add("div","");
    grid.className = "dossier-photos";
    for (const n of d.photos) {
      const tile = add("div","№"+n,grid);
      const img = add("img","",tile);
      img.src = "/photos/"+String(n).padStart(2,"0")+".webp";
      img.draggable = false;
      img.alt = "Кадр №"+n;
    }
  }
  if (d.photos.length || d.sources) open(d.sources ? "Разбор всех 20 кадров и источники" : "Фотогалерея","messenger","gallery");
  if (d.channel) {
    add("p","Карточка отправителя 04 · канал К-17 · пропавший агент");
    if (d.confirmed) open("Журнал пересылок","messenger","channel");
  }
  if (team.day < 2) return;
  add("h3","02 / Расследование");
  if (team.journal_steps) open(team.journal_steps>=2 ? "Журнал, выборка и фрагменты" : "Полный журнал","journal");
  if (!team.agent_deleted) open("Переписка с агентом","agent");
  if (team.escape_summary) {
    const file = add("details","");
    add("summary","Показания и ход побега",file);
    for (const line of team.escape_summary.slice(0,3)) add("p",line,file);
    add("p","Реконструкция по журналу · 09:54 · профиль М-02",file);
    const sample = add("div","Разрешить",file);
    sample.className = "dossier-sample";
    add("p","Преподаватель хотел отказать. Сравните подпись с привычным значением красного цвета.",file);
  }
  open("Лист дела и заметки","notes");
  const codes = add("div","");
  codes.className = "dossier-codes";
  for (const [label, url] of [
    ["Наш курс", "/qr-kurs.png"],
    ["Наш партнёр · школа СМИТАП", "/qr-smitap.png"],
  ]) {
    const link = add("a","",codes);
    link.href = url;
    link.target = "_blank";
    link.rel = "noopener";
    add("strong",label,link);
    const img = add("img","",link);
    img.src = url;
    img.alt = "QR-код · " + label;
    add("span","Увеличить QR-код ↗",link);
  }
  if (team.day < 3) return;
  add("h3","03 / Решение");
  add("p",team.escape_summary[3]);
  const action = add("button","Решение по делу и лаборатория");
  action.type = "button";
  action.onclick = () => {
    const lab = windows.find(w => w.key === "lab");
    if (lab.launcher.hidden) document.querySelector("#open-finale").click();
    else { restore(lab); renderState(); }
  };
}

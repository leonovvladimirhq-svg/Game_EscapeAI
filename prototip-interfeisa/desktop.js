"use strict";

const workspace = document.querySelector(".workspace");
const desktopButton = document.querySelector(".show-desktop");
const desktopLabel = desktopButton.querySelector(".show-desktop-label");
const discovery = workspace.querySelector("[data-discovery]");
const discoveryEntry = workspace.querySelector("[data-discovery-entry]");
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
let foundDiscovery = false;
let toastTimeout;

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

  discovery.hidden = foundDiscovery || evidence.state === "open";
  discoveryEntry.hidden = !foundDiscovery;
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

desktopButton.addEventListener("click", toggleDesktop);
discovery.addEventListener("click", () => {
  foundDiscovery = true;
  renderState();
  evidence.launcher.focus({ preventScroll: true });
  toast.textContent = "Пасхалка найдена. Запись появилась в журнале.";
  toast.hidden = false;
  clearTimeout(toastTimeout);
  toastTimeout = setTimeout(() => { toast.hidden = true; }, 5000);
});

renderState();

const intro = document.querySelector("#intro");
const welcome = document.querySelector("#welcome");
const letter = document.querySelector("#case-letter");
const desktop = document.querySelector(".desktop");
const countdown = document.querySelector("#day-countdown");
const sessionKey = "escape-ai-day-one";
const dayDuration = 50 * 60 * 1000;

function readIntroProgress() {
  try {
    return sessionStorage.getItem(sessionKey);
  } catch {
    return null;
  }
}

function saveIntroProgress(value) {
  try {
    sessionStorage.setItem(sessionKey, value);
  } catch {
    // В браузере с отключённым хранилищем экран и таймер работают до обновления.
  }
}

function openLetter() {
  welcome.hidden = true;
  letter.hidden = false;
  document.querySelector("#letter-title").focus();
}

function openDesktop(deadline) {
  intro.hidden = true;
  desktop.hidden = false;
  document.querySelector("#desktop-title").focus();

  function updateCountdown() {
    const remaining = Math.max(0, Math.ceil((deadline - Date.now()) / 1000));
    const minutes = String(Math.floor(remaining / 60)).padStart(2, "0");
    const seconds = String(remaining % 60).padStart(2, "0");
    countdown.textContent = `${minutes}:${seconds}`;
    if (remaining > 0) setTimeout(updateCountdown, 1000);
  }

  updateCountdown();
}

document.querySelector("#accept-welcome").addEventListener("click", () => {
  saveIntroProgress("letter");
  openLetter();
});

document.querySelector("#accept-case").addEventListener("click", () => {
  if (!desktop.hidden) return;
  const deadline = Date.now() + dayDuration;
  saveIntroProgress(String(deadline));
  openDesktop(deadline);
});

const introProgress = readIntroProgress();
const savedDeadline = Number(introProgress);
if (introProgress === "letter") {
  openLetter();
} else if (Number.isSafeInteger(savedDeadline) && savedDeadline > 0) {
  openDesktop(savedDeadline);
}

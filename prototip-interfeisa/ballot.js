"use strict";

const ballot = document.querySelector("[data-ballot]");
if (ballot) {
  const slots = Number(ballot.dataset.slots || 5);
  const choices = [...ballot.querySelectorAll('input[name="choice"]')];
  const count = ballot.querySelector("[data-pick-count]");
  const submit = ballot.querySelector('button[type="submit"]');
  const key = "vote:" + document.body.dataset.draft + ":" + ballot.elements.attempt.value;
  let draft;
  try { draft = JSON.parse(localStorage.getItem(key)); } catch {}
  if (draft) {
    choices.forEach(c => c.checked = draft.picks.includes(c.value));
    window.addEventListener("load", () => window.scrollTo(0, draft.y));
  }
  function save() {
    try {
      localStorage.setItem(key, JSON.stringify({picks:choices.filter(c=>c.checked).map(c=>c.value), y:window.scrollY}));
    } catch {}
  }
  ballot.addEventListener("change", save);
  window.addEventListener("pagehide", save);
  const updateCount = () => {
    const selected = choices.filter((choice) => choice.checked).length;
    count.textContent = `${selected} из ${slots}`;
    submit.disabled = selected !== slots;
  };
  ballot.addEventListener("change", updateCount);
  window.addEventListener("pageshow", updateCount);
  updateCount();
}

if (document.querySelector("[data-waiting-for-votes]")) {
  window.setTimeout(() => location.reload(), 5000);
}

const news = document.querySelector("#news");
if (news) {
  function showEvents(events) {
    if (!events?.length || String(events[0].id) === news.dataset.latest) return;
    news.dataset.latest = events[0].id;
    news.replaceChildren(...events.map(event => {
      const row = document.createElement("li");
      row.textContent = event.text;
      return row;
    }));
  }
  window.addEventListener("message", e => {
    if (e.origin === location.origin && e.source === parent) showEvents(e.data?.events);
  });
  const refresh = () => fetch("/api/trader/state?preview="+document.body.dataset.preview)
    .then(r=>r.json()).then(data=>showEvents(data.events)).catch(()=>{});
  refresh();
  if (parent === window) setInterval(refresh, 4000);
}

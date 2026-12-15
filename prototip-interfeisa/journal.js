"use strict";

{
  const journal = document.querySelector(".action-journal");
  const status = journal.querySelector(".journal-access-status");
  const contact = journal.querySelector(".journal-contact");
  const retry = journal.querySelector(".journal-retry");

  function bindFilters() {
    const search = journal.querySelector('input[type="search"]');
    const source = journal.querySelector("select");
    const missing = journal.querySelector('input[type="checkbox"]');
    const scroll = journal.querySelector(".journal-scroll");
    const count = journal.querySelector(".journal-count");
    const rows = [...journal.querySelectorAll("tbody tr")];
    const texts = rows.map((row) => row.textContent.toLocaleLowerCase("ru"));

    function filter() {
      const term = search.value.trim().toLocaleLowerCase("ru");
      let shown = 0;
      rows.forEach((row, index) => {
        row.hidden = (source.value !== "" && row.dataset.source !== source.value)
          || (missing.checked && !row.hasAttribute("data-missing"))
          || !texts[index].includes(term);
        shown += Number(!row.hidden);
      });
      scroll.scrollTop = 0;
      count.textContent = `Найдено ${shown} из ${rows.length}`;
    }

    search.addEventListener("input", filter);
    source.addEventListener("change", filter);
    missing.addEventListener("change", filter);
  }

  contact.addEventListener("click", () => document.querySelector('[data-launch="agent"]').click());
  window.addEventListener("gameai:agent-ready", () => {
    journal.closest(".window").classList.add("has-action-journal");
    journal.hidden = false;
  }, {once: true});

  window.addEventListener("gameai:journal-unlocked", ({detail}) => {
    contact.hidden = true;
    async function load() {
      retry.hidden = true;
      status.textContent = "Загружаем журнал действий…";
      try {
        const response = await fetch(`/api/action-journal${detail}`);
        if (!response.ok) throw new Error();
        journal.innerHTML = await response.text();
        bindFilters();
      } catch {
        status.textContent = "Не удалось открыть журнал действий.";
        retry.hidden = false;
      }
    }
    retry.addEventListener("click", load);
    load();
  }, {once: true});
}

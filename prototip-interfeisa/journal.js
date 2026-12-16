"use strict";

{
  const journal = document.querySelector(".action-journal");
  const status = journal.querySelector(".journal-access-status");
  const contact = journal.querySelector(".journal-contact");
  const retry = journal.querySelector(".journal-retry");
  const views = journal.querySelector(".journal-views");
  const full = views.querySelector('[data-journal-view="full"]');
  const episode = views.querySelector('[data-journal-view="episode"]');
  const download = views.querySelector(".journal-download");
  const content = journal.querySelector(".journal-content");
  let query = "";
  let requestedView;
  let loadedView;
  let activeRequest;

  function bindFilters() {
    const search = content.querySelector('input[type="search"]');
    const source = content.querySelector("select");
    const missing = content.querySelector('input[type="checkbox"]');
    const scroll = content.querySelector(".journal-scroll");
    const count = content.querySelector(".journal-count");
    const rows = [...content.querySelectorAll("tbody tr")];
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

  async function load(view) {
    activeRequest?.abort();
    requestedView = view;
    retry.hidden = true;
    if (loadedView === view) {
      status.textContent = "";
      return;
    }

    const controller = new AbortController();
    activeRequest = controller;
    const params = new URLSearchParams(query);
    params.set("view", view);
    status.textContent = view === "full" ? "Загружаем полный журнал…" : "Загружаем выборку…";
    try {
      const response = await fetch(`/api/action-journal?${params}`, {signal: controller.signal});
      if (!response.ok) throw new Error();
      const html = await response.text();
      if (controller.signal.aborted) return;
      content.innerHTML = html;
      bindFilters();
      loadedView = view;
      full.setAttribute("aria-pressed", String(view === "full"));
      episode.setAttribute("aria-pressed", String(view === "episode"));
      params.set("format", "md");
      download.href = `/api/action-journal?${params}`;
      download.download = view === "full" ? "journal-log.md" : "journal-episode.md";
      download.hidden = false;
      status.textContent = "";
    } catch {
      if (controller.signal.aborted) return;
      status.textContent = "Не удалось загрузить записи.";
      retry.hidden = false;
    }
  }

  full.addEventListener("click", () => load("full"));
  episode.addEventListener("click", () => load("episode"));
  retry.addEventListener("click", () => load(requestedView));
  window.addEventListener("gameai:journal-progress", ({detail}) => {
    query = detail.query;
    const wasHidden = views.hidden;
    const episodeWasHidden = episode.hidden;
    const hasEpisode = detail.steps >= 2;
    views.hidden = false;
    episode.hidden = !hasEpisode;
    contact.hidden = hasEpisode;
    contact.textContent = "Уточнить эпизод у агента";
    if (hasEpisode && episodeWasHidden) load("episode");
    else if (wasHidden) load("full");
  });
}

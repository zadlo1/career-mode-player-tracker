// Sortowanie tabel po kliknięciu nagłówka (tabele z klasą "sortable").
//
// Nagłówek z atrybutem data-sort="num" albo data-sort="text" jest klikalny:
//   kolumny liczbowe: 1. klik od najwyższej, 2. od najniższej, 3. kolejność wyjściowa,
//   kolumny tekstowe: 1. klik od A do Z, 2. od Z do A, 3. kolejność wyjściowa.
// Wartość komórki do sortowania bierze się z atrybutu data-value (gdy go nie ma,
// z tekstu komórki). Puste wartości zawsze lądują na końcu. Wiersze z klasą
// "group-row" (nagłówki grup) znikają na czas sortowania.
(function () {
  "use strict";

  const collator = new Intl.Collator("pl", { sensitivity: "base", numeric: true });

  function cellValue(row, index, kind) {
    const cell = row.cells[index];
    if (!cell) return null;
    const raw = (cell.dataset.value ?? cell.textContent).trim();
    if (raw === "" || raw === "-") return null;
    if (kind === "num") {
      const number = Number(raw.replace(/[^\d,.-]/g, "").replace(",", "."));
      return Number.isNaN(number) ? null : number;
    }
    return raw;
  }

  function dataRows(tbody) {
    return Array.from(tbody.rows).filter((r) => !r.classList.contains("group-row"));
  }

  function remember(tbody) {
    Array.from(tbody.rows).forEach((row, i) => {
      if (row.dataset.order === undefined) row.dataset.order = String(i);
    });
  }

  function restore(tbody) {
    Array.from(tbody.rows)
      .sort((a, b) => Number(a.dataset.order) - Number(b.dataset.order))
      .forEach((row) => {
        row.hidden = false;
        tbody.appendChild(row);
      });
  }

  function sortBy(tbody, index, kind, direction) {
    Array.from(tbody.rows).forEach((row) => {
      row.hidden = row.classList.contains("group-row");
    });
    const rows = dataRows(tbody);
    rows.sort((a, b) => {
      const x = cellValue(a, index, kind);
      const y = cellValue(b, index, kind);
      if (x === null && y === null) return Number(a.dataset.order) - Number(b.dataset.order);
      if (x === null) return 1;
      if (y === null) return -1;
      const result = kind === "num" ? x - y : collator.compare(x, y);
      return (direction === "desc" ? -result : result)
        || Number(a.dataset.order) - Number(b.dataset.order);
    });
    rows.forEach((row) => tbody.appendChild(row));
  }

  function nextDirection(kind, current) {
    const cycle = kind === "num" ? ["desc", "asc", null] : ["asc", "desc", null];
    const position = cycle.indexOf(current);
    return position === -1 ? cycle[0] : cycle[(position + 1) % cycle.length];
  }

  function toggle(th) {
    const table = th.closest("table");
    const tbody = table.tBodies[0];
    if (!tbody) return;
    remember(tbody);
    const kind = th.dataset.sort === "num" ? "num" : "text";
    const same = table.dataset.sortColumn === String(th.cellIndex);
    const direction = nextDirection(kind, same ? table.dataset.sortDirection : null);

    table.querySelectorAll("th[data-sort]").forEach((header) => {
      header.removeAttribute("aria-sort");
    });
    if (direction === null) {
      delete table.dataset.sortColumn;
      delete table.dataset.sortDirection;
      restore(tbody);
      return;
    }
    table.dataset.sortColumn = String(th.cellIndex);
    table.dataset.sortDirection = direction;
    th.setAttribute("aria-sort", direction === "desc" ? "descending" : "ascending");
    sortBy(tbody, th.cellIndex, kind, direction);
  }

  // ---------- wyszukiwanie w długich listach wyboru (select.searchable) ----------
  //
  // Nad listą pojawia się pole "Szukaj…": wpisany tekst filtruje pozycje (bez
  // względu na wielkość liter i polskie znaki) i od razu wybiera pierwszą pasującą.

  function normalize(text) {
    return text
      .toLowerCase()
      .replace(/ł/g, "l")
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "");
  }

  function filterSelect(select, query) {
    const wanted = normalize(query.trim());
    let first = null;
    Array.from(select.options).forEach((option) => {
      if (!option.value) {
        option.hidden = false; // "Wybierz…" / "Brak" zostaje zawsze
        return;
      }
      const match = !wanted || normalize(option.textContent).includes(wanted);
      option.hidden = !match;
      if (match && first === null) first = option;
    });
    select.querySelectorAll("optgroup").forEach((group) => {
      group.hidden = Array.from(group.children).every((option) => option.hidden);
    });
    const current = select.selectedOptions[0];
    if (wanted && first && (!current || current.hidden || !current.value)) {
      select.value = first.value;
      select.dispatchEvent(new Event("change", { bubbles: true }));
    }
  }

  function enhanceSelect(select) {
    if (select.dataset.searchReady) return;
    select.dataset.searchReady = "1";
    const input = document.createElement("input");
    input.type = "search";
    input.className = "select-search";
    input.placeholder = "Szukaj…";
    input.autocomplete = "off";
    input.setAttribute("aria-label", "Szukaj na liście");
    input.addEventListener("input", () => filterSelect(select, input.value));
    input.addEventListener("keydown", (event) => {
      if (event.key === "Enter") event.preventDefault(); // nie wysyłaj formularza
    });
    select.parentNode.insertBefore(input, select);
  }

  // ---------- klub kariery jako domyślny klub pochodzenia ----------

  function careerDefaults(form) {
    try {
      return JSON.parse(form.dataset.careerClubs || "{}");
    } catch {
      return {};
    }
  }

  document.addEventListener("change", (event) => {
    const career = event.target.closest && event.target.closest("form[data-career-clubs] select[name=career_id]");
    if (!career) return;
    const form = career.form;
    const origin = form.querySelector("select[name=origin_club_id]");
    if (!origin) return;
    const clubs = careerDefaults(form);
    const previous = form.dataset.originDefault || "";
    // podmieniamy tylko podpowiedź, a nie klub wybrany ręcznie
    if (origin.value === "" || origin.value === previous) {
      const next = String(clubs[career.value] ?? "");
      origin.value = next;
      form.dataset.originDefault = next;
    }
  });

  // ---------- formularz wyniku zespołu: pola zależne od rozgrywek ----------
  //
  // Liga: miejsce w tabeli (+ etap play-off, gdy liga go ma); puchar: etap.
  // Liga z kilkoma turniejami (Apertura, Clausura): wybór turnieju.

  function updateResultForm(form) {
    const competition = form.querySelector("select[name=competition_id]");
    const option = competition && competition.selectedOptions[0];
    if (!option) return;
    const type = option.dataset.type || "";
    const league = type === "league";
    const playoffs = option.dataset.playoffs === "1";
    const show = (field, visible) => {
      const label = form.querySelector(`[data-field=${field}]`);
      if (label) label.hidden = !visible;
    };
    const phase = form.querySelector("select[name=phase]");
    let hasPhases = false;
    if (phase) {
      Array.from(phase.options).forEach((o) => {
        if (!o.value) return;
        o.hidden = o.dataset.for !== option.value;
        if (!o.hidden) hasPhases = true;
      });
      if (phase.selectedOptions[0] && phase.selectedOptions[0].hidden) phase.value = "";
    }
    show("phase", hasPhases);
    show("position", !option.value || league);
    show("stage", !option.value || !league || playoffs);
    const stageLabel = form.querySelector("[data-stage-label]");
    if (stageLabel) {
      stageLabel.textContent = !option.value
        ? "Etap (puchar, play-off)"
        : league ? "Etap fazy play-off (puste = bez awansu)" : "Osiągnięty etap";
    }
  }

  document.addEventListener("change", (event) => {
    const form = event.target.closest && event.target.closest("form[data-result-form]");
    if (form && event.target.name === "competition_id") updateResultForm(form);
  });

  function prepare(root) {
    root.querySelectorAll("form[data-result-form]").forEach(updateResultForm);
    root.querySelectorAll("select.searchable").forEach(enhanceSelect);
    root.querySelectorAll("table.sortable th[data-sort]").forEach((th) => {
      th.tabIndex = 0;
      th.title = th.title || "Kliknij, żeby sortować (kolejne kliknięcia zmieniają kierunek i wyłączają sortowanie)";
    });
  }

  document.addEventListener("click", (event) => {
    const th = event.target.closest("table.sortable th[data-sort]");
    if (th) toggle(th);
  });
  document.addEventListener("keydown", (event) => {
    const th = event.target.closest && event.target.closest("table.sortable th[data-sort]");
    if (th && (event.key === "Enter" || event.key === " ")) {
      event.preventDefault();
      toggle(th);
    }
  });
  document.addEventListener("DOMContentLoaded", () => prepare(document));
  // Tabela zawodników jest podmieniana przez HTMX po zmianie filtrów.
  document.addEventListener("htmx:afterSwap", (event) => prepare(event.target));
})();

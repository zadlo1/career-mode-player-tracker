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

  // ---------- jedno pole z podpowiedziami dla długich list (select.searchable) ----------
  //
  // Zamiast listy wyboru pokazujemy pole tekstowe: wpisany tekst filtruje pozycje
  // (bez względu na wielkość liter i polskie znaki), a wybór kliknięciem albo
  // strzałkami i Enterem ustawia ukrytą listę wyboru, którą wysyła formularz.

  const MAX_SUGGESTIONS = 100;

  function normalize(text) {
    return text
      .toLowerCase()
      .replace(/ł/g, "l")
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "");
  }

  function optionLabel(option) {
    return option.textContent.trim();
  }

  function enhanceSelect(select) {
    if (select.dataset.comboReady) return;
    select.dataset.comboReady = "1";

    const wrap = document.createElement("div");
    wrap.className = "combo";
    select.parentNode.insertBefore(wrap, select);
    wrap.appendChild(select);
    select.classList.add("combo-native");
    select.tabIndex = -1;

    const placeholder = Array.from(select.options).find((o) => !o.value);
    const input = document.createElement("input");
    input.type = "text";
    input.className = "combo-input";
    input.autocomplete = "off";
    input.spellcheck = false;
    input.placeholder = "Wpisz, żeby wyszukać…";
    input.setAttribute("role", "combobox");
    input.setAttribute("aria-expanded", "false");
    input.setAttribute("aria-autocomplete", "list");
    wrap.appendChild(input);

    const list = document.createElement("ul");
    list.className = "combo-list";
    list.setAttribute("role", "listbox");
    list.hidden = true;
    document.body.appendChild(list); // nad stroną, żeby tabele go nie ucinały

    let items = [];
    let active = -1;

    function sync() {
      const option = select.selectedOptions[0];
      input.value = option && option.value ? optionLabel(option) : "";
    }

    function place() {
      const rect = input.getBoundingClientRect();
      list.style.left = `${rect.left}px`;
      list.style.top = `${rect.bottom + 4}px`;
      list.style.minWidth = `${Math.max(rect.width, 220)}px`;
    }

    function highlight() {
      items.forEach((li, i) => li.classList.toggle("active", i === active));
      if (items[active]) items[active].scrollIntoView({ block: "nearest" });
    }

    function render(query) {
      const wanted = normalize(query.trim());
      list.innerHTML = "";
      items = [];
      let group = null;
      if (placeholder && !select.required && !wanted) {
        const li = document.createElement("li");
        li.className = "combo-option combo-empty-choice";
        li.textContent = optionLabel(placeholder);
        li.dataset.value = "";
        list.appendChild(li);
        items.push(li);
      }
      for (const option of select.options) {
        if (!option.value || option.disabled) continue;
        if (wanted && !normalize(optionLabel(option)).includes(wanted)) continue;
        const parent = option.parentElement;
        const label = parent.tagName === "OPTGROUP" ? parent.label : null;
        if (label && label !== group) {
          const header = document.createElement("li");
          header.className = "combo-group";
          header.textContent = label;
          list.appendChild(header);
          group = label;
        }
        const li = document.createElement("li");
        li.className = "combo-option";
        li.setAttribute("role", "option");
        li.textContent = optionLabel(option);
        li.dataset.value = option.value;
        list.appendChild(li);
        items.push(li);
        if (items.length >= MAX_SUGGESTIONS) break;
      }
      if (!items.length) {
        const li = document.createElement("li");
        li.className = "combo-none";
        li.textContent = "Brak wyników";
        list.appendChild(li);
      }
      const current = items.findIndex((li) => li.dataset.value === select.value);
      active = wanted ? (items.length ? 0 : -1) : current;
      place();
      list.hidden = false;
      input.setAttribute("aria-expanded", "true");
      highlight();
    }

    function close() {
      list.hidden = true;
      input.setAttribute("aria-expanded", "false");
    }

    function choose(value) {
      select.value = value;
      select.dispatchEvent(new Event("change", { bubbles: true }));
      sync();
      close();
    }

    list.addEventListener("mousedown", (event) => {
      const li = event.target.closest(".combo-option");
      event.preventDefault(); // nie zabieraj fokusu z pola
      if (li) choose(li.dataset.value);
    });
    input.addEventListener("focus", () => {
      input.select();
      render("");
    });
    input.addEventListener("click", () => {
      if (list.hidden) render("");
    });
    input.addEventListener("input", () => render(input.value));
    input.addEventListener("keydown", (event) => {
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        if (list.hidden) return render("");
        const step = event.key === "ArrowDown" ? 1 : -1;
        active = Math.max(0, Math.min(items.length - 1, active + step));
        highlight();
      } else if (event.key === "Enter") {
        if (!list.hidden) {
          event.preventDefault(); // Enter wybiera, a nie wysyła formularza
          if (items[active]) choose(items[active].dataset.value);
        }
      } else if (event.key === "Escape") {
        close();
        sync();
      } else if (event.key === "Tab" && !list.hidden && input.value && items[active]) {
        choose(items[active].dataset.value);
      }
    });
    input.addEventListener("blur", () => {
      const typed = normalize(input.value.trim());
      if (!typed && !select.required) {
        if (select.value) choose("");
      } else if (typed) {
        const exact = Array.from(select.options).find(
          (o) => o.value && normalize(optionLabel(o)) === typed
        );
        if (exact && exact.value !== select.value) choose(exact.value);
      }
      close();
      sync();
    });
    select.addEventListener("change", sync);
    window.addEventListener("resize", () => !list.hidden && place());
    document.addEventListener(
      "scroll",
      (event) => {
        if (!list.hidden && event.target !== list) place();
      },
      true
    );
    // błąd "pole wymagane" na ukrytej liście: pokaż go przy polu tekstowym
    select.addEventListener("invalid", () => {
      input.classList.add("combo-invalid");
      input.focus();
    });
    select.addEventListener("change", () => input.classList.remove("combo-invalid"));
    sync();
  }

  // ---------- klub kariery jako domyślny klub początkowy ----------

  function careerDefaults(form) {
    try {
      return JSON.parse(form.dataset.careerClubs || "{}");
    } catch {
      return {};
    }
  }

  // lista z data-autosubmit (przełącznik profilu) wysyła formularz od razu
  document.addEventListener("change", (event) => {
    if (event.target.matches && event.target.matches("select[data-autosubmit]")) {
      event.target.form.submit();
    }
  });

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
      origin.dispatchEvent(new Event("change", { bubbles: true })); // odśwież pole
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
  document.addEventListener("DOMContentLoaded", () => {
    prepare(document);
    // po odrzuconym formularzu przewiń do komunikatu z powodem
    const error = document.querySelector(".errors");
    if (error) {
      const details = error.closest("details");
      if (details) details.open = true;
      error.scrollIntoView({ block: "center" });
    }
  });
  // Tabela zawodników jest podmieniana przez HTMX po zmianie filtrów.
  document.addEventListener("htmx:afterSwap", (event) => prepare(event.target));
})();

// ---------- następny / poprzedni zawodnik ----------
// Kliknięcie zawodnika w tabeli lub liście zapamiętuje kolejność widocznych
// zawodników (po filtrach i sortowaniu), a karta zawodnika pokazuje strzałki.
(function () {
  const KEY = "playerNav";
  const PLAYER_PATH = /^\/players\/(\d+)$/;
  const store = {
    get() { try { return JSON.parse(sessionStorage.getItem(KEY)); } catch (e) { return null; } },
    set(v) { try { sessionStorage.setItem(KEY, JSON.stringify(v)); } catch (e) { /* brak pamięci */ } },
  };

  document.addEventListener("click", (event) => {
    const link = event.target.closest("a[href]");
    if (!link || link.closest("#player-nav")) return;
    const url = new URL(link.href, location.href);
    if (url.origin !== location.origin || !PLAYER_PATH.test(url.pathname)) return;
    const list = link.closest("table, ol, ul");
    if (!list) return;
    const ids = [], names = [];
    list.querySelectorAll("a[href]").forEach((a) => {
      const u = new URL(a.href, location.href);
      const m = u.search ? null : u.pathname.match(PLAYER_PATH);
      if (!m || ids.includes(m[1])) return;
      const row = a.closest("tr, li");
      if (row && row.offsetParent === null) return;  // ukryty wiersz
      ids.push(m[1]);
      names.push(a.textContent.trim().replace(/\s+/g, " "));
    });
    if (ids.length > 1) store.set({ ids, names, back: location.pathname + location.search, title: document.title.split(" · ")[0] });
  }, true);

  const nav = document.getElementById("player-nav");
  if (!nav) return;
  const data = store.get();
  const id = nav.dataset.playerId;
  if (!data || !Array.isArray(data.ids)) return;
  const i = data.ids.indexOf(id);
  if (i < 0) return;
  const back = nav.querySelector('[data-nav="back"]');
  back.href = data.back;
  back.textContent = "← " + (data.title || "Wróć do listy");
  const setLink = (el, j) => {
    if (j < 0 || j >= data.ids.length) { el.setAttribute("aria-disabled", "true"); el.removeAttribute("href"); el.querySelector("span").textContent = el.dataset.nav === "next" ? "Następny" : "Poprzedni"; return; }
    el.href = "/players/" + data.ids[j];
    el.querySelector("span").textContent = data.names[j];
  };
  const prev = nav.querySelector('[data-nav="prev"]'), next = nav.querySelector('[data-nav="next"]');
  setLink(prev, i - 1);
  setLink(next, i + 1);
  nav.querySelector('[data-nav="pos"]').textContent = (i + 1) + " / " + data.ids.length;
  nav.querySelector(".player-nav-steps").hidden = false;
  document.addEventListener("keydown", (event) => {
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    if (event.target.closest("input, select, textarea, [contenteditable]")) return;
    const target = event.key === "ArrowRight" ? next : event.key === "ArrowLeft" ? prev : null;
    if (target && target.href) location.href = target.href;
  });
})();

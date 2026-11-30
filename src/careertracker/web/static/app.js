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

  function prepare(root) {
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

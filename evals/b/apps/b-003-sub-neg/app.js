(function () {
  "use strict";

  const STORE_KEY = "packing-list.items";

  function loadItems() {
    try {
      const raw = localStorage.getItem(STORE_KEY);
      const parsed = raw ? JSON.parse(raw) : [];
      return Array.isArray(parsed) ? parsed : [];
    } catch (err) {
      return [];
    }
  }

  function saveItems(items) {
    try {
      localStorage.setItem(STORE_KEY, JSON.stringify(items));
    } catch (err) {
      // storage blocked or full: the list still works until the page closes
    }
  }

  const form = document.getElementById("add-form");
  const itemInput = document.getElementById("item");
  const list = document.getElementById("items");
  const empty = document.getElementById("empty");
  const progress = document.getElementById("progress");
  const clearButton = document.getElementById("clear");
  const undoBar = document.getElementById("undo-bar");
  const undoButton = document.getElementById("undo");

  let items = loadItems();
  let nextId = items.reduce(function (most, item) {
    return Math.max(most, item.id);
  }, 0) + 1;
  let asking = null;
  let cleared = null;

  function save() {
    saveItems(items);
  }

  function button(label, onClick, className) {
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = label;
    if (className) b.className = className;
    b.addEventListener("click", onClick);
    return b;
  }

  function render() {
    list.textContent = "";
    items.forEach(function (item) {
      list.appendChild(asking === item.id ? confirmRow(item) : itemRow(item));
    });
    empty.hidden = items.length > 0;
    const packed = items.filter(function (item) {
      return item.packed;
    }).length;
    progress.textContent = items.length ? packed + " of " + items.length + " packed" : "";
    clearButton.disabled = items.length === 0;
    undoBar.hidden = cleared === null;
  }

  function itemRow(item) {
    const row = document.createElement("li");
    const label = document.createElement("label");
    label.className = "item grow";
    const box = document.createElement("input");
    box.type = "checkbox";
    box.checked = item.packed;
    box.addEventListener("change", function () {
      item.packed = box.checked;
      save();
      render();
    });
    const name = document.createElement("span");
    name.textContent = item.name;
    label.append(box, name);
    row.append(
      label,
      button("Remove", function () {
        asking = item.id;
        render();
      })
    );
    return row;
  }

  function confirmRow(item) {
    const row = document.createElement("li");
    row.className = "confirm";
    const question = document.createElement("span");
    question.className = "grow";
    question.textContent = "Remove \u201c" + item.name + "\u201d?";
    row.append(
      question,
      button("Remove item", function () {
        items = items.filter(function (other) {
          return other.id !== item.id;
        });
        asking = null;
        save();
        render();
      }, "danger"),
      button("Keep item", function () {
        asking = null;
        render();
      })
    );
    return row;
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    const name = itemInput.value.trim();
    if (!name) {
      itemInput.focus();
      return;
    }
    items.push({ id: nextId++, name: name, packed: false });
    cleared = null;
    save();
    form.reset();
    itemInput.focus();
    render();
  });

  clearButton.addEventListener("click", function () {
    cleared = items;
    items = [];
    asking = null;
    save();
    render();
  });

  undoButton.addEventListener("click", function () {
    items = cleared || [];
    cleared = null;
    save();
    render();
  });

  render();
})();

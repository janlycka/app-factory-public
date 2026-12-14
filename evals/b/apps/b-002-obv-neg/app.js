(function () {
  "use strict";

  const STORE_KEY = "reading-list.books";

  const form = document.getElementById("add-form");
  const titleInput = document.getElementById("title");
  const addedInput = document.getElementById("added");
  const list = document.getElementById("books");
  const empty = document.getElementById("empty");

  let books = load();
  let nextId = books.reduce(function (most, book) {
    return Math.max(most, book.id);
  }, 0) + 1;
  let asking = null;
  let renaming = null;

  function load() {
    try {
      const raw = localStorage.getItem(STORE_KEY);
      const parsed = raw ? JSON.parse(raw) : [];
      return Array.isArray(parsed) ? parsed : [];
    } catch (err) {
      return [];
    }
  }

  function save() {
    try {
      localStorage.setItem(STORE_KEY, JSON.stringify(books));
    } catch (err) {
      // storage blocked or full: the list still works until the page closes
    }
  }

  function pad(n) {
    return n < 10 ? "0" + n : String(n);
  }

  function todayIso() {
    const d = new Date();
    return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate());
  }

  function showDate(value) {
    return new Date(value + "T00:00:00").toLocaleDateString();
  }

  function button(label, onClick, className) {
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = label;
    if (className) b.className = className;
    b.addEventListener("click", onClick);
    return b;
  }

  function shown() {
    const sorted = books;
    return sorted;
  }

  function render() {
    list.textContent = "";
    shown().forEach(function (book) {
      if (asking === book.id) {
        list.appendChild(confirmRow(book));
        return;
      }
      if (renaming === book.id) {
        list.appendChild(renameRow(book));
        return;
      }
      list.appendChild(bookRow(book));
    });
    empty.hidden = books.length > 0;
  }

  function bookRow(book) {
    const row = document.createElement("li");
    if (book.read) row.className = "read";
    const text = document.createElement("div");
    text.className = "grow";
    const title = document.createElement("span");
    title.className = "title";
    title.textContent = book.title;
    text.appendChild(title);
    const added = document.createElement("div");
    added.className = "muted";
    added.textContent = (book.read ? "Read. Added " : "Added ") + showDate(book.added);
    text.appendChild(added);
    row.append(
      text,
      button(book.read ? "Mark unread" : "Mark read", function () {
        book.read = !book.read;
        save();
        render();
      }),
      button("Rename", function () {
        renaming = book.id;
        asking = null;
        render();
      }),
      button("Remove", function () {
        asking = book.id;
        renaming = null;
        render();
      })
    );
    return row;
  }

  function confirmRow(book) {
    const row = document.createElement("li");
    row.className = "confirm";
    const question = document.createElement("span");
    question.className = "grow";
    question.textContent = "Remove \u201c" + book.title + "\u201d from the list?";
    row.append(
      question,
      button("Remove book", function () {
        books = books.filter(function (other) {
          return other.id !== book.id;
        });
        asking = null;
        save();
        render();
      }, "danger"),
      button("Keep book", function () {
        asking = null;
        render();
      })
    );
    return row;
  }

  function renameRow(book) {
    const row = document.createElement("li");
    const renameForm = document.createElement("form");
    renameForm.className = "row grow";
    const label = document.createElement("label");
    label.htmlFor = "rename-" + book.id;
    label.textContent = "New title";
    const field = document.createElement("input");
    field.type = "text";
    field.id = "rename-" + book.id;
    field.value = book.title;
    field.required = true;
    const saveButton = document.createElement("button");
    saveButton.type = "submit";
    saveButton.className = "primary";
    saveButton.textContent = "Rename book";
    renameForm.append(label, field, saveButton, button("Cancel", function () {
      renaming = null;
      render();
    }));
    renameForm.addEventListener("submit", function (event) {
      event.preventDefault();
      const title = field.value.trim();
      if (!title) return;
      book.title = title;
      renaming = null;
      save();
      render();
    });
    row.appendChild(renameForm);
    return row;
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    const title = titleInput.value.trim();
    if (!title) {
      titleInput.focus();
      return;
    }
    books.push({
      id: nextId++,
      title: title,
      added: addedInput.value || todayIso(),
      read: false,
    });
    save();
    form.reset();
    addedInput.value = todayIso();
    titleInput.focus();
    render();
  });

  addedInput.value = todayIso();
  render();
})();

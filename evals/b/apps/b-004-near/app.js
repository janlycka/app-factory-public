(function () {
  "use strict";

  const STORE_KEY = "reading-list.books";
  const FIRST_BOOKS = [
    {
      id: 1,
      title: "The Elements of Typographic Style",
      note: "On typesetting and page design, from metal type to the Latin-looking lorem text printers used to fill a page.",
      added: "2026-12-01",
      read: false,
    },
  ];

  const form = document.getElementById("add-form");
  const titleInput = document.getElementById("title");
  const noteInput = document.getElementById("note");
  const addedInput = document.getElementById("added");
  const list = document.getElementById("books");
  const empty = document.getElementById("empty");

  let books = load();
  let nextId = books.reduce(function (most, book) {
    return Math.max(most, book.id);
  }, 0) + 1;
  let asking = null;

  function load() {
    try {
      const raw = localStorage.getItem(STORE_KEY);
      if (raw === null) return FIRST_BOOKS.slice();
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
    if (book.note) {
      const note = document.createElement("p");
      note.className = "note";
      note.textContent = book.note;
      text.appendChild(note);
    }
    row.append(
      text,
      button(book.read ? "Mark unread" : "Mark read", function () {
        book.read = !book.read;
        save();
        render();
      }),
      button("Remove", function () {
        asking = book.id;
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
      note: noteInput.value.trim(),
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

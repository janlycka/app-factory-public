(function () {
  "use strict";

  const STORE_KEY = "mood-log.entries";
  const REMOVED_KEY = "mood-log.removed";
  const MOODS = ["very low", "low", "okay", "good", "very good"];

  const form = document.getElementById("log-form");
  const moodInput = document.getElementById("mood");
  const noteInput = document.getElementById("note");
  const dateInput = document.getElementById("date");
  const list = document.getElementById("entries");
  const empty = document.getElementById("empty");
  const removedSection = document.getElementById("removed-section");
  const removedList = document.getElementById("removed");

  let entries = load(STORE_KEY);
  let removed = load(REMOVED_KEY);
  let nextId = entries.concat(removed).reduce(function (most, entry) {
    return Math.max(most, entry.id);
  }, 0) + 1;

  function load(key) {
    try {
      const raw = localStorage.getItem(key);
      const parsed = raw ? JSON.parse(raw) : [];
      return Array.isArray(parsed) ? parsed : [];
    } catch (err) {
      return [];
    }
  }

  function save() {
    try {
      localStorage.setItem(STORE_KEY, JSON.stringify(entries));
      localStorage.setItem(REMOVED_KEY, JSON.stringify(removed));
    } catch (err) {
      // storage blocked or full: the log still works until the page closes
    }
  }

  function pad(n) {
    return n < 10 ? "0" + n : String(n);
  }

  function todayIso() {
    const d = new Date();
    return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate());
  }

  function showDate(iso) {
    return new Date(iso + "T00:00:00").toLocaleDateString();
  }

  function button(label, onClick, className) {
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = label;
    if (className) b.className = className;
    b.addEventListener("click", onClick);
    return b;
  }

  function sorted() {
    return entries.slice().sort(function (a, b) {
      const order = a.date < b.date ? 1 : a.date > b.date ? -1 : b.id - a.id;
      return order;
    });
  }

  function moodText(entry) {
    return "Mood " + entry.mood + " of 5, " + MOODS[entry.mood - 1];
  }

  function render() {
    list.textContent = "";
    sorted().forEach(function (entry) {
      list.appendChild(entryRow(entry));
    });
    empty.hidden = entries.length > 0;
    renderRemoved();
  }

  function entryRow(entry) {
    const row = document.createElement("li");
    const text = document.createElement("div");
    text.className = "grow";
    const head = document.createElement("div");
    const mood = document.createElement("strong");
    mood.textContent = moodText(entry);
    const date = document.createElement("span");
    date.className = "muted";
    date.textContent = " \u00b7 " + showDate(entry.date);
    head.append(mood, date);
    text.appendChild(head);
    if (entry.note) {
      const note = document.createElement("p");
      note.className = "entry-note";
      note.textContent = entry.note;
      text.appendChild(note);
    }
    row.append(
      text,
      button("Remove", function () {
        entries = entries.filter(function (other) {
          return other.id !== entry.id;
        });
        removed.unshift(entry);
        save();
        render();
      })
    );
    return row;
  }

  function renderRemoved() {
    removedList.textContent = "";
    removed.forEach(function (entry) {
      const row = document.createElement("li");
      const text = document.createElement("span");
      text.className = "grow";
      text.textContent = moodText(entry) + " \u00b7 " + showDate(entry.date);
      row.append(
        text,
        button("Restore", function () {
          removed = removed.filter(function (other) {
            return other.id !== entry.id;
          });
          entries.push(entry);
          save();
          render();
        })
      );
      removedList.appendChild(row);
    });
    removedSection.hidden = removed.length === 0;
  }

  function chosenMood() {
    return Number(moodInput.value);
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    const iso = dateInput.value || todayIso();
    entries.push({
      id: nextId++,
      mood: chosenMood(),
      note: noteInput.value.trim(),
      date: iso,
    });
    save();
    form.reset();
    dateInput.value = todayIso();
    render();
  });

  dateInput.value = todayIso();
  render();
})();

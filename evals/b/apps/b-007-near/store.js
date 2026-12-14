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

  window.packingStore = { load: loadItems, save: saveItems };
})();

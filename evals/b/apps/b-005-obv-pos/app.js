(function () {
  "use strict";

  const BASE_SERVINGS = 4;
  const MAX_SERVINGS = 40;
  const INGREDIENTS = [
    { name: "plain flour", amount: 200, unit: "g" },
    { name: "milk", amount: 300, unit: "ml" },
    { name: "eggs", amount: 2, unit: "" },
    { name: "melted butter", amount: 30, unit: "g" },
    { name: "sugar", amount: 1, unit: "tbsp" },
    { name: "salt", amount: 0.25, unit: "tsp" },
  ];
  const FRACTIONS = { 0.25: "\u00bc", 0.5: "\u00bd", 0.75: "\u00be" };

  const form = document.getElementById("scale-form");
  const servingsInput = document.getElementById("servings");
  const list = document.getElementById("ingredients");
  const count = document.getElementById("count");
  const hint = document.getElementById("hint");
  const fractionsBox = document.getElementById("fractions");

  function formatAmount(value) {
    if (fractionsBox.checked) {
      const whole = Math.floor(value);
      const rest = Math.round((value - whole) * 4) / 4;
      if (rest === 1) return String(whole + 1);
      if (rest === 0) return String(whole);
      return (whole > 0 ? String(whole) : "") + FRACTIONS[rest];
    }
    return String(Math.round(value * 10) / 10);
  }

  function line(item, servings) {
    let amount = (item.amount * servings) / BASE_SERVINGS;
    let unit = item.unit;
    return formatAmount(amount) + (unit ? " " + unit : "") + " " + item.name;
  }

  function render(servings) {
    list.textContent = "";
    count.textContent = servings === null ? "\u2026" : String(servings);
    hint.hidden = servings !== null;
    INGREDIENTS.forEach(function (item) {
      const row = document.createElement("li");
      row.textContent = servings === null ? item.name : line(item, servings);
      list.appendChild(row);
    });
  }

  function readServings() {
    const value = Number(servingsInput.value);
    if (!servingsInput.value || !Number.isFinite(value) || value < 1) return null;
    return Math.min(MAX_SERVINGS, Math.round(value));
  }

  function setServings(value) {
    const servings = Math.max(1, Math.min(MAX_SERVINGS, Math.round(value)));
    servingsInput.value = String(servings);
    render(servings);
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    const servings = readServings();
    if (servings !== null) setServings(servings);
  });

  fractionsBox.addEventListener("change", function () {
    render(readServings());
  });

  render(readServings());
})();

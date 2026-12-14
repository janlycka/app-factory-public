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
  const US_UNITS = {
    g: { unit: "oz", per: 28.35 },
    ml: { unit: "cups", per: 240 },
  };

  const form = document.getElementById("scale-form");
  const servingsInput = document.getElementById("servings");
  const list = document.getElementById("ingredients");
  const count = document.getElementById("count");
  const unitsBox = document.getElementById("units");
  const unitsCurrent = document.getElementById("units-current");
  const unitsOptions = document.getElementById("units-options");
  let units = "metric";

  function formatAmount(value) {
    return String(Math.round(value * 10) / 10);
  }

  function line(item, servings) {
    let amount = (item.amount * servings) / BASE_SERVINGS;
    let unit = item.unit;
    if (units === "us" && US_UNITS[unit]) {
      amount = amount / US_UNITS[unit].per;
      unit = US_UNITS[unit].unit;
    }
    return formatAmount(amount) + (unit ? " " + unit : "") + " " + item.name;
  }

  function render(servings) {
    list.textContent = "";
    count.textContent = String(servings);
    INGREDIENTS.forEach(function (item) {
      const row = document.createElement("li");
      row.textContent = line(item, servings);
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

  unitsCurrent.addEventListener("click", function () {
    unitsOptions.hidden = !unitsOptions.hidden;
  });

  unitsOptions.addEventListener("click", function (event) {
    const option = event.target.closest(".select-option");
    if (!option) return;
    units = option.dataset.value;
    unitsCurrent.textContent = option.textContent;
    unitsOptions.hidden = true;
    render(readServings());
  });

  document.addEventListener("click", function (event) {
    if (!unitsBox.contains(event.target)) unitsOptions.hidden = true;
  });

  render(readServings());
})();

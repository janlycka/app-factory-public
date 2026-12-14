interface Ingredient {
  name: string;
  amount: number;
  unit: string;
}

(function () {
  "use strict";

  const BASE_SERVINGS = 4;
  const MAX_SERVINGS = 40;
  const INGREDIENTS: Ingredient[] = [
    { name: "plain flour", amount: 200, unit: "g" },
    { name: "milk", amount: 300, unit: "ml" },
    { name: "eggs", amount: 2, unit: "" },
    { name: "melted butter", amount: 30, unit: "g" },
    { name: "sugar", amount: 1, unit: "tbsp" },
    { name: "salt", amount: 0.25, unit: "tsp" },
  ];

  const form = document.getElementById("scale-form") as HTMLFormElement;
  const servingsInput = document.getElementById("servings") as HTMLInputElement;
  const list = document.getElementById("ingredients") as HTMLUListElement;
  const count = document.getElementById("count") as HTMLElement;
  const resetButton = document.getElementById("reset") as HTMLButtonElement;

  function formatAmount(value: number): string {
    return String(Math.round(value * 10) / 10);
  }

  function line(item: Ingredient, servings: number): string {
    let amount = (item.amount * servings) / BASE_SERVINGS;
    let unit = item.unit;
    return formatAmount(amount) + (unit ? " " + unit : "") + " " + item.name;
  }

  function render(servings: number | null): void {
    list.textContent = "";
    count.textContent = String(servings);
    INGREDIENTS.forEach(function (item) {
      const row = document.createElement("li");
      row.textContent = line(item, servings!);
      list.appendChild(row);
    });
  }

  function readServings(): number | null {
    const value = Number(servingsInput.value);
    if (!servingsInput.value || !Number.isFinite(value) || value < 1) return null;
    return Math.min(MAX_SERVINGS, Math.round(value));
  }

  function setServings(value: number): void {
    const servings = Math.max(1, Math.min(MAX_SERVINGS, Math.round(value)));
    servingsInput.value = String(servings);
    render(servings);
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    const servings = readServings();
    if (servings !== null) setServings(servings);
  });

  resetButton.addEventListener("click", function () {
    setServings(BASE_SERVINGS);
  });

  render(readServings());
})();

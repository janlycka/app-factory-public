(function () {
  "use strict";

  const display = document.getElementById("display");
  const startButton = document.getElementById("start");
  const stopButton = document.getElementById("stop");
  const lapButton = document.getElementById("lap");
  const resetButton = document.getElementById("reset");
  const lapList = document.getElementById("laps");
  const noLaps = document.getElementById("no-laps");

  let running = false;
  let startedAt = 0;
  let elapsedBefore = 0;
  let lastLapTotal = 0;
  let laps = [];
  let ticker = null;

  function pad(n) {
    return n < 10 ? "0" + n : String(n);
  }

  function format(ms) {
    const tenths = Math.floor(ms / 100) % 10;
    const seconds = Math.floor(ms / 1000) % 60;
    const minutes = Math.floor(ms / 60000);
    return pad(minutes) + ":" + pad(seconds) + "." + tenths;
  }

  function elapsed() {
    return running ? elapsedBefore + (performance.now() - startedAt) : elapsedBefore;
  }

  function show() {
    const total = elapsed();
    display.textContent = format(total);
  }

  function renderLaps() {
    lapList.textContent = "";
    laps.forEach(function (lap, i) {
      const item = document.createElement("li");
      const name = document.createElement("span");
      name.className = "lap-name";
      name.textContent = "Lap " + (i + 1);
      const time = document.createElement("span");
      time.textContent = format(lap.time);
      const total = document.createElement("span");
      total.textContent = "total " + format(lap.total);
      item.append(name, time, total);
      lapList.appendChild(item);
    });
    noLaps.hidden = laps.length > 0;
  }

  function setButtons() {
    startButton.disabled = running;
    stopButton.disabled = !running;
    lapButton.disabled = !running;
  }

  function start() {
    if (running) return;
    running = true;
    startedAt = performance.now();
    ticker = setInterval(show, 100);
    setButtons();
  }

  function stop() {
    if (!running) return;
    elapsedBefore = elapsed();
    running = false;
    clearInterval(ticker);
    show();
    setButtons();
  }

  function recordLap() {
    if (!running) return;
    const total = elapsed();
    laps.push({ time: total - lastLapTotal, total: total });
    lastLapTotal = total;
    renderLaps();
  }

  function reset() {
    stop();
    elapsedBefore = 0;
    lastLapTotal = 0;
    laps = [];
    show();
    renderLaps();
  }

  startButton.addEventListener("click", start);
  stopButton.addEventListener("click", stop);
  lapButton.addEventListener("click", recordLap);
  resetButton.addEventListener("click", reset);

  show();
  renderLaps();
  setButtons();
})();

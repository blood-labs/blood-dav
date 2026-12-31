"use strict";

const navigation = document.querySelector("#navigation");
const menuButton = document.querySelector(".menu-toggle");
const narrow = window.matchMedia("(max-width:46rem)");
function showNavigation(open) {
  menuButton.setAttribute("aria-expanded", String(open));
  menuButton.setAttribute("aria-label", open ? "Close navigation" : "Open navigation");
  navigation.classList.toggle("visible", open);
}
menuButton.hidden = false;
menuButton.addEventListener("click", event => {
  const opening = !navigation.classList.contains("visible");
  showNavigation(opening);
  if (event.detail === 0 && opening) navigation.querySelector("a").focus();
});
document.addEventListener("click", (e) => {
  if (!menuButton.contains(e.target)) showNavigation(false);
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && navigation.classList.contains("visible")) {
    showNavigation(false);
    menuButton.focus();
  }
});
document.addEventListener("focusin", (event) => {
  if (!menuButton.contains(event.target) && !navigation.contains(event.target)) showNavigation(false);
});
narrow.addEventListener("change", () => showNavigation(false));

// Small points of light in the night sky, behind the text and above the mountains.
const sky = document.querySelector(".sky");
const stars = [[36,13],[12,5],[38,28],[44,8],[86,9],[90,15],[49,31],[18,77],[49,17],[34,36],[94,21],[40,7],[57,6],[51,10],[87,23],[42,38],[7,21],[96,4],[45,25],[24,7],[12,72],[4,68],[33,64],[46,40]];
stars.forEach(([x,y],n) => {
  const point = document.createElement("i");
  if (n % 4 === 0) point.className = "spark";
  point.style.left = x + "%";
  point.style.top = y + "%";
  point.style.animationDelay = "-" + (n * 1.31 % 5.5) + "s";
  point.style.animationDuration = 3.8 + (n * .814 % 3.5) + "s";
  sky.append(point);
});

// benchmarks/hosted/52751184289, ordered blood-dav v0.7.0, Apache, rclone.
// Medians except full-run p95. Times in ms, peak RSS in MiB.
const measurements = {
  x86: {
    total: [17.05, 25.07, 80.19],
    p95:   [18.29, 28.49, 87.64],
    cpu:   [10.86, 15.52, 86.52],
    ready: [1.99, 6.12, 54.27],
    rss:   [4.84, 5.59, 46.52]
  },
  arm: {
    total: [16.31, 23.76, 67.82],
    p95:   [17.38, 24.77, 99.58],
    cpu:   [9.19, 13.15, 69.13],
    ready: [1.71, 4.82, 44.20],
    rss:   [4.10, 5.14, 44.25]
  }
};
let architecture = "x86";
const metric = document.querySelector("#metric");
const statistic = document.querySelector("#statistic");
const rows = document.querySelectorAll(".bars li");
function renderChart() {
  const values = measurements[architecture][metric.value];
  statistic.textContent = metric.value === "p95" ? "95th percentile" : "Median";
  const units = metric.value === "rss" ? " MiB" : " ms";
  const max = Math.max(...values);
  rows.forEach((row, i) => {
    row.querySelector(".track i").style.setProperty("--value", (values[i] / max * 100) + "%");
    row.querySelector(".amount").textContent = values[i].toFixed(2) + units;
  });
}
metric.addEventListener("change", renderChart);
const processors = document.querySelectorAll("[data-arch]");
processors.forEach(btn => btn.addEventListener("click", () => {
  architecture = btn.dataset.arch;
  processors.forEach(other => other.setAttribute("aria-pressed", String(other === btn)));
  renderChart();
}));
renderChart();

const setupButtons = document.querySelectorAll("[data-mode]");
setupButtons.forEach(btn => btn.addEventListener("click", () => {
  setupButtons.forEach(other => {
    const active = btn === other;
    other.setAttribute("aria-pressed", String(active));
    document.getElementById(other.dataset.mode + "-mode").hidden = !active;
  });
  document.querySelector("#copy-message").textContent = "";
}));

const copyStatus = document.querySelector("#copy-message");
for (const snippet of document.querySelectorAll(".snippet")) {
  const code = snippet.querySelector("code");
  const button = document.createElement("button");
  const noun = code.classList.contains("command") ? "command" : "prompt";
  button.type = "button";
  button.className = "copy";
  button.setAttribute("aria-label", "Copy " + noun);
  button.innerHTML = '<svg class="icon" aria-hidden="true"><use href="#copy"/></svg><span>Copy</span>';
  snippet.append(button);
  let timer;
  button.addEventListener("click", async () => {
    clearTimeout(timer);
    let success = false;
    try {
      await navigator.clipboard.writeText(code.textContent.trim());
      success = true;
    } catch {
      const range = document.createRange();
      range.selectNodeContents(code);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      try { success = document.execCommand("copy"); } catch { /* Leave the text selected. */ }
      if (success) selection.removeAllRanges();
    }
    button.querySelector("use").setAttribute("href", success ? "#check" : "#copy");
    const message = success ? "Copied" : "Select and copy";
    button.querySelector("span").textContent = message;
    button.toggleAttribute("data-copied", success);
    copyStatus.textContent = success ? "Copied the " + noun + " to the clipboard." : "Use your device’s Copy action on the selected text.";
    timer = setTimeout(() => {
      button.removeAttribute("data-copied");
      button.querySelector("use").setAttribute("href", "#copy");
      button.querySelector("span").textContent = "Copy";
      copyStatus.textContent = "";
    }, 2300);
  });
}

async function showGitHubStars() {
  const link = document.querySelector(".github");
  const stars = link.querySelector(".stars");
  try {
    const response = await fetch("https://api.github.com/repos/blood-labs/blood-dav", {
      credentials: "omit",
      signal: AbortSignal.timeout(5000)
    });
    if (!response.ok) return;
    const { stargazers_count: count } = await response.json();
    if (!Number.isSafeInteger(count) || count < 0) return;
    const display = new Intl.NumberFormat("en", { notation: "compact" }).format(count);
    stars.textContent = "★ " + display;
    link.setAttribute("aria-label", `GitHub, ${count} ${count === 1 ? "star" : "stars"}`);
    stars.hidden = false;
  } catch {
    // Keep the original GitHub link when the public API is unavailable.
  }
}
showGitHubStars();

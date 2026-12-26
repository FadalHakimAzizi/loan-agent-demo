// The pages work without this file. It adds what HTMX leaves to us.
"use strict";

const problem = document.getElementById("gangguan");
let openSections = [];

// The server gave no usable answer: say so, and leave the page as it is. The form then still holds
// the same idempotency key, so pressing the button again repeats the same request.
function showProblem(event) {
  problem.textContent =
    event.target.dataset.problem ?? "Koneksi bermasalah, jadi halaman ini mungkin belum terbaru.";
  problem.hidden = false;
}

for (const name of ["htmx:sendError", "htmx:timeout", "htmx:responseError"]) {
  document.addEventListener(name, showProblem);
}

// A refresh during a review must not close the parts of the trace that the officer is reading.
document.addEventListener("htmx:beforeSwap", () => {
  openSections = [...document.querySelectorAll("details[open]")].map((section) => section.id);
});
document.addEventListener("htmx:afterSwap", () => {
  problem.hidden = true;
  for (const id of openSections) {
    document.getElementById(id)?.setAttribute("open", "");
  }
});

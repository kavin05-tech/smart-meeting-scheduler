document.addEventListener("DOMContentLoaded", () => {
  const savedTheme = localStorage.getItem("sms-theme");
  if (savedTheme === "dark") document.body.classList.add("dark");

  document.querySelectorAll("[data-bs-toggle='tooltip']").forEach((el) => new bootstrap.Tooltip(el));
  document.querySelectorAll(".toast").forEach((el) => new bootstrap.Toast(el, { delay: 3800 }).show());

  document.querySelectorAll(".date-today").forEach((input) => {
    if (!input.value) input.value = new Date().toISOString().slice(0, 10);
  });

  document.querySelectorAll(".confirm-form").forEach((form) => {
    form.addEventListener("submit", (event) => {
      if (!confirm("Confirm this action?")) event.preventDefault();
    });
  });

  document.querySelectorAll("form").forEach((form) => {
    form.addEventListener("submit", (event) => {
      if (!form.checkValidity()) {
        event.preventDefault();
        event.stopPropagation();
      } else {
        document.getElementById("spinner").classList.add("show");
      }
      form.classList.add("was-validated");
    });
  });

  const darkToggle = document.getElementById("darkToggle");
  if (darkToggle) {
    darkToggle.addEventListener("click", () => {
      document.body.classList.toggle("dark");
      localStorage.setItem("sms-theme", document.body.classList.contains("dark") ? "dark" : "light");
    });
  }
});

function makeBarChart(canvasId, labels, values, label, color) {
  const canvas = document.getElementById(canvasId);
  if (!canvas || typeof Chart === "undefined") return;
  new Chart(canvas, {
    type: "bar",
    data: {
      labels,
      datasets: [{ label, data: values, backgroundColor: color, borderRadius: 6 }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: {
        y: { beginAtZero: true, grid: { color: "rgba(100,116,139,.18)" } },
        x: { grid: { display: false } }
      }
    }
  });
}

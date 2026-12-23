/**
 * CivicPulse - Admin Analytics Charts (Chart.js)
 * Reads dynamically computed JSON counts from #adminAnalyticsData.
 */

document.addEventListener("DOMContentLoaded", () => {
  const dataEl = document.getElementById("adminAnalyticsData");
  const errorBox = document.getElementById("analyticsChartError");
  if (!dataEl) return;

  if (typeof Chart === "undefined") {
    if (errorBox) {
      errorBox.textContent =
        "Chart.js failed to load. Please check your internet connection or browser tracking settings.";
      errorBox.classList.remove("d-none");
    }
    return;
  }

  let payload;
  try {
    payload = JSON.parse(dataEl.textContent || "{}");
  } catch (err) {
    return;
  }

  const palette = ["#0f2942", "#0d9488", "#0284c7", "#d97706", "#dc2626", "#64748b"];

  const categoryCanvas = document.getElementById("categoryChart");
  if (categoryCanvas && payload.by_category) {
    new Chart(categoryCanvas, {
      type: "bar",
      data: {
        labels: payload.by_category.labels,
        datasets: [
          {
            label: "Complaints",
            data: payload.by_category.counts,
            backgroundColor: "#0d9488",
            borderRadius: 6,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: { y: { beginAtZero: true, ticks: { precision: 0 } } },
      },
    });
  }

  const cityCanvas = document.getElementById("cityChart");
  if (cityCanvas && payload.by_city) {
    new Chart(cityCanvas, {
      type: "doughnut",
      data: {
        labels: payload.by_city.labels,
        datasets: [
          {
            data: payload.by_city.counts,
            backgroundColor: palette.slice(0, payload.by_city.labels.length),
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { position: "bottom" } },
      },
    });
  }

  const deptCanvas = document.getElementById("departmentChart");
  if (deptCanvas && payload.by_department) {
    new Chart(deptCanvas, {
      type: "bar",
      data: {
        labels: payload.by_department.labels,
        datasets: [
          {
            label: "Assigned",
            data: payload.by_department.counts,
            backgroundColor: "#0f2942",
            borderRadius: 6,
          },
        ],
      },
      options: {
        indexAxis: "y",
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: { x: { beginAtZero: true, ticks: { precision: 0 } } },
      },
    });
  }

  const monthlyCanvas = document.getElementById("monthlyChart");
  if (monthlyCanvas && payload.by_month) {
    new Chart(monthlyCanvas, {
      type: "line",
      data: {
        labels: payload.by_month.labels,
        datasets: [
          {
            label: "Complaints Logged",
            data: payload.by_month.counts,
            borderColor: "#0284c7",
            backgroundColor: "rgba(2, 132, 199, 0.14)",
            fill: true,
            tension: 0.25,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: { y: { beginAtZero: true, ticks: { precision: 0 } } },
      },
    });
  }
});

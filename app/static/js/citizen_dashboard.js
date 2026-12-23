/**
 * CivicPulse - Citizen Dashboard Filtering
 * Filters desktop table rows and mobile stacked cards together by status and search text.
 */

document.addEventListener("DOMContentLoaded", () => {
  const searchInput = document.getElementById("complaintSearch");
  const statusFilter = document.getElementById("statusFilter");
  const countLabel = document.getElementById("visibleComplaintCount");
  const noMatchesBox = document.getElementById("noFilterMatches");
  const resetBtn = document.getElementById("resetFiltersBtn");

  const tableRows = Array.from(document.querySelectorAll("tbody .cp-complaint-item"));
  const mobileCards = Array.from(document.querySelectorAll("#mobileComplaintList .cp-complaint-item"));
  const totalComplaints = tableRows.length || mobileCards.length;

  if (!searchInput || !statusFilter || totalComplaints === 0) {
    return;
  }

  function applyFilters() {
    const query = searchInput.value.trim().toLowerCase();
    const selectedStatus = statusFilter.value;

    const filterGroup = (elements) => {
      let visible = 0;
      elements.forEach((el) => {
        const rowStatus = el.dataset.status || "";
        const searchBlob = el.dataset.search || "";
        const matchesStatus = selectedStatus === "all" || rowStatus === selectedStatus;
        const matchesQuery = !query || searchBlob.includes(query);
        const show = matchesStatus && matchesQuery;

        el.classList.toggle("d-none", !show);
        if (show) visible += 1;
      });
      return visible;
    };

    const visibleDesktop = filterGroup(tableRows);
    const visibleMobile = filterGroup(mobileCards);
    const visibleCount = tableRows.length ? visibleDesktop : visibleMobile;

    if (countLabel) {
      countLabel.textContent = `Showing ${visibleCount} of ${totalComplaints} complaints`;
    }
    if (noMatchesBox) {
      noMatchesBox.classList.toggle("d-none", visibleCount > 0);
    }
  }

  searchInput.addEventListener("input", applyFilters);
  statusFilter.addEventListener("change", applyFilters);

  if (resetBtn) {
    resetBtn.addEventListener("click", () => {
      searchInput.value = "";
      statusFilter.value = "all";
      applyFilters();
    });
  }
});

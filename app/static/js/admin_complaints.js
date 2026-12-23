/**
 * CivicPulse - Admin Complaint Management Filtering & Pagination
 * Combines search query, City, Category, Priority, Status, Overdue toggle,
 * and Page Size across desktop table rows and mobile stacked cards.
 * Resets to Page 1 whenever any filter/search/page-size control changes.
 */

document.addEventListener("DOMContentLoaded", () => {
  const searchInput = document.getElementById("adminSearchInput");
  const cityFilter = document.getElementById("adminCityFilter");
  const categoryFilter = document.getElementById("adminCategoryFilter");
  const priorityFilter = document.getElementById("adminPriorityFilter");
  const statusFilter = document.getElementById("adminStatusFilter");
  const overdueFilter = document.getElementById("adminOverdueFilter");
  const pageSizeSelect = document.getElementById("adminPageSize");
  const countLabel = document.getElementById("adminVisibleCount");
  const noMatchesBox = document.getElementById("adminNoMatches");
  const resetBtn = document.getElementById("adminResetFiltersBtn");
  const paginationNav = document.getElementById("adminPaginationNav");
  const pageInfo = document.getElementById("adminPageInfo");
  const paginationList = document.getElementById("adminPaginationList");

  const container = document.getElementById("adminComplaintsContainer");
  const filterForm = document.getElementById("adminFilterForm");
  const sortSelect = document.getElementById("adminSortSelect");

  if (container && container.dataset.serverPaginated === "true") {
    if (filterForm) {
      [cityFilter, categoryFilter, priorityFilter, statusFilter, overdueFilter, pageSizeSelect, sortSelect].forEach(
        (el) => {
          if (el) {
            el.addEventListener("change", () => filterForm.submit());
          }
        }
      );
    }
    return;
  }

  const tableRows = Array.from(document.querySelectorAll("tbody .cp-admin-row"));
  const mobileCards = Array.from(document.querySelectorAll("#adminMobileList .cp-admin-row"));
  const totalComplaints = tableRows.length || mobileCards.length;

  if (!searchInput || totalComplaints === 0) {
    return;
  }

  let currentPage = 1;

  function matchesFilters(el) {
    const query = searchInput.value.trim().toLowerCase();
    const city = cityFilter ? cityFilter.value : "all";
    const category = categoryFilter ? categoryFilter.value : "all";
    const priority = priorityFilter ? priorityFilter.value : "all";
    const status = statusFilter ? statusFilter.value : "all";
    const onlyOverdue = overdueFilter ? overdueFilter.checked : false;

    const matchCity = city === "all" || el.dataset.city === city;
    const matchCategory = category === "all" || el.dataset.category === category;
    const matchPriority = priority === "all" || el.dataset.priority === priority;
    const matchStatus = status === "all" || el.dataset.status === status;
    const matchOverdue = !onlyOverdue || el.dataset.overdue === "true";
    const matchQuery = !query || (el.dataset.search || "").includes(query);

    return matchCity && matchCategory && matchPriority && matchStatus && matchOverdue && matchQuery;
  }

  function renderPaginationControls(totalMatches, totalPages) {
    if (!paginationNav || !paginationList || !pageInfo) return;

    paginationNav.classList.toggle("d-none", totalMatches === 0);
    pageInfo.textContent = `Page ${currentPage} of ${totalPages}`;
    paginationList.innerHTML = "";

    const addButton = (label, targetPage, disabled, active = false) => {
      const li = document.createElement("li");
      li.className = `page-item${disabled ? " disabled" : ""}${active ? " active" : ""}`;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "page-link";
      btn.textContent = label;
      if (!disabled) {
        btn.addEventListener("click", () => {
          currentPage = targetPage;
          applyFiltersAndPagination();
        });
      }
      li.appendChild(btn);
      paginationList.appendChild(li);
    };

    addButton("Previous", currentPage - 1, currentPage <= 1);
    for (let p = 1; p <= totalPages; p += 1) {
      addButton(String(p), p, false, p === currentPage);
    }
    addButton("Next", currentPage + 1, currentPage >= totalPages);
  }

  function applyFiltersAndPagination() {
    const pageSize = pageSizeSelect ? parseInt(pageSizeSelect.value, 10) || 5 : 5;

    const paginateGroup = (elements) => {
      const matched = elements.filter(matchesFilters);
      const totalPages = Math.max(1, Math.ceil(matched.length / pageSize));
      if (currentPage > totalPages) currentPage = totalPages;

      const startIdx = (currentPage - 1) * pageSize;
      const endIdx = startIdx + pageSize;
      const pageItems = new Set(matched.slice(startIdx, endIdx));

      elements.forEach((el) => {
        el.classList.toggle("d-none", !pageItems.has(el));
      });
      return { matchedCount: matched.length, visibleOnPage: pageItems.size, totalPages };
    };

    const desktopStats = tableRows.length ? paginateGroup(tableRows) : null;
    const mobileStats = mobileCards.length ? paginateGroup(mobileCards) : null;
    const stats = desktopStats || mobileStats || { matchedCount: 0, visibleOnPage: 0, totalPages: 1 };

    if (countLabel) {
      countLabel.textContent = `Showing ${stats.visibleOnPage} of ${stats.matchedCount} matching (${totalComplaints} total)`;
    }
    if (noMatchesBox) {
      noMatchesBox.classList.toggle("d-none", stats.matchedCount > 0);
    }
    renderPaginationControls(stats.matchedCount, stats.totalPages);
  }

  const resetToFirstPageAndApply = () => {
    currentPage = 1;
    applyFiltersAndPagination();
  };

  searchInput.addEventListener("input", resetToFirstPageAndApply);
  [cityFilter, categoryFilter, priorityFilter, statusFilter, overdueFilter, pageSizeSelect].forEach((el) => {
    if (el) el.addEventListener("change", resetToFirstPageAndApply);
  });

  if (resetBtn) {
    resetBtn.addEventListener("click", () => {
      searchInput.value = "";
      if (cityFilter) cityFilter.value = "all";
      if (categoryFilter) categoryFilter.value = "all";
      if (priorityFilter) priorityFilter.value = "all";
      if (statusFilter) statusFilter.value = "all";
      if (overdueFilter) overdueFilter.checked = false;
      resetToFirstPageAndApply();
    });
  }

  applyFiltersAndPagination();
});

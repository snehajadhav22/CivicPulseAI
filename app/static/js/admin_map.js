/**
 * CivicPulse - Admin Problem Locations Map
 * Expects GeoJSON [longitude, latitude] coordinates in #adminMapData JSON script.
 * Builds popup DOM nodes safely with textContent (no raw HTML injection).
 */

const ADMIN_CITY_VIEWS = {
  all: { lat: 19.25, lon: 73.35, zoom: 8 },
  Mumbai: { lat: 19.076, lon: 72.8777, zoom: 12 },
  Pune: { lat: 18.5204, lon: 73.8567, zoom: 12 },
  Nashik: { lat: 19.9975, lon: 73.7898, zoom: 12 },
};

const PRIORITY_COLORS = {
  High: "#dc2626",
  Medium: "#d97706",
  Low: "#0284c7",
};

function buildSafePopupElement(item) {
  const wrapper = document.createElement("div");
  wrapper.className = "small";

  const title = document.createElement("div");
  title.className = "fw-bold mb-1";
  title.textContent = item.complaint_code + (item.is_demo ? " (DEMO)" : "");
  wrapper.appendChild(title);

  const cat = document.createElement("div");
  cat.textContent = `${item.category} • ${item.priority} Priority`;
  wrapper.appendChild(cat);

  const loc = document.createElement("div");
  loc.className = "text-muted mb-1";
  loc.textContent = `${item.city}, ${item.locality} • Status: ${item.status}`;
  wrapper.appendChild(loc);

  if (item.location_source) {
    const src = document.createElement("div");
    src.className = "text-muted mb-2";
    src.textContent = `Source: ${item.location_source}`;
    wrapper.appendChild(src);
  }

  if (item.detail_url) {
    const link = document.createElement("a");
    link.href = item.detail_url;
    link.className = "btn btn-sm btn-primary text-white py-0 px-2";
    link.textContent = "Inspect Complaint";
    wrapper.appendChild(link);
  }

  return wrapper;
}

function hasValidGeoJsonCoords(item) {
  if (!item || !item.location || !Array.isArray(item.location.coordinates)) {
    return false;
  }
  const coords = item.location.coordinates;
  if (coords.length !== 2) return false;
  const lon = Number(coords[0]);
  const lat = Number(coords[1]);
  return (
    Number.isFinite(lon) &&
    Number.isFinite(lat) &&
    lat >= -90 &&
    lat <= 90 &&
    lon >= -180 &&
    lon <= 180
  );
}

document.addEventListener("DOMContentLoaded", () => {
  const mapEl = document.getElementById("adminComplaintsMap");
  const dataEl = document.getElementById("adminMapData");
  const countEl = document.getElementById("adminMapCount");
  const alertEl = document.getElementById("adminMapAlert");

  if (!mapEl || !dataEl) return;

  const showWarning = (message, isDanger = false) => {
    if (!alertEl) return;
    alertEl.textContent = message;
    alertEl.classList.toggle("alert-danger", isDanger);
    alertEl.classList.toggle("alert-warning", !isDanger);
    alertEl.classList.remove("d-none");
  };

  const hideWarning = () => {
    if (!alertEl) return;
    alertEl.classList.add("d-none");
  };

  let complaints = [];
  try {
    complaints = JSON.parse(dataEl.textContent || "[]");
  } catch (err) {
    showWarning("Could not read complaint location data for the map.", true);
    if (countEl) countEl.textContent = "Data error";
    return;
  }

  if (typeof L === "undefined") {
    mapEl.innerHTML =
      '<div class="alert alert-danger m-3 mb-0 small" role="alert">' +
      "<strong>Map library failed to load.</strong> Check your internet connection or browser tracking settings." +
      "</div>";
    showWarning("Leaflet map library is unavailable right now.", true);
    if (countEl) countEl.textContent = "Map library unavailable";
    return;
  }

  const activeCity = mapEl.dataset.activeCity || "all";

  let map;
  try {
    const startView = ADMIN_CITY_VIEWS[activeCity] || ADMIN_CITY_VIEWS.all;
    map = L.map("adminComplaintsMap").setView([startView.lat, startView.lon], startView.zoom);
  } catch (err) {
    showWarning("Failed to initialize the interactive map.", true);
    if (countEl) countEl.textContent = "Map initialization error";
    return;
  }

  const osmLayer = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution:
      '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> contributors',
  });

  let tileErrorShown = false;
  osmLayer.on("tileerror", () => {
    if (!tileErrorShown) {
      tileErrorShown = true;
      showWarning(
        "OpenStreetMap tiles could not load right now (network or CDN issue). Complaint markers remain plotted below."
      );
    }
  });
  osmLayer.addTo(map);

  const markerLayer = L.layerGroup().addTo(map);

  const cityFilter = document.getElementById("mapCityFilter");
  const categoryFilter = document.getElementById("mapCategoryFilter");
  const priorityFilter = document.getElementById("mapPriorityFilter");
  const statusFilter = document.getElementById("mapStatusFilter");

  function renderMarkers(recenterCity = false) {
    markerLayer.clearLayers();
    if (!tileErrorShown) hideWarning();

    const city = cityFilter ? cityFilter.value : "all";
    const category = categoryFilter ? categoryFilter.value : "all";
    const priority = priorityFilter ? priorityFilter.value : "all";
    const status = statusFilter ? statusFilter.value : "all";

    const filtered = complaints.filter((item) => {
      if (!hasValidGeoJsonCoords(item)) return false;
      const matchCity = city === "all" || item.city === city;
      const matchCat = category === "all" || item.category === category;
      const matchPri = priority === "all" || item.priority === priority;
      const matchStatus = status === "all" || item.status === status;
      return matchCity && matchCat && matchPri && matchStatus;
    });

    const bounds = [];
    filtered.forEach((item) => {
      // GeoJSON order is [longitude, latitude]; Leaflet expects [latitude, longitude]
      const [lon, lat] = item.location.coordinates.map(Number);
      const color = PRIORITY_COLORS[item.priority] || "#0d9488";

      const marker = L.circleMarker([lat, lon], {
        radius: 9,
        fillColor: color,
        color: "#ffffff",
        weight: 2,
        opacity: 1,
        fillOpacity: 0.9,
      });

      marker.bindPopup(buildSafePopupElement(item));
      marker.addTo(markerLayer);
      bounds.push([lat, lon]);
    });

    if (countEl) {
      countEl.textContent = `Showing ${filtered.length} mapped problem site(s)`;
    }

    if (filtered.length === 0 && !tileErrorShown) {
      showWarning("No mapped complaint locations match the selected filters.");
    }

    map.invalidateSize();
    if (recenterCity && ADMIN_CITY_VIEWS[city]) {
      const target = ADMIN_CITY_VIEWS[city];
      map.setView([target.lat, target.lon], target.zoom);
    } else if (bounds.length > 0) {
      map.fitBounds(bounds, { padding: [35, 35], maxZoom: 13 });
    }
  }

  if (cityFilter) cityFilter.addEventListener("change", () => renderMarkers(true));
  [categoryFilter, priorityFilter, statusFilter].forEach((el) => {
    if (el) el.addEventListener("change", () => renderMarkers(false));
  });

  renderMarkers(false);
  setTimeout(() => {
    map.invalidateSize();
  }, 200);
});

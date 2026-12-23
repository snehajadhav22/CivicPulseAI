/**
 * CivicPulse - Read-Only Leaflet Map for Complaint Detail Page
 * Gracefully handles missing/invalid coordinates, missing Leaflet CDN, and tile errors.
 */

document.addEventListener("DOMContentLoaded", () => {
  const mapEl = document.getElementById("detailMap");
  const statusEl = document.getElementById("detailMapStatus");
  if (!mapEl) return;

  const showMapMessage = (message, alertClass = "alert-warning") => {
    mapEl.innerHTML =
      `<div class="alert ${alertClass} m-3 mb-0 small" role="alert">${message}</div>`;
    if (statusEl) {
      statusEl.textContent = message;
      statusEl.classList.add("text-danger");
    }
  };

  const latRaw = (mapEl.dataset.lat || "").trim();
  const lonRaw = (mapEl.dataset.lon || "").trim();
  const lat = Number(latRaw);
  const lon = Number(lonRaw);

  const validCoords =
    latRaw !== "" &&
    lonRaw !== "" &&
    Number.isFinite(lat) &&
    Number.isFinite(lon) &&
    lat >= -90 &&
    lat <= 90 &&
    lon >= -180 &&
    lon <= 180;

  if (!validCoords) {
    showMapMessage(
      "<strong>Map location unavailable:</strong> Coordinates are missing or invalid for this complaint.",
      "alert-warning"
    );
    return;
  }

  if (typeof L === "undefined") {
    showMapMessage(
      "<strong>Map library failed to load.</strong> Check your internet connection or browser tracking settings. " +
        `Coordinates: ${lat.toFixed(6)}, ${lon.toFixed(6)}.`,
      "alert-danger"
    );
    return;
  }

  const label = mapEl.dataset.label || "Complaint Location";
  const map = L.map("detailMap").setView([lat, lon], 15);

  const osmLayer = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution:
      '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> contributors',
  });

  osmLayer.on("tileerror", () => {
    if (statusEl) {
      statusEl.textContent =
        "Map tiles could not load right now, but pinned coordinates are shown below.";
      statusEl.classList.add("text-danger");
    }
  });
  osmLayer.addTo(map);

  const marker = L.marker([lat, lon]).addTo(map);
  marker.bindPopup(label).openPopup();

  setTimeout(() => map.invalidateSize(), 200);
});

/**
 * CivicPulse - BMC Officer Navigation (Google Maps Directions URL Integration)
 * Opens Google Maps Directions in a new tab using the complaint's saved coordinates
 * as destination, travelmode=driving, and the officer's current GPS as origin when available.
 * Requires no Google Maps API key.
 */

function isValidCoordPair(lat, lon) {
  return (
    Number.isFinite(lat) &&
    Number.isFinite(lon) &&
    lat >= -90 &&
    lat <= 90 &&
    lon >= -180 &&
    lon <= 180
  );
}

function buildGoogleMapsDirectionsUrl(destLat, destLon, originLat = null, originLon = null) {
  const params = new URLSearchParams({
    api: "1",
    destination: `${destLat},${destLon}`,
    travelmode: "driving",
  });
  if (originLat !== null && originLon !== null) {
    params.set("origin", `${originLat},${originLon}`);
  }
  return `https://www.google.com/maps/dir/?${params.toString()}`;
}

document.addEventListener("DOMContentLoaded", () => {
  const navBtn = document.getElementById("navigateComplaintBtn");
  const statusEl = document.getElementById("navStatusMessage");

  if (!navBtn || navBtn.tagName !== "A") {
    return;
  }

  const destLat = Number((navBtn.dataset.destLat || "").trim());
  const destLon = Number((navBtn.dataset.destLon || "").trim());

  if (
    !navBtn.dataset.destLat ||
    !navBtn.dataset.destLon ||
    !isValidCoordPair(destLat, destLon)
  ) {
    navBtn.removeAttribute("href");
    navBtn.classList.add("disabled");
    navBtn.setAttribute("aria-disabled", "true");
    if (statusEl) {
      statusEl.textContent =
        "Navigation unavailable: complaint coordinates are missing or invalid.";
      statusEl.className = "alert alert-warning py-2 px-3 small mb-0";
    }
    return;
  }

  const fallbackUrl = buildGoogleMapsDirectionsUrl(destLat, destLon);

  navBtn.addEventListener("click", (event) => {
    event.preventDefault();

    if (!navigator.geolocation) {
      window.open(fallbackUrl, "_blank", "noopener,noreferrer");
      if (statusEl) {
        statusEl.textContent =
          "Opened Google Maps Directions (browser geolocation unsupported; set starting point in Google Maps).";
      }
      return;
    }

    // Open blank tab synchronously on click so browser popup blockers do not block it
    const navTab = window.open("", "_blank");
    if (navTab) {
      navTab.opener = null;
    }

    if (statusEl) {
      statusEl.textContent = "Detecting your current location for Google Maps Directions...";
    }

    navigator.geolocation.getCurrentPosition(
      (position) => {
        const originLat = Number(position.coords.latitude.toFixed(6));
        const originLon = Number(position.coords.longitude.toFixed(6));
        const targetUrl = buildGoogleMapsDirectionsUrl(destLat, destLon, originLat, originLon);

        if (navTab && !navTab.closed) {
          navTab.location.href = targetUrl;
        } else {
          window.open(targetUrl, "_blank", "noopener,noreferrer");
        }
        if (statusEl) {
          statusEl.textContent =
            "Opened Google Maps Directions from your current location (driving mode).";
        }
      },
      () => {
        if (navTab && !navTab.closed) {
          navTab.location.href = fallbackUrl;
        } else {
          window.open(fallbackUrl, "_blank", "noopener,noreferrer");
        }
        if (statusEl) {
          statusEl.textContent =
            "Opened Google Maps Directions to the complaint site (current GPS unavailable; set origin in Google Maps).";
        }
      },
      { enableHighAccuracy: true, timeout: 4000, maximumAge: 60000 }
    );
  });
});

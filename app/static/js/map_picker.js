/**
 * CivicPulse - Interactive Leaflet Map Picker & Complaint Form UX
 * Uses OpenStreetMap tiles, city re-centering (Mumbai, Pune, Nashik),
 * explicit-click-only Geolocation, multilingual hints, and image preview checks.
 */

const CITY_CENTERS = {
  Mumbai: { lat: 19.076, lon: 72.8777, zoom: 12 },
  Pune: { lat: 18.5204, lon: 73.8567, zoom: 12 },
  Nashik: { lat: 19.9975, lon: 73.7898, zoom: 12 },
};

const LANGUAGE_PLACEHOLDERS = {
  en: "Describe the civic issue clearly (e.g., 'Broken streetlight near bus stop causing darkness for 3 days')...",
  hi: "अपनी समस्या स्पष्ट रूप से लिखें (उदा. 'मुख्य सड़क के पास तीन दिनों से कचरा जमा है और बदबू आ रही है')...",
  mr: "तुमची तक्रार स्पष्टपणे लिहा (उदा. 'मुख्य चौकाजवळ पथदिवा तीन दिवसांपासून बंद आहे')...",
};

const ALLOWED_IMAGE_EXTENSIONS = ["jpg", "jpeg", "png", "webp"];
const MAX_IMAGE_BYTES = 5 * 1024 * 1024; // 5 MB

function initDescriptionHelpers() {
  const langSelect = document.getElementById("complaintLanguage");
  const descBox = document.getElementById("complaintDescription");
  const charLabel = document.getElementById("charCountLabel");

  if (!descBox) return;

  const updatePlaceholder = () => {
    if (!langSelect) return;
    const hint = LANGUAGE_PLACEHOLDERS[langSelect.value] || LANGUAGE_PLACEHOLDERS.en;
    descBox.placeholder = hint;
  };

  const updateCharCount = () => {
    if (!charLabel) return;
    const len = descBox.value.length;
    charLabel.textContent = `${len} / 1000`;
  };

  if (langSelect) {
    langSelect.addEventListener("change", updatePlaceholder);
    updatePlaceholder();
  }
  descBox.addEventListener("input", updateCharCount);
  updateCharCount();
}

function initImageUploadPreview() {
  const fileInput = document.getElementById("complaintImage");
  const previewBox = document.getElementById("imagePreviewBox");
  const previewImg = document.getElementById("imagePreviewImg");
  const fileNameLabel = document.getElementById("imageFileName");
  const removeBtn = document.getElementById("removeImageBtn");
  const errorLabel = document.getElementById("imageErrorMsg");

  if (!fileInput || !previewBox || !previewImg) return;

  const clearImage = () => {
    fileInput.value = "";
    fileInput.setCustomValidity("");
    previewImg.src = "#";
    previewBox.classList.add("d-none");
  };

  const showError = (msg) => {
    if (errorLabel) {
      errorLabel.textContent = msg;
      errorLabel.classList.remove("d-none");
    }
  };

  const hideError = () => {
    if (errorLabel) {
      errorLabel.textContent = "";
      errorLabel.classList.add("d-none");
    }
  };

  fileInput.addEventListener("change", () => {
    hideError();
    const file = fileInput.files && fileInput.files[0];
    if (!file) {
      clearImage();
      return;
    }

    const ext = file.name.split(".").pop().toLowerCase();
    if (!ALLOWED_IMAGE_EXTENSIONS.includes(ext)) {
      clearImage();
      showError("Invalid file format. Please choose a JPG, JPEG, PNG, or WEBP image.");
      return;
    }

    if (file.size > MAX_IMAGE_BYTES) {
      clearImage();
      showError("Image exceeds the 5 MB size limit. Please choose a smaller file.");
      return;
    }

    const reader = new FileReader();
    reader.onload = (e) => {
      previewImg.src = e.target.result;
      if (fileNameLabel) {
        const sizeKb = Math.round(file.size / 1024);
        fileNameLabel.textContent = `${file.name} (${sizeKb} KB)`;
      }
      previewBox.classList.remove("d-none");
    };
    reader.readAsDataURL(file);
  });

  if (removeBtn) {
    removeBtn.addEventListener("click", () => {
      hideError();
      clearImage();
    });
  }
}

function initLeafletLocationPicker() {
  const mapContainer = document.getElementById("complaintMap");
  const citySelect = document.getElementById("complaintCity");
  const latInput = document.getElementById("latitude");
  const lonInput = document.getElementById("longitude");
  const sourceInput = document.getElementById("locationSource");
  const capturedAtInput = document.getElementById("locationCapturedAt");
  const statusMsg = document.getElementById("mapStatusMsg");
  const useLocBtn = document.getElementById("useLocationBtn");

  if (!mapContainer || !latInput || !lonInput) {
    return;
  }

  function setStatus(text, isError = false) {
    if (!statusMsg) return;
    statusMsg.textContent = text;
    statusMsg.classList.toggle("text-danger", isError);
    statusMsg.classList.toggle("text-muted", !isError);
  }

  let map = null;
  let marker = null;

  function recordLocationMetadata(source) {
    if (!source) return;
    if (sourceInput) sourceInput.value = source;
    if (capturedAtInput) {
      capturedAtInput.value = source === "manual" ? "" : new Date().toISOString();
    }
  }

  function updateCoordinates(lat, lon, panMap = false, source = null) {
    const fixedLat = Number(lat).toFixed(6);
    const fixedLon = Number(lon).toFixed(6);
    latInput.value = fixedLat;
    lonInput.value = fixedLon;
    latInput.setCustomValidity("");
    lonInput.setCustomValidity("");
    recordLocationMetadata(source);

    if (map && typeof L !== "undefined") {
      if (!marker) {
        marker = L.marker([lat, lon], { draggable: true }).addTo(map);
        marker.on("dragend", (event) => {
          const pos = event.target.getLatLng();
          updateCoordinates(pos.lat, pos.lng, false, "map_pin");
        });
      } else {
        marker.setLatLng([lat, lon]);
      }
      if (panMap) {
        map.setView([lat, lon], 15);
      }
      setStatus(`Pinned location: ${fixedLat}, ${fixedLon} (drag marker to fine-tune).`);
    } else {
      setStatus(`Location coordinates set: ${fixedLat}, ${fixedLon}.`);
    }
  }

  // Geolocation runs ONLY when the citizen explicitly clicks "Use My Current Location"
  if (useLocBtn) {
    useLocBtn.addEventListener("click", () => {
      if (!navigator.geolocation) {
        setStatus(
          "Geolocation is not supported by your browser. Please click the map or enter coordinates manually.",
          true
        );
        return;
      }

      const originalHtml = useLocBtn.innerHTML;
      useLocBtn.disabled = true;
      useLocBtn.innerHTML =
        '<span class="spinner-border spinner-border-sm me-1" role="status" aria-hidden="true"></span>Locating...';

      navigator.geolocation.getCurrentPosition(
        (position) => {
          const { latitude, longitude } = position.coords;
          updateCoordinates(latitude, longitude, true, "gps");
          useLocBtn.disabled = false;
          useLocBtn.innerHTML = originalHtml;
        },
        (error) => {
          let message =
            "Unable to detect your location. Please click on the map or enter coordinates manually.";
          if (error.code === error.PERMISSION_DENIED) {
            message =
              "Location permission was denied. Please click on the map or enter coordinates manually.";
          }
          setStatus(message, true);
          useLocBtn.disabled = false;
          useLocBtn.innerHTML = originalHtml;
        },
        { enableHighAccuracy: true, timeout: 10000 }
      );
    });
  }

  // Show a clear error box instead of a blank container if Leaflet failed to load
  if (typeof L === "undefined") {
    mapContainer.innerHTML =
      '<div class="alert alert-danger m-3 mb-0 small" role="alert">' +
      "<strong>Map library failed to load.</strong> Please check your internet connection or browser tracking/ad-blocker settings. " +
      'You can still use <strong>"Use My Current Location"</strong> or enter Latitude and Longitude manually below.' +
      "</div>";
    setStatus("Interactive map unavailable — please enter coordinates manually below.", true);
    return;
  }

  const initialCity = citySelect && CITY_CENTERS[citySelect.value] ? citySelect.value : "Pune";
  const startCenter = CITY_CENTERS[initialCity];

  map = L.map("complaintMap").setView([startCenter.lat, startCenter.lon], startCenter.zoom);

  const osmLayer = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution:
      '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> contributors',
  });

  let tileErrorNotified = false;
  osmLayer.on("tileerror", () => {
    if (!tileErrorNotified) {
      tileErrorNotified = true;
      setStatus(
        "Map tiles could not load right now. You can still click the map area, use Current Location, or enter coordinates manually.",
        true
      );
    }
  });
  osmLayer.addTo(map);

  // Ensure Leaflet computes exact container dimensions after Bootstrap grid layout
  setTimeout(() => map.invalidateSize(), 200);

  function clearCoordinates(cityName) {
    latInput.value = "";
    lonInput.value = "";
    recordLocationMetadata("manual");
    if (marker) {
      map.removeLayer(marker);
      marker = null;
    }
    setStatus(`Map centered on ${cityName}. Click anywhere on the map to pin the location.`);
  }

  // Restore marker if server re-rendered form with coordinates after a validation error
  if (latInput.value && lonInput.value) {
    const existingLat = parseFloat(latInput.value);
    const existingLon = parseFloat(lonInput.value);
    if (!Number.isNaN(existingLat) && !Number.isNaN(existingLon)) {
      updateCoordinates(existingLat, existingLon, true);
    }
  }

  map.on("click", (event) => {
    updateCoordinates(event.latlng.lat, event.latlng.lng, false, "map_pin");
  });

  // Sync manual coordinate edits back onto the map marker
  const syncManualInputs = () => {
    const lat = parseFloat(latInput.value);
    const lon = parseFloat(lonInput.value);
    if (
      !Number.isNaN(lat) &&
      !Number.isNaN(lon) &&
      lat >= -90 &&
      lat <= 90 &&
      lon >= -180 &&
      lon <= 180
    ) {
      updateCoordinates(lat, lon, true, "manual");
    } else {
      recordLocationMetadata("manual");
    }
  };
  latInput.addEventListener("change", syncManualInputs);
  lonInput.addEventListener("change", syncManualInputs);

  if (citySelect) {
    citySelect.addEventListener("change", () => {
      const city = citySelect.value;
      const center = CITY_CENTERS[city];
      if (!center) return;
      map.setView([center.lat, center.lon], center.zoom);
      clearCoordinates(city);
    });
  }
}

function initComplaintFormValidation() {
  const form = document.getElementById("complaintForm");
  if (!form) return;

  form.addEventListener("submit", (event) => {
    const latInput = document.getElementById("latitude");
    const lonInput = document.getElementById("longitude");

    [latInput, lonInput].forEach((input) => {
      if (!input) return;
      input.setCustomValidity("");
      if (!input.value.trim()) {
        input.setCustomValidity("Please pin a location or enter coordinates.");
      }
    });

    if (!form.checkValidity()) {
      event.preventDefault();
      event.stopPropagation();
    }
    form.classList.add("was-validated");
  });
}

document.addEventListener("DOMContentLoaded", () => {
  initDescriptionHelpers();
  initImageUploadPreview();
  initLeafletLocationPicker();
  initComplaintFormValidation();
});

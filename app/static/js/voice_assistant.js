/**
 * CivicPulse - Free Browser Web Speech API Voice Assistant (Module 7)
 * Supports optional voice complaint dictation, voice status lookup/read-aloud,
 * and multilingual voice help (English, Hindi, Marathi) with full text fallback.
 *
 * Safeguards:
 * - Requests microphone permission ONLY when the user clicks Start or Retry.
 * - Prevents duplicate initialization and multiple simultaneous recognition sessions.
 * - Never auto-submits forms or inserts unsafe HTML.
 * - Status lookup matches ONLY records provided in #citizenVoiceStatusData.
 */

const VOICE_LOCALES = {
  en: "en-IN",
  hi: "hi-IN",
  mr: "mr-IN",
};

let activeRecognition = null;

function getSpeechRecognitionCtor() {
  return window.SpeechRecognition || window.webkitSpeechRecognition || null;
}

function stopActiveRecognition() {
  if (activeRecognition) {
    try {
      activeRecognition.abort();
    } catch (err) {
      // Ignore abort errors on already-ended sessions
    }
    activeRecognition = null;
  }
}

function getFriendlySpeechError(errorCode) {
  switch (errorCode) {
    case "not-allowed":
    case "service-not-allowed":
      return "Microphone permission was denied or speech service is unavailable. Allow mic access or use text input instead.";
    case "audio-capture":
      return "No microphone was detected on this device. Please type your input instead.";
    case "no-speech":
      return "No speech was heard. Click Retry or Start to try again, or type directly.";
    case "network":
      return "Speech recognition needs an internet connection in this browser. You can type your text below.";
    case "aborted":
      return "Listening stopped.";
    default:
      return "Voice recognition could not complete. Please type your text below.";
  }
}

function speakText(text, langKey, statusEl, onEnd) {
  if (!("speechSynthesis" in window) || typeof SpeechSynthesisUtterance === "undefined") {
    if (statusEl) {
      statusEl.textContent = "Text-to-speech is not supported in this browser. Read the message on screen.";
    }
    return false;
  }

  window.speechSynthesis.cancel();
  const utterance = new SpeechSynthesisUtterance(text);
  const locale = VOICE_LOCALES[langKey] || "en-IN";
  utterance.lang = locale;

  const voices = window.speechSynthesis.getVoices ? window.speechSynthesis.getVoices() : [];
  const shortLang = locale.split("-")[0].toLowerCase();
  const matchedVoice =
    voices.find((v) => (v.lang || "").toLowerCase() === locale.toLowerCase()) ||
    voices.find((v) => (v.lang || "").toLowerCase().startsWith(shortLang));

  if (matchedVoice) {
    utterance.voice = matchedVoice;
  } else if (statusEl && voices.length > 0 && langKey !== "en") {
    statusEl.textContent = `No dedicated ${locale} voice is installed on this system; attempting default speech output.`;
  }

  utterance.onend = () => {
    if (typeof onEnd === "function") onEnd();
  };
  utterance.onerror = () => {
    if (statusEl) {
      statusEl.textContent = "Speech playback failed on this browser; please read the displayed text.";
    }
    if (typeof onEnd === "function") onEnd();
  };

  window.speechSynthesis.speak(utterance);
  return true;
}

function stopSpeaking() {
  if ("speechSynthesis" in window) {
    window.speechSynthesis.cancel();
  }
}

/* 1. Voice Complaint Dictation (Submit Complaint Page) */
function initVoiceDictation() {
  const panel = document.getElementById("voiceDictationPanel");
  const descBox = document.getElementById("complaintDescription");
  if (!panel || !descBox) return;

  const langSelect = document.getElementById("complaintLanguage");
  const voiceLangBadge = document.getElementById("voiceLocaleBadge");
  const listeningBadge = document.getElementById("voiceListeningBadge");
  const startBtn = document.getElementById("voiceStartBtn");
  const stopBtn = document.getElementById("voiceStopBtn");
  const retryBtn = document.getElementById("voiceRetryBtn");
  const clearBtn = document.getElementById("voiceClearBtn");
  const applyBtn = document.getElementById("voiceApplyBtn");
  const appendBtn = document.getElementById("voiceAppendBtn");
  const transcriptBox = document.getElementById("voiceTranscriptInput");
  const statusEl = document.getElementById("voiceDictationStatus");

  const SpeechCtor = getSpeechRecognitionCtor();
  let recognition = null;
  let isListening = false;
  let finalTranscript = "";

  const getLangKey = () => (langSelect && VOICE_LOCALES[langSelect.value] ? langSelect.value : "en");

  const syncLocaleBadge = () => {
    const key = getLangKey();
    if (voiceLangBadge) {
      voiceLangBadge.textContent = `Voice Locale: ${VOICE_LOCALES[key]}`;
    }
  };
  if (langSelect) {
    langSelect.addEventListener("change", syncLocaleBadge);
  }
  syncLocaleBadge();

  const setListeningUi = (active, message, isError = false) => {
    isListening = active;
    if (startBtn) {
      startBtn.disabled = active || !SpeechCtor;
      startBtn.classList.toggle("cp-mic-listening", active);
    }
    if (stopBtn) stopBtn.disabled = !active;
    if (retryBtn) retryBtn.disabled = !SpeechCtor;
    if (listeningBadge) {
      listeningBadge.textContent = active ? "Listening..." : "Idle";
      listeningBadge.classList.toggle("text-bg-danger", active);
      listeningBadge.classList.toggle("text-bg-secondary", !active);
    }
    if (statusEl && message) {
      statusEl.textContent = message;
      statusEl.classList.toggle("text-danger", isError);
      statusEl.classList.toggle("text-muted", !isError);
    }
  };

  if (!SpeechCtor) {
    setListeningUi(
      false,
      "Speech-to-text is not supported in this browser (try Chrome or Edge on localhost/HTTPS). Please type your complaint below.",
      true
    );
  }

  const beginDictation = (clearFirst = false) => {
    if (!SpeechCtor || isListening) return;
    stopActiveRecognition();

    if (clearFirst && transcriptBox) {
      transcriptBox.value = "";
    }

    recognition = new SpeechCtor();
    activeRecognition = recognition;
    recognition.lang = VOICE_LOCALES[getLangKey()];
    recognition.interimResults = true;
    recognition.continuous = false;

    finalTranscript = transcriptBox ? transcriptBox.value.trim() : "";

    recognition.onstart = () => {
      setListeningUi(true, `Listening (${recognition.lang})... Speak clearly, then review and edit text below.`);
    };

    recognition.onresult = (event) => {
      let interim = "";
      for (let i = event.resultIndex; i < event.results.length; i += 1) {
        const piece = event.results[i][0].transcript;
        if (event.results[i].isFinal) {
          finalTranscript = finalTranscript ? `${finalTranscript} ${piece.trim()}` : piece.trim();
        } else {
          interim += piece;
        }
      }
      if (transcriptBox) {
        transcriptBox.value = [finalTranscript, interim.trim()].filter(Boolean).join(" ");
      }
    };

    recognition.onerror = (event) => {
      if (activeRecognition === recognition) activeRecognition = null;
      setListeningUi(false, getFriendlySpeechError(event.error), true);
    };

    recognition.onend = () => {
      if (activeRecognition === recognition) activeRecognition = null;
      if (isListening) {
        setListeningUi(
          false,
          "Recording finished. Review or edit the transcript below, then click Apply to Description."
        );
      }
    };

    try {
      // Microphone permission is requested ONLY upon this explicit button click
      recognition.start();
    } catch (err) {
      activeRecognition = null;
      setListeningUi(false, "Could not start microphone. Please try again or type manually.", true);
    }
  };

  if (startBtn && SpeechCtor) {
    startBtn.addEventListener("click", () => beginDictation(false));
  }

  if (stopBtn) {
    stopBtn.addEventListener("click", () => {
      if (recognition && isListening) {
        recognition.stop();
      }
      setListeningUi(false, "Stopped listening. Edit your transcript below before applying.");
    });
  }

  if (retryBtn) {
    retryBtn.addEventListener("click", () => {
      stopActiveRecognition();
      isListening = false;
      finalTranscript = "";
      if (!SpeechCtor) {
        setListeningUi(false, "Speech-to-text is unavailable in this browser. Type your complaint below.", true);
        return;
      }
      beginDictation(true);
    });
  }

  if (clearBtn) {
    clearBtn.addEventListener("click", () => {
      stopActiveRecognition();
      finalTranscript = "";
      if (transcriptBox) transcriptBox.value = "";
      setListeningUi(false, "Cleared transcript. Click Start to speak again or type manually.");
    });
  }

  const pushToDescription = (appendMode) => {
    if (!transcriptBox) return;
    const reviewedText = transcriptBox.value.trim();
    if (!reviewedText) {
      setListeningUi(false, "Transcript box is empty. Speak or type text first.", true);
      return;
    }
    if (appendMode && descBox.value.trim()) {
      descBox.value = `${descBox.value.trim()} ${reviewedText}`;
    } else {
      descBox.value = reviewedText;
    }
    const inputModeField = document.getElementById("inputMode");
    if (inputModeField) {
      inputModeField.value = "voice";
    }
    // Trigger input event so character counter in map_picker.js updates immediately
    descBox.dispatchEvent(new Event("input", { bubbles: true }));
    descBox.focus();
    setListeningUi(
      false,
      "Applied to Complaint Description. Please review all fields and click Submit Complaint manually when ready."
    );
  };

  if (applyBtn) applyBtn.addEventListener("click", () => pushToDescription(false));
  if (appendBtn) appendBtn.addEventListener("click", () => pushToDescription(true));

  descBox.addEventListener("input", () => {
    const inputModeField = document.getElementById("inputMode");
    if (inputModeField && descBox.value.trim() === "") {
      inputModeField.value = "text";
    }
  });
}

/* 2. Voice Complaint Status Lookup (Citizen Dashboard) */
function buildLocalizedClientStatusAnnouncement(match, langKey) {
  const demoTag = match.is_demo ? " (DEMO record)" : "";
  if (langKey === "hi") {
    return `शिकायत ${match.complaint_code} (${match.category}, ${match.locality}, ${match.city}) की वर्तमान स्थिति ${match.status} है और प्राथमिकता ${match.priority} है।`;
  }
  if (langKey === "mr") {
    return `तक्रार ${match.complaint_code} (${match.category}, ${match.locality}, ${match.city}) ची सद्यस्थिती ${match.status} आहे आणि प्राधान्य ${match.priority} आहे.`;
  }
  return `Complaint ${match.complaint_code}${demoTag} for ${match.category} in ${match.locality}, ${match.city} is currently ${match.status}, with ${match.priority} priority.`;
}

function initVoiceStatusCheck() {
  const panel = document.getElementById("voiceStatusPanel");
  const dataEl = document.getElementById("citizenVoiceStatusData");
  if (!panel || !dataEl) return;

  const statusApiUrl = (panel.dataset.statusApiUrl || "").trim();
  let complaints = [];
  try {
    complaints = JSON.parse(dataEl.textContent || "[]");
  } catch (err) {
    complaints = [];
  }

  const langSelect = document.getElementById("voiceStatusLang");
  const queryInput = document.getElementById("voiceStatusQueryInput");
  const startBtn = document.getElementById("voiceStatusStartBtn");
  const stopBtn = document.getElementById("voiceStatusStopBtn");
  const retryBtn = document.getElementById("voiceStatusRetryBtn");
  const clearBtn = document.getElementById("voiceStatusClearBtn");
  const checkBtn = document.getElementById("voiceStatusCheckBtn");
  const statusMsg = document.getElementById("voiceStatusMessage");
  const resultBox = document.getElementById("voiceStatusResult");
  const resultText = document.getElementById("voiceStatusResultText");
  const resultMeta = document.getElementById("voiceStatusResultMeta");
  const resultLink = document.getElementById("voiceStatusDetailLink");
  const readBtn = document.getElementById("voiceStatusReadBtn");
  const stopSpeakBtn = document.getElementById("voiceStatusStopSpeakBtn");

  const SpeechCtor = getSpeechRecognitionCtor();
  let recognition = null;
  let isListening = false;
  let lastAnnouncement = "";

  if (!SpeechCtor) {
    if (startBtn) startBtn.disabled = true;
    if (retryBtn) retryBtn.disabled = true;
    if (statusMsg) {
      statusMsg.textContent =
        "Voice recognition unavailable in this browser. Type a Complaint ID below.";
    }
  }

  const normalizeToken = (val) => (val || "").toLowerCase().replace(/[^a-z0-9]/g, "");

  const clearStatusResult = (msgText, isError = false) => {
    lastAnnouncement = "";
    if (resultBox) resultBox.classList.add("d-none");
    if (statusMsg) {
      statusMsg.textContent = msgText;
      statusMsg.classList.toggle("text-danger", isError);
      statusMsg.classList.toggle("text-muted", !isError);
    }
  };

  const renderMatchedStatus = (match, announcement, messageText) => {
    lastAnnouncement = announcement;
    if (resultText) resultText.textContent = lastAnnouncement;
    if (resultMeta) {
      resultMeta.textContent = `Submitted: ${match.submitted_date} • Status: ${match.status}`;
    }
    if (resultLink && match.detail_url) {
      resultLink.href = match.detail_url;
      resultLink.classList.remove("d-none");
    }
    if (resultBox) resultBox.classList.remove("d-none");
    if (statusMsg) {
      statusMsg.textContent = messageText;
      statusMsg.classList.remove("text-danger");
      statusMsg.classList.add("text-muted");
    }
  };

  async function lookupComplaintStatus(rawQuery) {
    const cleaned = (rawQuery || "").trim();
    const langKey = langSelect && VOICE_LOCALES[langSelect.value] ? langSelect.value : "en";
    if (!cleaned) {
      clearStatusResult("Please speak or type a Complaint ID to check its status.", false);
      return;
    }

    // Live Phase 3 backend mode: never fall back to cached DOM JSON if API fails
    if (statusApiUrl) {
      if (statusMsg) {
        statusMsg.textContent = "Checking live complaint status...";
        statusMsg.classList.remove("text-danger");
        statusMsg.classList.add("text-muted");
      }
      try {
        const queryUrl = `${statusApiUrl}?q=${encodeURIComponent(cleaned)}&lang=${encodeURIComponent(langKey)}`;
        const response = await fetch(queryUrl, {
          credentials: "same-origin",
          headers: { Accept: "application/json" },
        });
        const contentType = response.headers.get("content-type") || "";
        if (response.redirected || !contentType.includes("application/json")) {
          clearStatusResult(
            "Unable to verify live complaint status right now (session may have expired). Please refresh and try again.",
            true
          );
          return;
        }
        const payload = await response.json();
        if (!response.ok) {
          clearStatusResult(
            payload.error || "Could not look up live complaint status. Please try again.",
            true
          );
          return;
        }
        if (!payload.found || !payload.complaint) {
          const emptyMsg =
            payload.total_owned === 0
              ? "You currently have no complaints to look up."
              : `No complaint matching "${cleaned}" was found in your accessible records.`;
          clearStatusResult(emptyMsg, false);
          return;
        }
        renderMatchedStatus(
          payload.complaint,
          payload.speech_text || buildLocalizedClientStatusAnnouncement(payload.complaint, langKey),
          "Live status verified from your records."
        );
      } catch (err) {
        clearStatusResult(
          "Unable to reach the server to check live complaint status. Please try again later.",
          true
        );
      }
      return;
    }

    // Phase 2 preview mode fallback (when no live backend endpoint is configured)
    if (complaints.length === 0) {
      clearStatusResult("You currently have no complaints to look up.", false);
      return;
    }

    const normQuery = normalizeToken(cleaned);
    const match = complaints.find((item) => {
      const codeNorm = normalizeToken(item.complaint_code);
      const idNorm = normalizeToken(item.id);
      return (
        normQuery === codeNorm ||
        normQuery === idNorm ||
        codeNorm.includes(normQuery) ||
        normQuery.includes(codeNorm) ||
        (idNorm && normQuery.includes(idNorm))
      );
    });

    if (!match) {
      clearStatusResult(
        `No complaint matching "${cleaned}" was found in your accessible records.`,
        false
      );
      return;
    }

    const announcement = buildLocalizedClientStatusAnnouncement(match, langKey);
    renderMatchedStatus(match, announcement, "Status found from your records.");
  }

  if (checkBtn && queryInput) {
    checkBtn.addEventListener("click", () => lookupComplaintStatus(queryInput.value));
  }

  if (queryInput) {
    queryInput.addEventListener("keydown", (event) => {
      if (event.key === "Enter") {
        event.preventDefault();
        lookupComplaintStatus(queryInput.value);
      }
    });
  }

  const beginStatusListening = () => {
    if (!SpeechCtor || isListening) return;
    stopActiveRecognition();

    const langKey = langSelect && VOICE_LOCALES[langSelect.value] ? langSelect.value : "en";
    recognition = new SpeechCtor();
    activeRecognition = recognition;
    recognition.lang = VOICE_LOCALES[langKey];
    recognition.interimResults = false;
    recognition.continuous = false;

    recognition.onstart = () => {
      isListening = true;
      if (startBtn) {
        startBtn.disabled = true;
        startBtn.classList.add("cp-mic-listening");
      }
      if (stopBtn) stopBtn.disabled = false;
      if (statusMsg) statusMsg.textContent = `Listening (${recognition.lang})... Say your Complaint ID (e.g., demo 01).`;
    };

    recognition.onresult = (event) => {
      const spoken = event.results[0][0].transcript;
      if (queryInput) queryInput.value = spoken;
      lookupComplaintStatus(spoken);
    };

    recognition.onerror = (event) => {
      if (activeRecognition === recognition) activeRecognition = null;
      if (statusMsg) statusMsg.textContent = getFriendlySpeechError(event.error);
    };

    recognition.onend = () => {
      if (activeRecognition === recognition) activeRecognition = null;
      isListening = false;
      if (startBtn) {
        startBtn.disabled = false;
        startBtn.classList.remove("cp-mic-listening");
      }
      if (stopBtn) stopBtn.disabled = true;
    };

    try {
      recognition.start();
    } catch (err) {
      activeRecognition = null;
      if (statusMsg) statusMsg.textContent = "Could not start microphone. Please type the Complaint ID.";
    }
  };

  if (startBtn && SpeechCtor) {
    startBtn.addEventListener("click", beginStatusListening);
  }

  if (stopBtn) {
    stopBtn.addEventListener("click", () => {
      if (recognition && isListening) recognition.stop();
    });
  }

  if (retryBtn) {
    retryBtn.addEventListener("click", () => {
      stopActiveRecognition();
      isListening = false;
      if (queryInput) queryInput.value = "";
      if (resultBox) resultBox.classList.add("d-none");
      beginStatusListening();
    });
  }

  if (clearBtn) {
    clearBtn.addEventListener("click", () => {
      stopActiveRecognition();
      stopSpeaking();
      if (queryInput) queryInput.value = "";
      if (resultBox) resultBox.classList.add("d-none");
      if (statusMsg) statusMsg.textContent = "Cleared. Click Start Mic or type a Complaint ID.";
    });
  }

  if (readBtn) {
    readBtn.addEventListener("click", () => {
      if (!lastAnnouncement) return;
      const langKey = langSelect ? langSelect.value : "en";
      speakText(lastAnnouncement, langKey, statusMsg);
    });
  }

  if (stopSpeakBtn) {
    stopSpeakBtn.addEventListener("click", () => stopSpeaking());
  }
}

/* 3. Read Status Aloud (Citizen Complaint Detail Page) */
function initDetailReadAloud() {
  const readBtn = document.getElementById("detailReadAloudBtn");
  const stopBtn = document.getElementById("detailStopSpeakBtn");
  const statusEl = document.getElementById("detailSpeechStatus");
  if (!readBtn) return;

  readBtn.addEventListener("click", () => {
    const summary = readBtn.dataset.ttsSummary || "";
    const langKey = readBtn.dataset.ttsLang || "en";
    if (!summary) return;
    if (statusEl) statusEl.textContent = "Reading status aloud...";
    speakText(summary, langKey, statusEl, () => {
      if (statusEl) statusEl.textContent = "Finished reading.";
    });
  });

  if (stopBtn) {
    stopBtn.addEventListener("click", () => {
      stopSpeaking();
      if (statusEl) statusEl.textContent = "Speech stopped.";
    });
  }
}

/* 4. Multilingual Voice Help Modal (Global in base.html) */
function initVoiceHelpModal() {
  const modalEl = document.getElementById("voiceHelpModal");
  if (!modalEl) return;

  const langSelect = document.getElementById("voiceHelpLang");
  const readBtn = document.getElementById("voiceHelpReadBtn");
  const stopBtn = document.getElementById("voiceHelpStopBtn");
  const statusEl = document.getElementById("voiceHelpStatus");
  const guides = Array.from(modalEl.querySelectorAll("[data-voice-guide]"));

  const showSelectedGuide = () => {
    const selected = langSelect ? langSelect.value : "en";
    guides.forEach((el) => {
      el.classList.toggle("d-none", el.dataset.voiceGuide !== selected);
    });
  };

  if (langSelect) {
    langSelect.addEventListener("change", () => {
      stopSpeaking();
      showSelectedGuide();
    });
  }
  showSelectedGuide();

  if (readBtn) {
    readBtn.addEventListener("click", () => {
      const selected = langSelect ? langSelect.value : "en";
      const activeGuide = guides.find((el) => el.dataset.voiceGuide === selected);
      if (!activeGuide) return;
      const text = activeGuide.innerText.replace(/\s+/g, " ").trim();
      if (statusEl) statusEl.textContent = "Reading help guide aloud...";
      speakText(text, selected, statusEl, () => {
        if (statusEl) statusEl.textContent = "";
      });
    });
  }

  if (stopBtn) {
    stopBtn.addEventListener("click", () => {
      stopSpeaking();
      if (statusEl) statusEl.textContent = "Stopped.";
    });
  }

  modalEl.addEventListener("hidden.bs.modal", () => {
    stopSpeaking();
  });
}

document.addEventListener("DOMContentLoaded", () => {
  if (window.__civicPulseVoiceInitialized) {
    return;
  }
  window.__civicPulseVoiceInitialized = true;

  initVoiceDictation();
  initVoiceStatusCheck();
  initDetailReadAloud();
  initVoiceHelpModal();
});

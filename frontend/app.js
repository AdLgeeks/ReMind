/* ==========================================================================
   Second Brain in AR — Phase 5 Mobile Camera UI Client Logic
   Communication: Calls FastAPI backend API at current origin or http://localhost:8080
   ========================================================================== */

const API_BASE = window.location.origin.startsWith('http')
  ? window.location.origin
  : 'http://localhost:8080';

// State Variables
let mainStream = null;
let enrollStream = null;
let recognitionInterval = null;
let autoRecognitionEnabled = false;
let currentFacingMode = 'environment';
let currentEnrollPersonId = null;
let currentEnrollSampleCount = 0;
let currentHudPersonId = null;
let currentHudPersonName = null;
let isRecognizing = false;
let activeTab = 'recognize';
let convoFilterPolicy = '';
let convoFilterPersonId = '';
let cachedPeople = [];

// Audio Recording State (Phase 6)
let currentRecordPersonId = null;
let currentRecordPersonName = null;
let currentConversationsPersonId = null;
let currentConversationsPersonName = null;
let mediaRecorder = null;
let audioStream = null;
let audioChunks = [];
let pendingAudioBlob = null;
let pendingAudioFilename = 'recording.webm';
let pendingAudioDuration = null;
let pendingAudioPreviewUrl = null;
let recordingTimerInterval = null;
let recordingStartMs = 0;

// DOM Elements
const webcam = document.getElementById('webcam');
const enrollWebcam = document.getElementById('enrollWebcam');
const hudViewfinder = document.getElementById('hudViewfinder');
const hudCard = document.getElementById('hudCard');
const hudPersonName = document.getElementById('hudPersonName');
const hudConfidence = document.getElementById('hudConfidence');
const hudRelationship = document.getElementById('hudRelationship');
const hudWhereMet = document.getElementById('hudWhereMet');
const hudLastSeen = document.getElementById('hudLastSeen');

const recognitionStatusPill = document.getElementById('recognitionStatusPill');
const recognitionStatusText = document.getElementById('recognitionStatusText');
const cameraPermissionOverlay = document.getElementById('cameraPermissionOverlay');
const cameraDiagMessage = document.getElementById('cameraDiagMessage');

const btnToggleCamera = document.getElementById('btnToggleCamera');
const btnToggleCameraLabel = document.getElementById('btnToggleCameraLabel');
const btnSwitchCamera = document.getElementById('btnSwitchCamera');
const btnToggleRecognition = document.getElementById('btnToggleRecognition');
const btnToggleRecognitionLabel = document.getElementById('btnToggleRecognitionLabel');
const btnScanOnce = document.getElementById('btnScanOnce');
const btnRefreshPeople = document.getElementById('btnRefreshPeople');

const viewfinderSection = document.getElementById('viewfinderSection');
const conversationsSection = document.getElementById('conversationsSection');
const directorySection = document.getElementById('directorySection');
const peopleList = document.getElementById('peopleList');
const allConversationsList = document.getElementById('allConversationsList');
const policyFilterChips = document.getElementById('policyFilterChips');
const filterPersonSelect = document.getElementById('filterPersonSelect');
const btnRefreshConversations = document.getElementById('btnRefreshConversations');
const btnNewRecording = document.getElementById('btnNewRecording');
const btnDirectoryRegister = document.getElementById('btnDirectoryRegister');

const tabRecognize = document.getElementById('tabRecognize');
const tabConversations = document.getElementById('tabConversations');
const tabDirectory = document.getElementById('tabDirectory');

const registerModal = document.getElementById('registerModal');
const enrollFaceModal = document.getElementById('enrollFaceModal');
const recordAudioModal = document.getElementById('recordAudioModal');
const conversationsModal = document.getElementById('conversationsModal');
const registerForm = document.getElementById('registerForm');
const toastContainer = document.getElementById('toastContainer');

const btnHudRecord = document.getElementById('btnHudRecord');
const btnHudConversations = document.getElementById('btnHudConversations');
const recordTitle = document.getElementById('recordTitle');
const recordPersonGroup = document.getElementById('recordPersonGroup');
const inputRecordPerson = document.getElementById('inputRecordPerson');
const recordingIndicator = document.getElementById('recordingIndicator');
const recordingStateText = document.getElementById('recordingStateText');
const recordingTimer = document.getElementById('recordingTimer');
const inputConvoLocation = document.getElementById('inputConvoLocation');
const inputRetentionPolicy = document.getElementById('inputRetentionPolicy');
const inputWhisperLanguage = document.getElementById('inputWhisperLanguage');
const chkAutoTranscribe = document.getElementById('chkAutoTranscribe');
const chkDeleteAudioAfter = document.getElementById('chkDeleteAudioAfter');
const rowDeleteAudioAfter = document.getElementById('rowDeleteAudioAfter');
const audioPreviewBox = document.getElementById('audioPreviewBox');
const audioPreviewPlayer = document.getElementById('audioPreviewPlayer');
const audioDiagMessage = document.getElementById('audioDiagMessage');
const btnStartRecording = document.getElementById('btnStartRecording');
const btnStopRecording = document.getElementById('btnStopRecording');
const btnUploadAudioFile = document.getElementById('btnUploadAudioFile');
const fileAudioInput = document.getElementById('fileAudioInput');
const btnDiscardAudio = document.getElementById('btnDiscardAudio');
const btnSaveAudio = document.getElementById('btnSaveAudio');
const conversationsTitle = document.getElementById('conversationsTitle');
const conversationsList = document.getElementById('conversationsList');

// Helpers
function escapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function showToast(message, type = 'info') {
  const toast = document.createElement('div');
  toast.className = 'toast';
  if (type === 'error') toast.style.borderColor = 'var(--danger)';
  if (type === 'success') toast.style.borderColor = 'var(--success)';
  toast.textContent = message;
  toastContainer.appendChild(toast);
  setTimeout(() => {
    toast.remove();
  }, 3500);
}

function setStatus(text, stateClass = '') {
  if (!recognitionStatusPill || !recognitionStatusText) return;
  recognitionStatusPill.className = stateClass ? `status-pill ${stateClass}` : 'status-pill';
  recognitionStatusText.textContent = text;
}

function hideHudCard() {
  currentHudPersonId = null;
  currentHudPersonName = null;
  hudCard.classList.add('hidden');
}

function showMatchedPerson(data) {
  currentHudPersonId = data.person.person_id;
  currentHudPersonName = data.person.name;
  hudPersonName.textContent = data.person.name;
  hudConfidence.textContent = `${Math.round(data.similarity * 100)}% match`;
  hudRelationship.textContent = data.person.relationship_label || 'Acquaintance';
  hudWhereMet.textContent = data.person.where_met ? `Met: ${data.person.where_met}` : '';
  hudLastSeen.textContent = data.person.last_seen
    ? new Date(data.person.last_seen).toLocaleTimeString()
    : 'Just now';
  hudCard.classList.remove('hidden');
}

function syncCameraControls() {
  const cameraActive = Boolean(mainStream);
  btnToggleCameraLabel.textContent = cameraActive ? 'Stop Camera' : 'Start Camera';
  btnSwitchCamera.disabled = !cameraActive;
  btnToggleRecognition.disabled = !cameraActive;
  btnScanOnce.disabled = !cameraActive;

  btnToggleRecognitionLabel.textContent = autoRecognitionEnabled ? 'Pause Recognition' : 'Start Recognition';
  if (hudViewfinder) {
    hudViewfinder.classList.toggle('scanning-active', cameraActive && autoRecognitionEnabled);
  }

  if (!cameraActive) {
    setStatus('Camera Off', '');
  } else if (autoRecognitionEnabled) {
    setStatus('Auto-Scanning', 'active');
  } else {
    setStatus('Camera Ready (Paused)', 'ready');
  }
}

// Camera Stream Management
function stopStream(stream, videoElement) {
  if (stream) {
    stream.getTracks().forEach(track => track.stop());
  }
  if (videoElement) {
    videoElement.srcObject = null;
  }
}

function stopMainCamera() {
  stopRecognitionLoop();
  stopStream(mainStream, webcam);
  mainStream = null;
  hideHudCard();
  if (cameraPermissionOverlay) {
    cameraPermissionOverlay.classList.remove('hidden');
  }
  syncCameraControls();
}

function stopEnrollCamera() {
  stopStream(enrollStream, enrollWebcam);
  enrollStream = null;
}

async function requestCameraStream(facingMode) {
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    const unsupportedErr = new Error('Camera API not available in this browser or context (use http://localhost or https).');
    unsupportedErr.name = 'NotSupportedError';
    throw unsupportedErr;
  }

  try {
    return await navigator.mediaDevices.getUserMedia({
      video: { facingMode: { ideal: facingMode }, width: { ideal: 640 }, height: { ideal: 480 } },
      audio: false
    });
  } catch (e1) {
    if (e1.name === 'NotAllowedError' || e1.name === 'PermissionDeniedError') {
      throw e1;
    }
    return await navigator.mediaDevices.getUserMedia({
      video: true,
      audio: false
    });
  }
}

function showCameraError(err) {
  if (!cameraPermissionOverlay || !cameraDiagMessage) return;
  cameraPermissionOverlay.classList.remove('hidden');
  let helpText = `<strong>Error (${escapeHtml(err.name || 'Camera Error')}):</strong> ${escapeHtml(err.message || 'Unable to access camera.')}`;
  if (err.name === 'NotAllowedError' || err.name === 'PermissionDeniedError') {
    helpText += `<br><br><strong>Fix:</strong> Click the lock/camera icon next to <code>${escapeHtml(API_BASE)}</code> in your browser address bar, set Camera to <strong>Allow</strong>, and try again.`;
  } else if (err.name === 'NotFoundError' || err.name === 'DevicesNotFoundError') {
    helpText += `<br><br><strong>Fix:</strong> No webcam hardware detected. Use <strong>Upload Frame</strong> to test photo files.`;
  } else if (err.name === 'NotReadableError' || err.name === 'TrackStartError') {
    helpText += `<br><br><strong>Fix:</strong> Another app is using your webcam. Close it and retry.`;
  }
  cameraDiagMessage.innerHTML = helpText;
  cameraDiagMessage.style.display = 'block';
}

async function startMainCamera({ enableAutoRecognition = false } = {}) {
  stopMainCamera();
  if (cameraDiagMessage) cameraDiagMessage.style.display = 'none';

  try {
    const stream = await requestCameraStream(currentFacingMode);
    mainStream = stream;
    webcam.srcObject = stream;
    if (cameraPermissionOverlay) {
      cameraPermissionOverlay.classList.add('hidden');
    }
    if (enableAutoRecognition) {
      startRecognitionLoop();
    } else {
      syncCameraControls();
    }
    return true;
  } catch (err) {
    console.error('Camera access error:', err.name, err.message, err);
    showCameraError(err);
    setStatus('Camera Blocked', 'error');
    showToast(`Camera error (${err.name || 'Blocked'}): Use "Upload Frame" for photo testing`, 'error');
    return false;
  }
}

async function startEnrollCamera() {
  stopEnrollCamera();
  try {
    const stream = await requestCameraStream(currentFacingMode);
    enrollStream = stream;
    enrollWebcam.srcObject = stream;
    return true;
  } catch (err) {
    console.error('Enroll camera error:', err.name, err.message, err);
    showToast(`Camera error (${err.name || 'Blocked'}): Use "Upload Photo" to enroll`, 'error');
    return false;
  }
}

// Convert video frame to JPEG blob
function captureVideoFrameBlob(videoEl) {
  if (!videoEl || !videoEl.srcObject || videoEl.readyState < 2 || videoEl.videoWidth === 0) {
    return Promise.resolve(null);
  }
  return new Promise((resolve) => {
    const canvas = document.createElement('canvas');
    canvas.width = videoEl.videoWidth;
    canvas.height = videoEl.videoHeight;
    const ctx = canvas.getContext('2d');
    ctx.drawImage(videoEl, 0, 0, canvas.width, canvas.height);
    canvas.toBlob((blob) => {
      resolve(blob);
    }, 'image/jpeg', 0.85);
  });
}

// Recognition Call (used by both auto-loop and manual "Scan Now")
async function performRecognitionFrame({ notifyOnResult = false } = {}) {
  if (isRecognizing || !mainStream || enrollFaceModal.classList.contains('active')) return;
  isRecognizing = true;

  try {
    const blob = await captureVideoFrameBlob(webcam);
    if (!blob) {
      if (notifyOnResult) showToast('Camera frame not ready yet. Try again.', 'info');
      return;
    }

    setStatus('Scanning...', 'active');
    const formData = new FormData();
    formData.append('file', blob, 'frame.jpg');

    const res = await fetch(`${API_BASE}/recognize`, {
      method: 'POST',
      body: formData
    });

    if (res.ok) {
      const data = await res.json();
      if (data.matched && data.person) {
        showMatchedPerson(data);
        setStatus(`Matched: ${data.person.name}`, 'matched');
        if (notifyOnResult) showToast(`Recognized ${data.person.name}!`, 'success');
      } else {
        hideHudCard();
        setStatus(autoRecognitionEnabled ? 'Unknown — Scanning' : 'Unknown Person', autoRecognitionEnabled ? 'active' : 'ready');
        if (notifyOnResult) showToast('Unknown Person — No consented match', 'info');
      }
    } else {
      const errData = await res.json().catch(() => ({}));
      hideHudCard();
      if (res.status === 503) {
        setStatus('Model Unavailable', 'error');
        if (autoRecognitionEnabled) stopRecognitionLoop();
        showToast(errData.detail || 'Face model unavailable (503)', 'error');
      } else {
        setStatus(autoRecognitionEnabled ? 'No Single Face' : 'Camera Ready', autoRecognitionEnabled ? 'active' : 'ready');
        if (notifyOnResult) showToast(errData.detail || 'Recognition failed', 'error');
      }
    }
  } catch (err) {
    console.warn('Recognition frame error:', err);
    setStatus('Server Unreachable', 'error');
    if (notifyOnResult) showToast('Error reaching recognition server', 'error');
  } finally {
    isRecognizing = false;
  }
}

function startRecognitionLoop() {
  if (!mainStream) {
    showToast('Start the camera first to enable recognition.', 'info');
    return;
  }
  autoRecognitionEnabled = true;
  if (recognitionInterval) clearInterval(recognitionInterval);
  recognitionInterval = setInterval(() => performRecognitionFrame(), 2000);
  syncCameraControls();
  performRecognitionFrame();
}

function stopRecognitionLoop() {
  autoRecognitionEnabled = false;
  if (recognitionInterval) {
    clearInterval(recognitionInterval);
    recognitionInterval = null;
  }
  syncCameraControls();
}

// Navigation Tabs
function switchTab(tab) {
  activeTab = tab;
  tabRecognize.classList.toggle('active', tab === 'recognize');
  tabConversations.classList.toggle('active', tab === 'conversations');
  tabDirectory.classList.toggle('active', tab === 'directory');

  viewfinderSection.style.display = tab === 'recognize' ? 'block' : 'none';
  conversationsSection.style.display = tab === 'conversations' ? 'flex' : 'none';
  directorySection.style.display = tab === 'directory' ? 'flex' : 'none';

  if (tab === 'recognize') {
    syncCameraControls();
  } else {
    // Release webcam when leaving the live viewfinder so the camera isn't left active.
    stopMainCamera();
    if (tab === 'conversations') loadConversationsTab();
    if (tab === 'directory') loadPeopleDirectory();
  }
}

tabRecognize.addEventListener('click', () => switchTab('recognize'));
tabConversations.addEventListener('click', () => switchTab('conversations'));
tabDirectory.addEventListener('click', () => switchTab('directory'));

if (btnDirectoryRegister) {
  btnDirectoryRegister.addEventListener('click', () => registerModal.classList.add('active'));
}

// Load People Directory
async function loadPeopleDirectory() {
  try {
    peopleList.innerHTML = '<div style="color: var(--text-muted); text-align: center; padding: 20px;">Loading directory...</div>';
    const res = await fetch(`${API_BASE}/people`);
    if (!res.ok) throw new Error('Failed to load people');
    const people = await res.json();
    cachedPeople = people;

    if (people.length === 0) {
      peopleList.innerHTML = `
        <div style="text-align: center; padding: 30px; background: var(--bg-glass); border-radius: var(--radius-md);">
          <p style="color: var(--text-muted); font-size: 0.95rem;">No people registered yet.</p>
          <button type="button" id="btnRegisterFirst" class="btn btn-primary" style="margin: 14px auto 0; display: inline-flex;">
            Register First Person
          </button>
        </div>`;
      const btnFirst = document.getElementById('btnRegisterFirst');
      if (btnFirst) btnFirst.addEventListener('click', () => registerModal.classList.add('active'));
      return;
    }

    const peopleWithCounts = await Promise.all(people.map(async (p) => {
      let faceCount = 0;
      let convoCount = 0;
      try {
        const [facesRes, convosRes] = await Promise.all([
          fetch(`${API_BASE}/people/${encodeURIComponent(p.person_id)}/faces`),
          fetch(`${API_BASE}/people/${encodeURIComponent(p.person_id)}/conversations`),
        ]);
        if (facesRes.ok) faceCount = (await facesRes.json()).length;
        if (convosRes.ok) convoCount = (await convosRes.json()).length;
      } catch (e) {}
      return { ...p, faceCount, convoCount };
    }));

    peopleList.innerHTML = peopleWithCounts.map(p => {
      const safeId = escapeHtml(p.person_id);
      const safeName = escapeHtml(p.name);
      const safeInitial = escapeHtml(p.name.charAt(0).toUpperCase());
      const safeLabel = escapeHtml(p.relationship_label || 'No label');
      const safeWhere = p.where_met ? ` &bull; ${escapeHtml(p.where_met)}` : '';
      return `
      <div class="person-card">
        <div class="person-card-top">
          <div class="person-avatar">${safeInitial}</div>
          <div class="person-info">
            <div class="person-name">${safeName}</div>
            <div class="person-sub">${safeLabel}${safeWhere}</div>
            <div class="person-badges">
              <span class="consent-badge ${p.consented ? 'consent-granted' : 'consent-denied'}" style="margin-top: 0;">
                ${p.consented ? 'Consent Granted' : 'Consent Pending'}
              </span>
              <span class="meta-chip">${p.faceCount} ${p.faceCount === 1 ? 'face' : 'faces'}</span>
              <span class="meta-chip">${p.convoCount} ${p.convoCount === 1 ? 'conversation' : 'conversations'}</span>
            </div>
          </div>
        </div>
        <div class="person-card-actions">
          ${p.consented ? `
            <button type="button" data-action="record" data-person-id="${safeId}" data-person-name="${safeName}" class="btn btn-record">
              <span class="rec-dot-static"></span>
              Record
            </button>
            <button type="button" data-action="enroll" data-person-id="${safeId}" data-person-name="${safeName}" class="btn btn-secondary">
              Enroll Faces
            </button>
            <button type="button" data-action="reset-faces" data-person-id="${safeId}" data-person-name="${safeName}" class="btn btn-secondary" style="border-color: rgba(255, 171, 0, 0.4); color: #ffab00;" title="Clear old samples & capture fresh photos">
              Reset Samples
            </button>` : ''}
          <button type="button" data-action="conversations" data-person-id="${safeId}" data-person-name="${safeName}" class="btn btn-secondary">
            Conversations (${p.convoCount})
          </button>
          <button type="button" data-action="delete" data-person-id="${safeId}" data-person-name="${safeName}" class="btn btn-danger" style="margin-left: auto;">
            Erase
          </button>
        </div>
      </div>`;
    }).join('');
  } catch (err) {
    peopleList.innerHTML = `<div style="color: var(--danger); text-align: center; padding: 20px;">Error connecting to server.</div>`;
  }
}

// Delegated click handlers for People Directory cards
peopleList.addEventListener('click', (e) => {
  const btn = e.target.closest('button[data-action]');
  if (!btn) return;
  const action = btn.dataset.action;
  const personId = btn.dataset.personId;
  const personName = btn.dataset.personName;
  if (action === 'record') openRecordModal(personId, personName);
  if (action === 'conversations') openConversationsModal(personId, personName);
  if (action === 'enroll') openEnrollModal(personId, personName);
  if (action === 'reset-faces') resetAndReenrollFace(personId, personName);
  if (action === 'delete') deletePerson(personId, personName);
});

if (btnRefreshPeople) {
  btnRefreshPeople.addEventListener('click', loadPeopleDirectory);
}

// Person Registration Modal Control
document.getElementById('btnOpenRegisterModal').addEventListener('click', () => {
  registerModal.classList.add('active');
});

document.getElementById('btnCloseModal').addEventListener('click', () => {
  registerModal.classList.remove('active');
});

document.getElementById('btnCancelRegister').addEventListener('click', () => {
  registerModal.classList.remove('active');
});

// Submit Person Registration
registerForm.addEventListener('submit', async (e) => {
  e.preventDefault();
  const name = document.getElementById('inputName').value.trim();
  const relationship_label = document.getElementById('inputRelationship').value.trim() || null;
  const where_met = document.getElementById('inputWhereMet').value.trim() || null;
  const consented = document.getElementById('inputConsent').checked;

  if (!name) return;

  try {
    const res = await fetch(`${API_BASE}/people`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, relationship_label, where_met, consented })
    });

    if (res.status === 201) {
      const person = await res.json();
      showToast(`Registered ${person.name}`, 'success');
      registerModal.classList.remove('active');
      registerForm.reset();

      if (consented) {
        openEnrollModal(person.person_id, person.name);
      } else {
        loadPeopleDirectory();
      }
    } else {
      const errData = await res.json().catch(() => ({}));
      showToast(errData.detail || 'Failed to register person', 'error');
    }
  } catch (err) {
    showToast('Network error registering person', 'error');
  }
});

// Delete Person ("Forget Person" Privacy Erasure)
async function deletePerson(personId, personName) {
  if (!confirm(`Permanently erase all data for "${personName}"? This action cannot be undone.`)) return;

  try {
    const res = await fetch(`${API_BASE}/people/${encodeURIComponent(personId)}`, { method: 'DELETE' });
    if (res.status === 204) {
      if (currentHudPersonId === personId) hideHudCard();
      showToast(`Erased profile & memories for ${personName}`, 'success');
      loadPeopleDirectory();
    } else {
      showToast('Failed to erase profile', 'error');
    }
  } catch (err) {
    showToast('Network error erasing profile', 'error');
  }
}

// Reset/Clear face samples for a person to enable clean re-enrollment
async function resetAndReenrollFace(personId, personName) {
  if (!confirm(`Clear all existing face samples for "${personName}" and re-enroll with fresh photos?`)) return;

  try {
    const res = await fetch(`${API_BASE}/people/${encodeURIComponent(personId)}/faces`, { method: 'DELETE' });
    if (res.status === 204) {
      if (currentHudPersonId === personId) hideHudCard();
      showToast(`Cleared face samples for ${personName}`, 'success');
      openEnrollModal(personId, personName);
    } else {
      showToast('Failed to clear face samples', 'error');
    }
  } catch (err) {
    showToast('Network error clearing face samples', 'error');
  }
}

// Face Enrollment Modal (Phase 3 Integration)
async function openEnrollModal(personId, personName) {
  // Pause viewfinder scanning and free the camera device while enrolling.
  if (mainStream) stopMainCamera();

  currentEnrollPersonId = personId;
  currentEnrollSampleCount = 0;
  document.getElementById('enrollTitle').textContent = `Enroll Face: ${personName}`;
  document.getElementById('enrollSampleCount').textContent = `Samples Captured: 0 / 5`;
  enrollFaceModal.classList.add('active');

  try {
    const res = await fetch(`${API_BASE}/people/${encodeURIComponent(personId)}/faces`);
    if (res.ok) {
      const faces = await res.json();
      currentEnrollSampleCount = faces.length;
      document.getElementById('enrollSampleCount').textContent = `Samples Captured: ${currentEnrollSampleCount} / 5`;
    }
  } catch (e) {}

  await startEnrollCamera();
}

function closeEnrollModal({ refreshDirectory = false } = {}) {
  stopEnrollCamera();
  enrollFaceModal.classList.remove('active');
  currentEnrollPersonId = null;
  if (refreshDirectory || activeTab === 'directory') {
    loadPeopleDirectory();
  }
  syncCameraControls();
}

document.getElementById('btnCloseEnrollModal').addEventListener('click', () => closeEnrollModal());
document.getElementById('btnFinishEnrollment').addEventListener('click', () => closeEnrollModal({ refreshDirectory: true }));

// Capture Face Sample (Phase 3 API call)
document.getElementById('btnCaptureSample').addEventListener('click', async () => {
  if (!currentEnrollPersonId) return;

  try {
    const blob = await captureVideoFrameBlob(enrollWebcam);
    if (!blob) {
      showToast('Enrollment camera not ready. Try "Upload Photo" instead.', 'error');
      return;
    }

    const formData = new FormData();
    formData.append('file', blob, 'sample.jpg');

    const res = await fetch(`${API_BASE}/people/${encodeURIComponent(currentEnrollPersonId)}/faces`, {
      method: 'POST',
      body: formData
    });

    if (res.status === 201) {
      const data = await res.json();
      currentEnrollSampleCount = data.total_samples_for_person;
      document.getElementById('enrollSampleCount').textContent = `Samples Captured: ${currentEnrollSampleCount} / 5`;
      showToast(`Captured face sample #${currentEnrollSampleCount}`, 'success');
    } else {
      const errData = await res.json().catch(() => ({}));
      showToast(errData.detail || 'Face capture failed', 'error');
    }
  } catch (err) {
    showToast('Error uploading face sample', 'error');
  }
});

// File Upload Handlers for Live Recognition & Face Enrollment
const btnUploadFrame = document.getElementById('btnUploadFrame');
const fileUploadInput = document.getElementById('fileUploadInput');
const btnUploadEnrollSample = document.getElementById('btnUploadEnrollSample');
const fileEnrollInput = document.getElementById('fileEnrollInput');

if (btnUploadFrame && fileUploadInput) {
  btnUploadFrame.addEventListener('click', () => fileUploadInput.click());
  fileUploadInput.addEventListener('change', async (e) => {
    const file = e.target.files[0];
    e.target.value = '';
    if (!file) return;
    showToast('Uploading frame for recognition...', 'info');
    setStatus('Scanning Upload...', 'active');
    const formData = new FormData();
    formData.append('file', file, file.name);

    try {
      const res = await fetch(`${API_BASE}/recognize`, {
        method: 'POST',
        body: formData
      });
      if (res.ok) {
        const data = await res.json();
        if (data.matched && data.person) {
          showMatchedPerson(data);
          setStatus(`Matched: ${data.person.name}`, 'matched');
          showToast(`Recognized ${data.person.name}!`, 'success');
        } else {
          hideHudCard();
          setStatus('Unknown Person', mainStream ? 'ready' : '');
          showToast('Unknown Person — No consented match', 'info');
        }
      } else {
        const errData = await res.json().catch(() => ({}));
        hideHudCard();
        setStatus(res.status === 503 ? 'Model Unavailable' : 'Upload Error', 'error');
        showToast(errData.detail || 'Recognition failed', 'error');
      }
    } catch (err) {
      setStatus('Server Unreachable', 'error');
      showToast('Error uploading image for recognition', 'error');
    }
  });
}

const btnOverlayUploadFrame = document.getElementById('btnOverlayUploadFrame');
if (btnOverlayUploadFrame && fileUploadInput) {
  btnOverlayUploadFrame.addEventListener('click', () => fileUploadInput.click());
}

if (btnUploadEnrollSample && fileEnrollInput) {
  btnUploadEnrollSample.addEventListener('click', () => fileEnrollInput.click());
  fileEnrollInput.addEventListener('change', async (e) => {
    const file = e.target.files[0];
    e.target.value = '';
    if (!file || !currentEnrollPersonId) return;
    const formData = new FormData();
    formData.append('file', file, file.name);

    try {
      const res = await fetch(`${API_BASE}/people/${encodeURIComponent(currentEnrollPersonId)}/faces`, {
        method: 'POST',
        body: formData
      });
      if (res.status === 201) {
        const data = await res.json();
        currentEnrollSampleCount = data.total_samples_for_person;
        document.getElementById('enrollSampleCount').textContent = `Samples Captured: ${currentEnrollSampleCount} / 5`;
        showToast(`Enrolled face sample #${currentEnrollSampleCount}`, 'success');
      } else {
        const errData = await res.json().catch(() => ({}));
        showToast(errData.detail || 'Face enrollment failed', 'error');
      }
    } catch (err) {
      showToast('Error uploading face sample', 'error');
    }
  });
}

// Camera & Recognition Controls
const btnRequestCameraPermission = document.getElementById('btnRequestCameraPermission');
if (btnRequestCameraPermission) {
  btnRequestCameraPermission.addEventListener('click', async () => {
    showToast('Requesting camera permission...', 'info');
    const success = await startMainCamera({ enableAutoRecognition: false });
    if (success) {
      showToast('Camera ready! Click "Start Recognition" or "Scan Now".', 'success');
    }
  });
}

btnToggleCamera.addEventListener('click', async () => {
  if (mainStream) {
    stopMainCamera();
    showToast('Camera stopped', 'info');
  } else {
    const success = await startMainCamera({ enableAutoRecognition: false });
    if (success) showToast('Camera started (recognition paused)', 'success');
  }
});

btnSwitchCamera.addEventListener('click', async () => {
  if (!mainStream) return;
  const wasRecognizing = autoRecognitionEnabled;
  currentFacingMode = currentFacingMode === 'environment' ? 'user' : 'environment';
  const success = await startMainCamera({ enableAutoRecognition: wasRecognizing });
  if (success) {
    showToast(`Switched to ${currentFacingMode === 'user' ? 'front' : 'rear'} camera`, 'info');
  }
});

btnToggleRecognition.addEventListener('click', () => {
  if (!mainStream) {
    showToast('Start the camera first to enable recognition.', 'info');
    return;
  }
  if (autoRecognitionEnabled) {
    stopRecognitionLoop();
    showToast('Auto-recognition paused', 'info');
  } else {
    startRecognitionLoop();
    showToast('Auto-recognition active', 'success');
  }
});

btnScanOnce.addEventListener('click', () => {
  performRecognitionFrame({ notifyOnResult: true });
});

// Init on Page Load: keep camera & recognition off until explicit user action
window.addEventListener('DOMContentLoaded', () => {
  syncCameraControls();
});

// Clean up camera & microphone tracks if the user leaves/closes the page
window.addEventListener('beforeunload', () => {
  stopMainCamera();
  stopEnrollCamera();
  stopAudioStreamAndTimer();
});

// ==========================================================================
// Phase 6: Audio Recording & Conversations Management
// ==========================================================================

function formatDuration(seconds) {
  const total = Math.max(0, Math.floor(seconds || 0));
  const mins = String(Math.floor(total / 60)).padStart(2, '0');
  const secs = String(total % 60).padStart(2, '0');
  return `${mins}:${secs}`;
}

function formatBytes(bytes) {
  if (!bytes && bytes !== 0) return '—';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function pickSupportedAudioMimeType() {
  if (typeof MediaRecorder === 'undefined') return '';
  const candidates = [
    'audio/webm;codecs=opus',
    'audio/webm',
    'audio/mp4',
    'audio/ogg;codecs=opus',
    'audio/ogg',
  ];
  return candidates.find(t => MediaRecorder.isTypeSupported(t)) || '';
}

function extensionForMimeType(mime) {
  const base = (mime || '').split(';')[0].trim().toLowerCase();
  if (base === 'audio/mp4') return '.m4a';
  if (base === 'audio/ogg') return '.ogg';
  if (base === 'audio/wav' || base === 'audio/x-wav') return '.wav';
  if (base === 'audio/mpeg') return '.mp3';
  return '.webm';
}

function stopAudioStreamAndTimer() {
  if (recordingTimerInterval) {
    clearInterval(recordingTimerInterval);
    recordingTimerInterval = null;
  }
  if (mediaRecorder && mediaRecorder.state === 'recording') {
    try { mediaRecorder.stop(); } catch (e) {}
  }
  mediaRecorder = null;
  if (audioStream) {
    audioStream.getTracks().forEach(t => t.stop());
    audioStream = null;
  }
  recordingIndicator.classList.remove('recording');
}

function clearPendingAudio() {
  pendingAudioBlob = null;
  pendingAudioFilename = 'recording.webm';
  pendingAudioDuration = null;
  if (pendingAudioPreviewUrl) {
    URL.revokeObjectURL(pendingAudioPreviewUrl);
    pendingAudioPreviewUrl = null;
  }
  audioPreviewPlayer.removeAttribute('src');
  audioPreviewBox.classList.add('hidden');
  btnSaveAudio.disabled = true;
  btnDiscardAudio.disabled = true;
  recordingTimer.textContent = '00:00';
}

function setPendingAudio(blob, filename, durationSec) {
  clearPendingAudio();
  pendingAudioBlob = blob;
  pendingAudioFilename = filename;
  pendingAudioDuration = durationSec;
  pendingAudioPreviewUrl = URL.createObjectURL(blob);
  audioPreviewPlayer.src = pendingAudioPreviewUrl;
  audioPreviewBox.classList.remove('hidden');
  btnSaveAudio.disabled = false;
  btnDiscardAudio.disabled = false;
  recordingStateText.textContent = 'Recording ready to save';
  if (durationSec != null) {
    recordingTimer.textContent = formatDuration(durationSec);
  }
}

async function openRecordModal(personId = null, personName = null) {
  stopAudioStreamAndTimer();
  clearPendingAudio();
  audioDiagMessage.style.display = 'none';
  inputConvoLocation.value = '';
  inputRetentionPolicy.value = 'casual';
  inputWhisperLanguage.value = '';
  chkAutoTranscribe.checked = false;
  chkDeleteAudioAfter.checked = false;
  chkDeleteAudioAfter.disabled = true;
  rowDeleteAudioAfter.style.opacity = '0.55';
  btnSaveAudio.textContent = 'Save Recording';
  recordingStateText.textContent = 'Ready to record';
  btnStartRecording.disabled = false;
  btnStopRecording.disabled = true;
  btnUploadAudioFile.disabled = false;

  if (personId) {
    currentRecordPersonId = personId;
    currentRecordPersonName = personName || 'Person';
    recordPersonGroup.classList.add('hidden');
    recordTitle.textContent = `Record Conversation: ${currentRecordPersonName}`;
  } else {
    // Opened globally from Conversations tab: let user pick any consented person.
    try {
      const res = await fetch(`${API_BASE}/people`);
      if (res.ok) cachedPeople = await res.json();
    } catch (e) {}
    const consented = cachedPeople.filter(p => p.consented);
    if (consented.length === 0) {
      showToast('Register a consented person first before recording.', 'info');
      return;
    }
    inputRecordPerson.innerHTML = consented
      .map(p => `<option value="${escapeHtml(p.person_id)}">${escapeHtml(p.name)}</option>`)
      .join('');
    currentRecordPersonId = consented[0].person_id;
    currentRecordPersonName = consented[0].name;
    recordPersonGroup.classList.remove('hidden');
    recordTitle.textContent = 'New Conversation Recording';
  }

  recordAudioModal.classList.add('active');
}

inputRecordPerson.addEventListener('change', () => {
  const opt = inputRecordPerson.options[inputRecordPerson.selectedIndex];
  currentRecordPersonId = inputRecordPerson.value;
  currentRecordPersonName = opt ? opt.textContent : 'Person';
});

function closeRecordModal() {
  stopAudioStreamAndTimer();
  clearPendingAudio();
  currentRecordPersonId = null;
  currentRecordPersonName = null;
  recordAudioModal.classList.remove('active');
}

btnHudRecord.addEventListener('click', () => {
  if (currentHudPersonId) {
    openRecordModal(currentHudPersonId, currentHudPersonName || 'Person');
  }
});

btnHudConversations.addEventListener('click', () => {
  if (currentHudPersonId) {
    openConversationsModal(currentHudPersonId, currentHudPersonName || 'Person');
  }
});

document.getElementById('btnCloseRecordModal').addEventListener('click', closeRecordModal);

btnStartRecording.addEventListener('click', async () => {
  if (!currentRecordPersonId) return;
  audioDiagMessage.style.display = 'none';
  clearPendingAudio();

  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || typeof MediaRecorder === 'undefined') {
    audioDiagMessage.textContent = 'Microphone recording is not supported in this browser/context. Use "Upload Audio" instead.';
    audioDiagMessage.style.display = 'block';
    return;
  }

  try {
    audioStream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const mimeType = pickSupportedAudioMimeType();
    audioChunks = [];
    mediaRecorder = mimeType
      ? new MediaRecorder(audioStream, { mimeType })
      : new MediaRecorder(audioStream);

    mediaRecorder.addEventListener('dataavailable', (e) => {
      if (e.data && e.data.size > 0) audioChunks.push(e.data);
    });

    mediaRecorder.addEventListener('stop', () => {
      const durationSec = (Date.now() - recordingStartMs) / 1000;
      const recordedMime = (mediaRecorder && mediaRecorder.mimeType) || mimeType || 'audio/webm';
      const blob = new Blob(audioChunks, { type: recordedMime });
      const filename = `recording${extensionForMimeType(recordedMime)}`;
      if (audioStream) {
        audioStream.getTracks().forEach(t => t.stop());
        audioStream = null;
      }
      if (recordingTimerInterval) {
        clearInterval(recordingTimerInterval);
        recordingTimerInterval = null;
      }
      recordingIndicator.classList.remove('recording');
      btnStartRecording.disabled = false;
      btnStopRecording.disabled = true;
      btnUploadAudioFile.disabled = false;
      if (blob.size > 0) {
        setPendingAudio(blob, filename, durationSec);
      } else {
        recordingStateText.textContent = 'No audio captured';
      }
    });

    recordingStartMs = Date.now();
    mediaRecorder.start();
    recordingIndicator.classList.add('recording');
    recordingStateText.textContent = 'Recording in progress...';
    recordingTimer.textContent = '00:00';
    recordingTimerInterval = setInterval(() => {
      recordingTimer.textContent = formatDuration((Date.now() - recordingStartMs) / 1000);
    }, 250);

    btnStartRecording.disabled = true;
    btnStopRecording.disabled = false;
    btnUploadAudioFile.disabled = true;
  } catch (err) {
    console.error('Microphone error:', err);
    audioDiagMessage.textContent = `Microphone error (${err.name || 'Blocked'}): ${err.message || 'Unable to access microphone.'} Use "Upload Audio" to test audio files.`;
    audioDiagMessage.style.display = 'block';
    showToast('Unable to access microphone', 'error');
  }
});

btnStopRecording.addEventListener('click', () => {
  if (mediaRecorder && mediaRecorder.state === 'recording') {
    mediaRecorder.stop();
  }
});

btnUploadAudioFile.addEventListener('click', () => fileAudioInput.click());

fileAudioInput.addEventListener('change', (e) => {
  const file = e.target.files[0];
  e.target.value = '';
  if (!file) return;
  audioDiagMessage.style.display = 'none';
  setPendingAudio(file, file.name, null);
});

btnDiscardAudio.addEventListener('click', () => {
  clearPendingAudio();
  recordingStateText.textContent = 'Ready to record';
  showToast('Recording discarded', 'info');
});

chkAutoTranscribe.addEventListener('change', () => {
  const on = chkAutoTranscribe.checked;
  chkDeleteAudioAfter.disabled = !on;
  if (!on) chkDeleteAudioAfter.checked = false;
  rowDeleteAudioAfter.style.opacity = on ? '1' : '0.55';
  btnSaveAudio.textContent = on ? 'Save & Transcribe' : 'Save Recording';
});

btnSaveAudio.addEventListener('click', async () => {
  if (!currentRecordPersonId || !pendingAudioBlob) return;
  const autoTranscribe = chkAutoTranscribe.checked;
  btnSaveAudio.disabled = true;
  btnSaveAudio.textContent = autoTranscribe ? 'Transcribing...' : 'Saving...';

  const formData = new FormData();
  formData.append('file', pendingAudioBlob, pendingAudioFilename);
  const loc = inputConvoLocation.value.trim();
  if (loc) formData.append('location', loc);
  formData.append('retention_policy', inputRetentionPolicy.value || 'casual');

  let endpoint = `${API_BASE}/people/${encodeURIComponent(currentRecordPersonId)}/conversations/audio`;
  if (autoTranscribe) {
    endpoint = `${API_BASE}/people/${encodeURIComponent(currentRecordPersonId)}/conversations/transcribe-audio`;
    const lang = inputWhisperLanguage.value.trim();
    if (lang) formData.append('language', lang);
    formData.append('delete_audio_after', chkDeleteAudioAfter.checked ? 'true' : 'false');
  } else {
    const durationToSend = pendingAudioDuration != null
      ? pendingAudioDuration
      : (Number.isFinite(audioPreviewPlayer.duration) ? audioPreviewPlayer.duration : null);
    if (durationToSend != null) {
      formData.append('duration_seconds', durationToSend.toFixed(2));
    }
  }

  try {
    const res = await fetch(endpoint, {
      method: 'POST',
      body: formData,
    });
    if (res.status === 201) {
      showToast(
        autoTranscribe
          ? `Transcribed & saved conversation for ${currentRecordPersonName}`
          : `Saved conversation audio for ${currentRecordPersonName}`,
        'success'
      );
      const pid = currentRecordPersonId;
      const pname = currentRecordPersonName;
      closeRecordModal();
      if (activeTab === 'conversations') {
        await loadConversationsTab();
      } else if (activeTab === 'directory') {
        await loadPeopleDirectory();
        openConversationsModal(pid, pname);
      } else {
        openConversationsModal(pid, pname);
      }
    } else {
      const errData = await res.json().catch(() => ({}));
      showToast(errData.detail || 'Failed to save audio', 'error');
      btnSaveAudio.disabled = false;
    }
  } catch (err) {
    showToast('Network error saving audio recording', 'error');
    btnSaveAudio.disabled = false;
  } finally {
    btnSaveAudio.textContent = autoTranscribe ? 'Save & Transcribe' : 'Save Recording';
  }
});

function renderConversationCard(c, { showPersonName = false } = {}) {
  const safeId = escapeHtml(c.conversation_id);
  const when = escapeHtml(new Date(c.timestamp).toLocaleString());
  const loc = c.location ? ` &bull; ${escapeHtml(c.location)}` : '';
  const policyClass = c.retention_policy === 'meeting' ? 'meeting' : '';
  const policyLabel = c.retention_policy === 'meeting' ? 'Meeting' : 'Casual';
  const duration = c.audio_duration_seconds != null ? formatDuration(c.audio_duration_seconds) : '—';
  const size = formatBytes(c.audio_size_bytes);
  const personHeader = showPersonName && c.person_name
    ? `<strong style="color: #fff; font-size: 0.92rem;">${escapeHtml(c.person_name)}</strong>`
    : '';
  const hasTranscriptField = c.transcript !== null && c.transcript !== undefined;
  const langLabel = c.transcript_language
    ? `${escapeHtml(c.transcript_language.toUpperCase())}${c.transcript_language_prob != null ? ` &bull; ${Math.round(c.transcript_language_prob * 100)}%` : ''}`
    : '';
  const modelLabel = c.transcript_model ? escapeHtml(c.transcript_model) : '';
  const segments = Array.isArray(c.segments) ? c.segments : [];
  const segmentsHtml = segments.length > 0 ? `
    <details class="transcript-segments">
      <summary>Timestamps (${segments.length})</summary>
      <div class="segment-list">
        ${segments.map(s => `
          <div class="segment-row">
            <span class="segment-time">[${formatDuration(s.start)} – ${formatDuration(s.end)}]</span>
            <span>${escapeHtml(s.text)}</span>
          </div>`).join('')}
      </div>
    </details>` : '';

  return `
    <div class="conversation-card" data-card-convo-id="${safeId}">
      <div class="conversation-meta">
        <div style="display: flex; flex-direction: column; gap: 2px;">
          ${personHeader}
          <span>${when}${loc}</span>
        </div>
        <div style="display: flex; gap: 6px; align-items: center;">
          ${hasTranscriptField ? '<span class="transcript-badge">Transcribed</span>' : ''}
          <span class="policy-badge ${policyClass}">${policyLabel}</span>
        </div>
      </div>
      ${c.has_audio ? `
        <div style="font-size: 0.76rem; color: var(--text-dim);">
          Duration: ${escapeHtml(duration)} &bull; Size: ${escapeHtml(size)}
        </div>
        <audio controls preload="none" src="${API_BASE}/conversations/${encodeURIComponent(c.conversation_id)}/audio" style="width: 100%;"></audio>
      ` : `
        <div style="font-size: 0.78rem; color: var(--text-dim); font-style: italic;">
          Raw audio deleted (${hasTranscriptField ? 'transcript preserved' : 'metadata retained'}).
        </div>
      `}
      ${hasTranscriptField ? `
        <div class="transcript-box">
          <div class="transcript-header">
            <strong style="color: var(--text-main);">Transcript</strong>
            ${langLabel ? `<span class="meta-chip">${langLabel}</span>` : ''}
            ${modelLabel ? `<span class="meta-chip">${modelLabel}</span>` : ''}
            <button type="button" data-convo-action="edit-transcript" data-convo-id="${safeId}" class="btn btn-secondary btn-sm" style="flex: none; margin-left: auto; padding: 3px 8px; font-size: 0.72rem;">
              Edit
            </button>
          </div>
          <div class="transcript-text" data-transcript-view="${safeId}">${c.transcript ? escapeHtml(c.transcript) : '<em>No speech detected.</em>'}</div>
          <div class="transcript-editor hidden" data-transcript-editor="${safeId}">
            <textarea class="form-input transcript-textarea" data-transcript-input="${safeId}">${escapeHtml(c.transcript || '')}</textarea>
            <div style="display: flex; gap: 8px; justify-content: flex-end;">
              <button type="button" data-convo-action="cancel-transcript" data-convo-id="${safeId}" class="btn btn-secondary btn-sm" style="flex: none;">Cancel</button>
              <button type="button" data-convo-action="save-transcript" data-convo-id="${safeId}" class="btn btn-primary btn-sm" style="flex: none;">Save</button>
            </div>
          </div>
          ${segmentsHtml}
        </div>
      ` : ''}
      <div class="conversation-actions">
        ${c.has_audio ? `
          <button type="button" data-convo-action="transcribe" data-convo-id="${safeId}" class="btn btn-transcribe btn-sm" style="flex: none;">
            ${hasTranscriptField ? 'Re-transcribe' : 'Transcribe'}
          </button>
          <button type="button" data-convo-action="delete-audio" data-convo-id="${safeId}" class="btn btn-secondary btn-sm" style="flex: none;">
            Delete Audio
          </button>` : ''}
        <button type="button" data-convo-action="delete-convo" data-convo-id="${safeId}" class="btn btn-danger btn-sm" style="flex: none;">
          Delete Conversation
        </button>
      </div>
    </div>`;
}

async function handleConversationActionClick(e, onDone) {
  const btn = e.target.closest('button[data-convo-action]');
  if (!btn) return;
  const action = btn.dataset.convoAction;
  const convoId = btn.dataset.convoId;
  const card = btn.closest('.conversation-card');

  if (action === 'transcribe') {
    const origText = btn.textContent;
    btn.disabled = true;
    btn.textContent = 'Transcribing...';
    showToast('Running Whisper transcription...', 'info');
    try {
      const res = await fetch(`${API_BASE}/conversations/${encodeURIComponent(convoId)}/transcribe`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({}),
      });
      if (res.ok) {
        const updated = await res.json();
        showToast(
          updated.transcript ? 'Transcription complete!' : 'Finished — no speech detected',
          'success'
        );
        await onDone();
      } else {
        const errData = await res.json().catch(() => ({}));
        showToast(errData.detail || 'Transcription failed', 'error');
        btn.disabled = false;
        btn.textContent = origText;
      }
    } catch (err) {
      showToast('Network error during transcription', 'error');
      btn.disabled = false;
      btn.textContent = origText;
    }
  } else if (action === 'edit-transcript' && card) {
    card.querySelector('[data-transcript-view]').classList.add('hidden');
    card.querySelector('[data-transcript-editor]').classList.remove('hidden');
  } else if (action === 'cancel-transcript' && card) {
    card.querySelector('[data-transcript-editor]').classList.add('hidden');
    card.querySelector('[data-transcript-view]').classList.remove('hidden');
  } else if (action === 'save-transcript' && card) {
    const textarea = card.querySelector('[data-transcript-input]');
    const newText = textarea ? textarea.value : '';
    btn.disabled = true;
    const res = await fetch(`${API_BASE}/conversations/${encodeURIComponent(convoId)}/transcript`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ transcript: newText }),
    });
    if (res.ok) {
      showToast('Transcript updated', 'success');
      await onDone();
    } else {
      const errData = await res.json().catch(() => ({}));
      showToast(errData.detail || 'Failed to update transcript', 'error');
      btn.disabled = false;
    }
  } else if (action === 'delete-audio') {
    if (!confirm('Delete the raw audio file? Conversation metadata/transcript will be kept.')) return;
    const res = await fetch(`${API_BASE}/conversations/${encodeURIComponent(convoId)}/audio`, { method: 'DELETE' });
    if (res.status === 204) {
      showToast('Raw audio deleted', 'success');
      await onDone();
    } else {
      showToast('Failed to delete audio', 'error');
    }
  } else if (action === 'delete-convo') {
    if (!confirm('Permanently delete this conversation and its audio file?')) return;
    const res = await fetch(`${API_BASE}/conversations/${encodeURIComponent(convoId)}`, { method: 'DELETE' });
    if (res.status === 204) {
      showToast('Conversation deleted', 'success');
      await onDone();
    } else {
      showToast('Failed to delete conversation', 'error');
    }
  }
}

async function loadConversationsTab() {
  allConversationsList.innerHTML = '<div style="color: var(--text-muted); text-align: center; padding: 20px;">Loading conversations...</div>';
  try {
    const peopleRes = await fetch(`${API_BASE}/people`);
    if (peopleRes.ok) {
      cachedPeople = await peopleRes.json();
      const prevVal = convoFilterPersonId;
      filterPersonSelect.innerHTML = '<option value="">All people</option>' + cachedPeople
        .map(p => `<option value="${escapeHtml(p.person_id)}">${escapeHtml(p.name)}</option>`)
        .join('');
      filterPersonSelect.value = cachedPeople.some(p => p.person_id === prevVal) ? prevVal : '';
      convoFilterPersonId = filterPersonSelect.value;
    }

    const params = new URLSearchParams();
    if (convoFilterPersonId) params.set('person_id', convoFilterPersonId);
    if (convoFilterPolicy) params.set('retention_policy', convoFilterPolicy);
    const qs = params.toString() ? `?${params.toString()}` : '';

    const res = await fetch(`${API_BASE}/conversations${qs}`);
    if (!res.ok) throw new Error('Failed to load conversations');
    const convos = await res.json();

    if (convos.length === 0) {
      allConversationsList.innerHTML = `
        <div style="text-align: center; padding: 30px; background: var(--bg-glass); border-radius: var(--radius-md); border: 1px solid var(--border-glass);">
          <p style="color: var(--text-muted); font-size: 0.92rem;">No conversations match this filter yet.</p>
          <button type="button" id="btnEmptyNewRecording" class="btn btn-record btn-sm" style="margin: 14px auto 0; display: inline-flex;">
            <span class="rec-dot-static"></span>
            Record First Conversation
          </button>
        </div>`;
      const btnEmpty = document.getElementById('btnEmptyNewRecording');
      if (btnEmpty) btnEmpty.addEventListener('click', () => openRecordModal());
      return;
    }

    allConversationsList.innerHTML = convos
      .map(c => renderConversationCard(c, { showPersonName: true }))
      .join('');
  } catch (err) {
    allConversationsList.innerHTML = '<div style="color: var(--danger); text-align: center; padding: 20px;">Error loading conversations.</div>';
  }
}

policyFilterChips.addEventListener('click', (e) => {
  const chip = e.target.closest('button[data-policy]');
  if (!chip) return;
  convoFilterPolicy = chip.dataset.policy;
  policyFilterChips.querySelectorAll('.filter-chip').forEach(el => {
    el.classList.toggle('active', el === chip);
  });
  loadConversationsTab();
});

filterPersonSelect.addEventListener('change', () => {
  convoFilterPersonId = filterPersonSelect.value;
  loadConversationsTab();
});

btnRefreshConversations.addEventListener('click', loadConversationsTab);
btnNewRecording.addEventListener('click', () => openRecordModal());
allConversationsList.addEventListener('click', (e) => handleConversationActionClick(e, loadConversationsTab));

async function openConversationsModal(personId, personName) {
  currentConversationsPersonId = personId;
  currentConversationsPersonName = personName;
  conversationsTitle.textContent = `Conversations: ${personName}`;
  conversationsList.innerHTML = '<div style="color: var(--text-muted); text-align: center; padding: 20px;">Loading conversations...</div>';
  conversationsModal.classList.add('active');
  await loadConversationsForPerson(personId);
}

async function loadConversationsForPerson(personId) {
  try {
    const res = await fetch(`${API_BASE}/people/${encodeURIComponent(personId)}/conversations`);
    if (!res.ok) throw new Error('Failed to load conversations');
    const convos = await res.json();

    if (convos.length === 0) {
      conversationsList.innerHTML = `
        <div style="text-align: center; padding: 24px; color: var(--text-muted); font-size: 0.9rem;">
          No conversations recorded yet for ${escapeHtml(currentConversationsPersonName)}.
        </div>`;
      return;
    }

    conversationsList.innerHTML = convos
      .map(c => renderConversationCard(c, { showPersonName: false }))
      .join('');
  } catch (err) {
    conversationsList.innerHTML = '<div style="color: var(--danger); text-align: center; padding: 20px;">Error loading conversations.</div>';
  }
}

document.getElementById('btnCloseConversationsModal').addEventListener('click', () => {
  conversationsModal.classList.remove('active');
  currentConversationsPersonId = null;
  currentConversationsPersonName = null;
});

conversationsList.addEventListener('click', (e) => {
  if (!currentConversationsPersonId) return;
  handleConversationActionClick(e, async () => {
    await loadConversationsForPerson(currentConversationsPersonId);
    if (activeTab === 'directory') loadPeopleDirectory();
  });
});

/* ==========================================================================
   Second Brain in AR — Phase 5 Mobile Camera UI Client Logic
   Communication: Calls FastAPI backend API at current origin or http://localhost:8000
   ========================================================================== */

const API_BASE = window.location.origin.includes('http') 
  ? window.location.origin 
  : 'http://localhost:8000';

// State Variables
let currentStream = null;
let recognitionInterval = null;
let currentEnrollPersonId = null;
let currentEnrollSampleCount = 0;
let isRecognizing = false;

// DOM Elements
const webcam = document.getElementById('webcam');
const enrollWebcam = document.getElementById('enrollWebcam');
const hudCard = document.getElementById('hudCard');
const hudPersonName = document.getElementById('hudPersonName');
const hudConfidence = document.getElementById('hudConfidence');
const hudRelationship = document.getElementById('hudRelationship');
const hudWhereMet = document.getElementById('hudWhereMet');
const hudLastSeen = document.getElementById('hudLastSeen');

const viewfinderSection = document.getElementById('viewfinderSection');
const directorySection = document.getElementById('directorySection');
const peopleList = document.getElementById('peopleList');

const tabRecognize = document.getElementById('tabRecognize');
const tabDirectory = document.getElementById('tabDirectory');

const registerModal = document.getElementById('registerModal');
const enrollFaceModal = document.getElementById('enrollFaceModal');
const registerForm = document.getElementById('registerForm');
const toastContainer = document.getElementById('toastContainer');

// Toast Notification Helper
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

// Camera Initialization
async function startCamera(videoElement) {
  const overlay = document.getElementById('cameraPermissionOverlay');
  try {
    if (currentStream) {
      currentStream.getTracks().forEach(track => track.stop());
    }
    let stream;
    try {
      // Try ideal environment camera (mobile rear), falling back gracefully on desktop
      stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: 'environment' }, width: { ideal: 640 }, height: { ideal: 480 } },
        audio: false
      });
    } catch (e1) {
      // Fallback for PC / Laptop built-in webcams
      stream = await navigator.mediaDevices.getUserMedia({
        video: true,
        audio: false
      });
    }

    currentStream = stream;
    videoElement.srcObject = stream;
    if (overlay && videoElement === webcam) {
      overlay.classList.add('hidden');
    }
    return true;
  } catch (err) {
    console.error('Camera access error:', err.name, err.message, err);
    if (overlay && videoElement === webcam) {
      overlay.classList.remove('hidden');
      const diagMsg = document.getElementById('cameraDiagMessage');
      if (diagMsg) {
        let helpText = `<strong>Error (${err.name || 'Camera Error'}):</strong> ${err.message || 'Unable to access camera.'}`;
        if (err.name === 'NotAllowedError' || err.name === 'PermissionDeniedError') {
          helpText += `<br><br>💡 <strong>Fix:</strong> In Edge/Chrome address bar, click the 🔒 icon next to <code>http://127.0.0.1:8000</code> -> Change Camera to <strong>Allow</strong> -> Refresh page.`;
        } else if (err.name === 'NotFoundError' || err.name === 'DevicesNotFoundError') {
          helpText += `<br><br>💡 <strong>Fix:</strong> No webcam hardware detected on this PC. Click <strong>Upload Frame</strong> below to test photo files!`;
        } else if (err.name === 'NotReadableError' || err.name === 'TrackStartError') {
          helpText += `<br><br>💡 <strong>Fix:</strong> Another app (Zoom/Teams/Camera app) is using your webcam. Close it and retry.`;
        }
        diagMsg.innerHTML = helpText;
        diagMsg.style.display = 'block';
      }
    }
    showToast(`Camera error (${err.name || 'Blocked'}): Use "Upload Frame" for photo testing`, 'error');
    return false;
  }
}

// Convert video frame to JPEG blob
function captureVideoFrameBlob(videoEl) {
  return new Promise((resolve) => {
    const canvas = document.createElement('canvas');
    canvas.width = videoEl.videoWidth || 640;
    canvas.height = videoEl.videoHeight || 480;
    const ctx = canvas.getContext('2d');
    ctx.drawImage(videoEl, 0, 0, canvas.width, canvas.height);
    canvas.toBlob((blob) => {
      resolve(blob);
    }, 'image/jpeg', 0.85);
  });
}

// Real-Time Recognition Loop (Phase 4 Integration)
async function performRecognitionFrame() {
  if (isRecognizing || !webcam.srcObject) return;
  isRecognizing = true;

  try {
    const blob = await captureVideoFrameBlob(webcam);
    if (!blob) {
      isRecognizing = false;
      return;
    }

    const formData = new FormData();
    formData.append('file', blob, 'frame.jpg');

    const res = await fetch(`${API_BASE}/recognize`, {
      method: 'POST',
      body: formData
    });

    if (res.ok) {
      const data = await res.json();
      if (data.matched && data.person) {
        // Show HUD Card Overlay
        hudPersonName.textContent = data.person.name;
        hudConfidence.textContent = `${Math.round(data.similarity * 100)}% match`;
        hudRelationship.textContent = data.person.relationship_label || 'Acquaintance';
        hudWhereMet.textContent = data.person.where_met ? `Met: ${data.person.where_met}` : '';
        hudLastSeen.textContent = data.person.last_seen 
          ? new Date(data.person.last_seen).toLocaleTimeString() 
          : 'Just now';
        hudCard.classList.remove('hidden');
      } else {
        hudCard.classList.add('hidden');
      }
    } else {
      hudCard.classList.add('hidden');
    }
  } catch (err) {
    console.warn('Recognition frame error:', err);
  } finally {
    isRecognizing = false;
  }
}

function startRecognitionLoop() {
  if (recognitionInterval) clearInterval(recognitionInterval);
  recognitionInterval = setInterval(performRecognitionFrame, 2000);
}

function stopRecognitionLoop() {
  if (recognitionInterval) {
    clearInterval(recognitionInterval);
    recognitionInterval = null;
  }
}

// Navigation Tabs
tabRecognize.addEventListener('click', () => {
  tabRecognize.classList.add('active');
  tabDirectory.classList.remove('active');
  viewfinderSection.style.display = 'block';
  directorySection.style.display = 'none';
  startCamera(webcam);
  startRecognitionLoop();
});

tabDirectory.addEventListener('click', () => {
  tabDirectory.classList.add('active');
  tabRecognize.classList.remove('active');
  viewfinderSection.style.display = 'none';
  directorySection.style.display = 'flex';
  stopRecognitionLoop();
  loadPeopleDirectory();
});

// Load People Directory
async function loadPeopleDirectory() {
  try {
    peopleList.innerHTML = '<div style="color: var(--text-muted); text-align: center; padding: 20px;">Loading directory...</div>';
    const res = await fetch(`${API_BASE}/people`);
    if (!res.ok) throw new Error('Failed to load people');
    const people = await res.json();

    if (people.length === 0) {
      peopleList.innerHTML = `
        <div style="text-align: center; padding: 30px; background: var(--bg-glass); border-radius: var(--radius-md);">
          <p style="color: var(--text-muted); font-size: 0.95rem;">No people registered yet.</p>
          <button onclick="document.getElementById('btnOpenRegisterModal').click()" class="btn btn-primary" style="margin: 14px auto 0; display: inline-flex;">
            Register First Person
          </button>
        </div>`;
      return;
    }

    // Fetch face count for each person
    const peopleWithFaces = await Promise.all(people.map(async (p) => {
      let faceCount = 0;
      if (p.consented) {
        try {
          const facesRes = await fetch(`${API_BASE}/people/${p.person_id}/faces`);
          if (facesRes.ok) {
            const faces = await facesRes.json();
            faceCount = faces.length;
          }
        } catch (e) {
          faceCount = 0;
        }
      }
      return { ...p, faceCount };
    }));

    peopleList.innerHTML = peopleWithFaces.map(p => `
      <div class="person-card">
        <div class="person-avatar">${p.name.charAt(0).toUpperCase()}</div>
        <div class="person-info">
          <div class="person-name">${p.name} <span style="font-size: 0.75rem; color: var(--text-dim); font-weight: normal;">(${p.faceCount} face samples)</span></div>
          <div class="person-sub">${p.relationship_label || 'No label'} ${p.where_met ? '• ' + p.where_met : ''}</div>
          <span class="consent-badge ${p.consented ? 'consent-granted' : 'consent-denied'}">
            ${p.consented ? 'Consent Granted' : 'Consent Pending'}
          </span>
        </div>
        <div style="display: flex; gap: 6px; flex-wrap: wrap; justify-content: flex-end;">
          ${p.consented ? `
            <button onclick="openEnrollModal('${p.person_id}', '${p.name}')" class="btn btn-secondary" style="padding: 6px 10px; font-size: 0.78rem;">
              Enroll
            </button>
            <button onclick="resetAndReenrollFace('${p.person_id}', '${p.name}')" class="btn btn-secondary" style="padding: 6px 10px; font-size: 0.78rem; border-color: rgba(255, 171, 0, 0.4); color: #ffab00;" title="Clear old samples & capture fresh photos">
              Reset Samples
            </button>` : ''}
          <button onclick="deletePerson('${p.person_id}', '${p.name}')" class="btn btn-danger" style="padding: 6px 10px; font-size: 0.78rem;">
            Erase
          </button>
        </div>
      </div>
    `).join('');
  } catch (err) {
    peopleList.innerHTML = `<div style="color: var(--danger); text-align: center; padding: 20px;">Error connecting to server.</div>`;
  }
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
      const errData = await res.json();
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
    const res = await fetch(`${API_BASE}/people/${personId}`, { method: 'DELETE' });
    if (res.status === 204) {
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
    const res = await fetch(`${API_BASE}/people/${personId}/faces`, { method: 'DELETE' });
    if (res.status === 204) {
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
  currentEnrollPersonId = personId;
  currentEnrollSampleCount = 0;
  document.getElementById('enrollTitle').textContent = `Enroll Face: ${personName}`;
  document.getElementById('enrollSampleCount').textContent = `Samples Captured: 0 / 5`;
  enrollFaceModal.classList.add('active');

  // Fetch current face count for person
  try {
    const res = await fetch(`${API_BASE}/people/${personId}/faces`);
    if (res.ok) {
      const faces = await res.json();
      currentEnrollSampleCount = faces.length;
      document.getElementById('enrollSampleCount').textContent = `Samples Captured: ${currentEnrollSampleCount} / 5`;
    }
  } catch (e) {}

  startCamera(enrollWebcam);
}

document.getElementById('btnCloseEnrollModal').addEventListener('click', () => {
  enrollFaceModal.classList.remove('active');
  startCamera(webcam);
});

document.getElementById('btnFinishEnrollment').addEventListener('click', () => {
  enrollFaceModal.classList.remove('active');
  startCamera(webcam);
  loadPeopleDirectory();
});

// Capture Face Sample (Phase 3 API call)
document.getElementById('btnCaptureSample').addEventListener('click', async () => {
  if (!currentEnrollPersonId) return;

  try {
    const blob = await captureVideoFrameBlob(enrollWebcam);
    if (!blob) return;

    const formData = new FormData();
    formData.append('file', blob, 'sample.jpg');

    const res = await fetch(`${API_BASE}/people/${currentEnrollPersonId}/faces`, {
      method: 'POST',
      body: formData
    });

    if (res.status === 201) {
      const data = await res.json();
      currentEnrollSampleCount = data.total_samples_for_person;
      document.getElementById('enrollSampleCount').textContent = `Samples Captured: ${currentEnrollSampleCount} / 5`;
      showToast(`Captured face sample #${currentEnrollSampleCount}`, 'success');
    } else {
      const errData = await res.json();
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
    if (!file) return;
    showToast('Uploading frame for recognition...', 'info');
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
          hudPersonName.textContent = data.person.name;
          hudConfidence.textContent = `${Math.round(data.similarity * 100)}% match`;
          hudRelationship.textContent = data.person.relationship_label || 'Acquaintance';
          hudWhereMet.textContent = data.person.where_met ? `Met: ${data.person.where_met}` : '';
          hudLastSeen.textContent = data.person.last_seen 
            ? new Date(data.person.last_seen).toLocaleTimeString() 
            : 'Just now';
          hudCard.classList.remove('hidden');
          showToast(`Recognized ${data.person.name}!`, 'success');
        } else {
          hudCard.classList.add('hidden');
          showToast('Unknown Person — No stored match', 'info');
        }
      } else {
        const errData = await res.json();
        showToast(errData.detail || 'Recognition failed', 'error');
      }
    } catch (err) {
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
    if (!file || !currentEnrollPersonId) return;
    const formData = new FormData();
    formData.append('file', file, file.name);

    try {
      const res = await fetch(`${API_BASE}/people/${currentEnrollPersonId}/faces`, {
        method: 'POST',
        body: formData
      });
      if (res.status === 201) {
        const data = await res.json();
        currentEnrollSampleCount = data.total_samples_for_person;
        document.getElementById('enrollSampleCount').textContent = `Samples Captured: ${currentEnrollSampleCount} / 5`;
        showToast(`Enrolled face sample #${currentEnrollSampleCount}`, 'success');
      } else {
        const errData = await res.json();
        showToast(errData.detail || 'Face enrollment failed', 'error');
      }
    } catch (err) {
      showToast('Error uploading face sample', 'error');
    }
  });
}

// Enable Camera Access Button (Explicit User Gesture)
const btnRequestCameraPermission = document.getElementById('btnRequestCameraPermission');
if (btnRequestCameraPermission) {
  btnRequestCameraPermission.addEventListener('click', async () => {
    showToast('Requesting camera permission...', 'info');
    const success = await startCamera(webcam);
    if (success) {
      showToast('Camera access granted!', 'success');
    }
  });
}

// Toggle Camera
document.getElementById('btnToggleCamera').addEventListener('click', () => {
  startCamera(webcam);
});

// Init on Page Load
window.addEventListener('DOMContentLoaded', () => {
  startCamera(webcam);
  startRecognitionLoop();
});

// UI Screens State Machine
const SCREENS = {
    AUTH: 'screen-auth',
    FORMAT: 'screen-format',
    UPLOAD: 'screen-upload',
    PROCESSING: 'screen-processing',
    CROP_CONFIRM: 'screen-crop-confirm',
    EDITOR: 'screen-editor',
    DOWNLOAD: 'screen-download'
};

// Keep API requests anchored to the local backend even if the browser has a
// cached page, opens index.html from disk, or uses localhost as the page host.
const API_ORIGIN = 'http://127.0.0.1:8000';
const apiUrl = (path) => `${API_ORIGIN}${path}`;

let currentScreen = SCREENS.AUTH;
let token = localStorage.getItem('token') || '';
let username = localStorage.getItem('username') || '';
let selectedFormat = 'original';
let selectedFiles = [];
let currentProjectId = null;
let currentJobId = null;
let eventSource = null;
let statusRecoveryTimer = null;
let terminalJobHandled = false;

// Auth Tab selection
const tabLogin = document.getElementById('tab-login');
const tabRegister = document.getElementById('tab-register');
const groupEmail = document.getElementById('group-email');
const authForm = document.getElementById('auth-form');
const authSubmitBtn = document.getElementById('auth-submit-btn');
const authError = document.getElementById('auth-error');
const userProfileBadge = document.getElementById('user-profile-badge');
const userDisplayName = document.getElementById('user-display-name');
const logoutBtn = document.getElementById('logout-btn');

let authMode = 'login'; // 'login' | 'register'

tabLogin.addEventListener('click', () => {
    authMode = 'login';
    tabLogin.classList.add('active');
    tabRegister.classList.remove('active');
    groupEmail.classList.add('hidden');
    authSubmitBtn.textContent = 'Log In';
    authError.classList.add('hidden');
});

tabRegister.addEventListener('click', () => {
    authMode = 'register';
    tabRegister.classList.add('active');
    tabLogin.classList.remove('active');
    groupEmail.classList.remove('hidden');
    authSubmitBtn.textContent = 'Sign Up';
    authError.classList.add('hidden');
});

// App init
document.addEventListener('DOMContentLoaded', () => {
    const voiceVolumeSlider = document.getElementById('opt-tts-volume');
    const voiceVolumeDisplay = document.getElementById('tts-volume-display');
    if (voiceVolumeSlider && voiceVolumeDisplay) {
        const updateVoiceVolume = () => {
            const value = Number(voiceVolumeSlider.value);
            const label = value >= 90 ? 'Maximum' : value >= 35 ? 'Moderate' : 'Low';
            voiceVolumeDisplay.textContent = `${label} (${value}%)`;
            voiceVolumeSlider.setAttribute('aria-valuetext', `${label} volume, ${value} percent`);
        };
        voiceVolumeSlider.addEventListener('input', updateVoiceVolume);
        updateVoiceVolume();
    }
    if (token) {
        validateStoredSession();
    } else {
        navigateTo(SCREENS.AUTH);
    }
    setupFormatCards();
    setupDropZone();
});

async function validateStoredSession() {
    try {
        const res = await fetch(apiUrl('/api/v2/projects'), {
            headers: { 'Authorization': `Bearer ${token}` }
        });
        if (!res.ok) {
            showUserLoggedOut();
            navigateTo(SCREENS.AUTH);
            authError.textContent = 'Your session expired or was reset. Please log in again.';
            authError.classList.remove('hidden');
            return;
        }
        showUserLoggedIn();
        navigateTo(SCREENS.FORMAT);
    } catch (_) {
        showUserLoggedOut();
        navigateTo(SCREENS.AUTH);
        authError.textContent = 'Could not connect to the server.';
        authError.classList.remove('hidden');
    }
}

async function apiError(response, fallback) {
    let message = fallback;
    try {
        const raw = await response.text();
        if (raw) {
            try {
                const data = JSON.parse(raw);
                message = data.detail || message;
            } catch (_) {
                message = `${fallback} (HTTP ${response.status}: ${raw})`;
            }
        } else {
            message = `${fallback} (HTTP ${response.status})`;
        }
    } catch (_) {}
    if (response.status === 401) {
        showUserLoggedOut();
        navigateTo(SCREENS.AUTH);
        message = `${message} Please log in again.`;
    }
    return new Error(message);
}

function navigateTo(screenId) {
    document.querySelectorAll('.screen').forEach(s => s.classList.remove('active'));
    document.getElementById(screenId).classList.add('active');
    currentScreen = screenId;
}

function showUserLoggedIn() {
    userProfileBadge.classList.remove('hidden');
    userDisplayName.textContent = username;
}

function showUserLoggedOut() {
    userProfileBadge.classList.add('hidden');
    localStorage.removeItem('token');
    localStorage.removeItem('username');
    token = '';
    username = '';
}

// Log out trigger
logoutBtn.addEventListener('click', () => {
    showUserLoggedOut();
    navigateTo(SCREENS.AUTH);
});

// Auth form submission handler
authForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    authError.classList.add('hidden');

    const uVal = document.getElementById('auth-username').value;
    const pVal = document.getElementById('auth-password').value;

    try {
        if (authMode === 'register') {
            const eVal = document.getElementById('auth-email').value;
            const res = await fetch(apiUrl('/api/v2/auth/register'), {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ username: uVal, email: eVal, password: pVal })
            });
            if (!res.ok) {
                const data = await res.json();
                throw new Error(data.detail || 'Registration failed.');
            }
            // Toggle back to login automatically
            tabLogin.click();
            alert('Registration successful! Please log in.');
        } else {
            const res = await fetch(apiUrl('/api/v2/auth/login'), {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ username: uVal, password: pVal })
            });
            if (!res.ok) {
                const data = await res.json();
                throw new Error(data.detail || 'Login failed.');
            }
            const data = await res.json();
            token = data.access_token;
            username = data.username;
            localStorage.setItem('token', token);
            localStorage.setItem('username', username);
            showUserLoggedIn();
            navigateTo(SCREENS.FORMAT);
        }
    } catch (err) {
        authError.textContent = err.message;
        authError.classList.remove('hidden');
    }
});

// Orientation / Format selection
function setupFormatCards() {
    const cards = document.querySelectorAll('.format-card');
    cards.forEach(card => {
        card.addEventListener('click', () => {
            cards.forEach(c => c.classList.remove('active'));
            card.classList.add('active');
            selectedFormat = card.dataset.format;
            // Instantly transition to Upload view
            navigateTo(SCREENS.UPLOAD);
        });
    });
}

// Drag & Drop Media Upload
const dropZone = document.getElementById('drop-zone');
const fileInput = document.getElementById('video-file-input');
const generateBtn = document.getElementById('generate-btn');
const backBtn = document.getElementById('upload-back-btn');

function setupDropZone() {
    dropZone.addEventListener('click', () => fileInput.click());

    dropZone.addEventListener('dragover', (e) => {
        e.preventDefault();
        dropZone.classList.add('dragover');
    });

    dropZone.addEventListener('dragleave', () => {
        dropZone.classList.remove('dragover');
    });

    dropZone.addEventListener('drop', (e) => {
        e.preventDefault();
        dropZone.classList.remove('dragover');
        if (e.dataTransfer.files.length > 0) {
            handleFileSelect(e.dataTransfer.files);
        }
    });

    fileInput.addEventListener('change', () => {
        if (fileInput.files.length > 0) {
            handleFileSelect(fileInput.files);
        }
    });
}

function handleFileSelect(files) {
    for (let i = 0; i < files.length; i++) {
        const file = files[i];
        if (file.type !== 'video/mp4') {
            alert('Please upload MP4 video files only.');
            continue;
        }
        // Avoid duplicates
        if (!selectedFiles.some(f => f.name === file.name && f.size === file.size)) {
            selectedFiles.push(file);
        }
    }
    renderSelectedFiles();
}

function renderSelectedFiles() {
    const container = document.getElementById('selected-files-container');
    container.innerHTML = '';
    
    if (selectedFiles.length === 0) {
        generateBtn.disabled = true;
        return;
    }
    
    selectedFiles.forEach((file, index) => {
        const item = document.createElement('div');
        item.className = 'file-info';
        item.style.marginTop = '0px';
        item.innerHTML = `
            <span style="font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 70%;">${file.name}</span>
            <div style="display: flex; align-items: center; gap: 15px;">
                <span style="color: var(--text-muted); font-size: 0.85rem;">(${(file.size / (1024 * 1024)).toFixed(1)} MB)</span>
                <button class="btn" style="background: rgba(239, 68, 68, 0.2); border-color: rgba(239, 68, 68, 0.4); color: #ef4444; padding: 4px 8px; font-size: 11px; min-width: auto; height: auto;" onclick="removeSelectedFile(${index})">✕</button>
            </div>
        `;
        container.appendChild(item);
    });
    
    generateBtn.disabled = false;
}

window.removeSelectedFile = function(index) {
    selectedFiles.splice(index, 1);
    renderSelectedFiles();
};

backBtn.addEventListener('click', () => {
    navigateTo(SCREENS.FORMAT);
});

// Generate button trigger: Creates project and uploads file
generateBtn.addEventListener('click', async () => {
    if (selectedFiles.length === 0) return;

    generateBtn.disabled = true;
    generateBtn.textContent = 'Uploading...';

    try {
        // Step 1: Create Project
        const pRes = await fetch(apiUrl('/api/v2/projects'), {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${token}`
            },
            body: JSON.stringify({ name: `AetherProject_${Date.now()}` })
        });
        if (!pRes.ok) throw await apiError(pRes, 'Could not create project.');
        const proj = await pRes.json();
        currentProjectId = proj.id;

        // Step 2: Upload Video and Start Edit Job
        const formData = new FormData();
        formData.append('project_id', currentProjectId);
        formData.append('target_format', selectedFormat);
        // Use FastAPI's scalar upload field for the common one-video case.
        // Sending a one-item array through the optional List[UploadFile]
        // field can make Starlette reject the multipart body before route
        // validation on some Windows/browser combinations.
        if (selectedFiles.length === 1) {
            formData.append('file', selectedFiles[0], selectedFiles[0].name);
        } else {
            for (let i = 0; i < selectedFiles.length; i++) {
                formData.append('files', selectedFiles[i], selectedFiles[i].name);
            }
        }

        // Retrieve custom configurations from UI options
        const videoTopic = document.getElementById('opt-video-topic').value || '';
        const voiceoverScript = document.getElementById('opt-voiceover-script').value || '';
        const captionEnabled = document.querySelector('input[name="opt-caption-enabled"]:checked').value;
        const captionColor = document.getElementById('opt-caption-color').value;
        const captionLanguage = document.getElementById('opt-caption-language').value;
        const targetDuration = document.getElementById('opt-target-duration').value;

        formData.append('video_topic', videoTopic);
        formData.append('voiceover_script', voiceoverScript);
        formData.append('tts_voice', document.getElementById('opt-tts-voice').value);
        formData.append('tts_speed', document.getElementById('opt-tts-speed').value);
        // Map the intuitive 0-100 slider onto the backend's safe 0.25-2.0 gain range.
        const voiceVolumePercent = Number(document.getElementById('opt-tts-volume').value);
        const voiceGain = 0.25 + (voiceVolumePercent / 100) * 1.75;
        formData.append('tts_volume', voiceGain.toFixed(3));
        formData.append('caption_enabled', captionEnabled);
        formData.append('caption_color', captionColor);
        formData.append('caption_language', captionLanguage);
        formData.append('target_duration', targetDuration);

        const jRes = await fetch(apiUrl('/api/v2/jobs'), {
            method: 'POST',
            headers: {
                'Authorization': `Bearer ${token}`
            },
            body: formData
        });
        if (!jRes.ok) throw await apiError(jRes, 'Upload & generation failed.');
        const job = await jRes.json();
        currentJobId = job.job_id;

        // Step 3: Switch to processing screen and connect SSE Stream
        navigateTo(SCREENS.PROCESSING);
        connectSSEStream(currentJobId);

    } catch (err) {
        alert(err.message);
        generateBtn.disabled = false;
        generateBtn.textContent = 'Generate Video';
    }
});

let isRemixing = false;
let isApplyingAdvancedEffects = false;

// Real-Time Progress Stream via Server-Sent Events (SSE)
function connectSSEStream(jobId) {
    if (eventSource) eventSource.close();
    if (statusRecoveryTimer) clearTimeout(statusRecoveryTimer);
    terminalJobHandled = false;

    // Pass token as query parameter for SSE
    eventSource = new EventSource(apiUrl(`/api/v2/jobs/${jobId}/stream?token=${encodeURIComponent(token)}`));

    eventSource.onmessage = (event) => {
        const data = JSON.parse(event.data);
        handleJobUpdate(jobId, data);
    };

    eventSource.onerror = (err) => {
        console.error('SSE Error:', err);
        eventSource.close();
        recoverJobStatus(jobId);
    };
}

function handleJobUpdate(jobId, data) {
    updateProgressUI(data);
    if (terminalJobHandled) return;
    if (data.status === 'COMPLETED') {
        terminalJobHandled = true;
        if (eventSource) eventSource.close();
        if (statusRecoveryTimer) clearTimeout(statusRecoveryTimer);
        if (isRemixing || isApplyingAdvancedEffects) {
            isRemixing = false;
            isApplyingAdvancedEffects = false;
            loadDownloadScreen(jobId, data);
        } else {
            loadEditorScreen(jobId, data);
        }
    } else if (data.status === 'FAILED') {
        terminalJobHandled = true;
        if (eventSource) eventSource.close();
    } else if (data.status === 'WAITING_CROP_CONFIRM') {
        terminalJobHandled = true;
        if (eventSource) eventSource.close();
        loadCropConfirmation(data.crop_suggestion);
    }
}

async function recoverJobStatus(jobId) {
    if (terminalJobHandled) return;
    try {
        const response = await fetch(apiUrl(`/api/v2/jobs/${jobId}`), {
            headers: { 'Authorization': `Bearer ${token}` }
        });
        if (!response.ok) throw await apiError(response, 'Could not recover job status.');
        const data = await response.json();
        handleJobUpdate(jobId, data);
        if (!terminalJobHandled) {
            statusRecoveryTimer = setTimeout(() => recoverJobStatus(jobId), 3000);
        }
    } catch (error) {
        console.error('Status recovery failed:', error);
        statusRecoveryTimer = setTimeout(() => recoverJobStatus(jobId), 3000);
    }
}


function updateProgressUI(data) {
    // Fill overall progress bar
    document.getElementById('pipeline-progress-fill').style.width = `${data.progress}%`;
    document.getElementById('pipeline-progress-text').textContent = `${data.progress}% Complete`;
    document.getElementById('pipeline-status-text').textContent = `Pipeline status: ${data.status}`;

    let pipelineError = document.getElementById('pipeline-error');
    if (!pipelineError) {
        pipelineError = document.createElement('p');
        pipelineError.id = 'pipeline-error';
        pipelineError.className = 'error-msg hidden';
        document.getElementById('pipeline-status-text').parentElement.after(pipelineError);
    }
    if (data.status === 'FAILED') {
        pipelineError.textContent = `Processing failed: ${data.error_message || 'Unknown error'}`;
        pipelineError.classList.remove('hidden');
    } else {
        pipelineError.classList.add('hidden');
    }

    const grid = document.getElementById('agent-grid');
    grid.innerHTML = '';

    const steps = data.steps || [];
    steps.forEach(step => {
        const card = document.createElement('div');
        card.className = `agent-card ${step.status.toLowerCase()}`;
        if (step.status === 'RUNNING') card.classList.add('active');
        if (step.status === 'DONE') card.classList.add('completed');

        card.innerHTML = `
            <div class="agent-header">
                <span class="agent-name">${step.agent_name}</span>
                <span class="agent-status-badge badge-${step.status.toLowerCase()}">${step.status}</span>
            </div>
            <p class="agent-msg">${step.message || 'Waiting...'}</p>
        `;
        grid.appendChild(card);
    });
}

// Crop Confirmation UI
function loadCropConfirmation(suggestion) {
    navigateTo(SCREENS.CROP_CONFIRM);
    document.getElementById('crop-description').textContent = suggestion.description;
}

document.getElementById('btn-crop-approve').addEventListener('click', () => sendCropConfirmation(1));
document.getElementById('btn-crop-reject').addEventListener('click', () => sendCropConfirmation(0));

async function sendCropConfirmation(confirmVal) {
    try {
        const res = await fetch(apiUrl(`/api/v2/jobs/${currentJobId}/approve-crop`), {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${token}`
            },
            body: JSON.stringify({ confirm: confirmVal })
        });
        if (!res.ok) throw new Error('Failed to submit crop preference.');

        // Return to progress screen and reconnect SSE
        navigateTo(SCREENS.PROCESSING);
        connectSSEStream(currentJobId);
    } catch (err) {
        alert(err.message);
    }
}

// Final Download & Video Player screen
function loadDownloadScreen(jobId, data = null) {
    navigateTo(SCREENS.DOWNLOAD);

    // Set authenticated download URL
    const videoPlayer = document.getElementById('output-video-player');
    const dlLink = document.getElementById('download-link');

    // Append token to download path to pass JWT verification in backend download endpoint
    // The advanced pass replaces the asset at the same endpoint. A unique
    // revision prevents the browser from replaying its cached pre-effects file.
    const dlUrl = apiUrl(`/api/v2/jobs/${jobId}/download?token=${encodeURIComponent(token)}&revision=${Date.now()}`);

    videoPlayer.pause();
    videoPlayer.removeAttribute('src');
    videoPlayer.load();
    videoPlayer.src = dlUrl;
    videoPlayer.load();
    dlLink.href = dlUrl;

    const advancedBtn = document.getElementById('advanced-effects-btn');
    const advancedApplied = Boolean(data && data.steps && data.steps.some(
        step => step.agent_name === 'Advanced Stickers & Overlays' && step.status === 'DONE'
    ));
    advancedBtn.disabled = advancedApplied;
    advancedBtn.textContent = advancedApplied ? 'Advanced Effects Applied' : 'Advanced AI Effects';
    advancedBtn.onclick = advancedApplied ? null : () => startAdvancedEffects(jobId, advancedBtn);
}

async function startAdvancedEffects(jobId, button) {
    button.disabled = true;
    button.textContent = 'Starting Advanced Agent...';
    try {
        const response = await fetch(apiUrl(`/api/v2/jobs/${jobId}/advanced-effects`), {
            method: 'POST',
            headers: { 'Authorization': `Bearer ${token}` }
        });
        if (!response.ok) throw await apiError(response, 'Could not start advanced effects.');
        isApplyingAdvancedEffects = true;
        navigateTo(SCREENS.PROCESSING);
        connectSSEStream(jobId);
    } catch (error) {
        button.disabled = false;
        button.textContent = 'Advanced AI Effects';
        alert(error.message);
    }
}

document.getElementById('start-over-btn').addEventListener('click', () => {
    // Reset state and create a new project
    selectedFiles = [];
    currentProjectId = null;
    currentJobId = null;
    renderSelectedFiles();
    fileInput.value = '';
    generateBtn.disabled = true;
    generateBtn.textContent = 'Generate Video';
    navigateTo(SCREENS.FORMAT);
});

// Interactive SFX and timeline editor screen
let currentSfxEvents = [];

function loadEditorScreen(jobId, data) {
    navigateTo(SCREENS.EDITOR);

    // Setup background music volume slider listener
    const volumeSlider = document.getElementById('editor-music-volume');
    const volumeDisplay = document.getElementById('volume-val-display');
    
    if (volumeSlider && volumeDisplay) {
        volumeSlider.oninput = () => {
            volumeDisplay.textContent = `${volumeSlider.value}%`;
        };
    }

    // Find the Sound Effects agent output for dynamic list loading
    const sfxStep = data.steps ? data.steps.find(s => s.agent_name === 'Sound Effects') : null;
    currentSfxEvents = sfxStep && sfxStep.output && sfxStep.output.events ? sfxStep.output.events : [];

    renderSfxList();

    // Export button triggers final download preview screen via backend remix
    const exportBtn = document.getElementById('editor-export-btn');
    const currentDownload = document.getElementById('editor-download-current-btn');
    exportBtn.disabled = false;
    exportBtn.textContent = 'Generate Video Export';
    if (currentDownload) {
        currentDownload.href = apiUrl(`/api/v2/jobs/${jobId}/download?token=${encodeURIComponent(token)}`);
    }
    const advancedEffectsBtn = document.getElementById('editor-advanced-effects-btn');
    const advancedApplied = Boolean(data.steps && data.steps.some(
        step => step.agent_name === 'Advanced Stickers & Overlays' && step.status === 'DONE'
    ));
    advancedEffectsBtn.disabled = advancedApplied;
    advancedEffectsBtn.textContent = advancedApplied ? 'Advanced Effects Applied' : 'Advanced AI Effects';
    advancedEffectsBtn.onclick = advancedApplied ? null : () => startAdvancedEffects(jobId, advancedEffectsBtn);
    exportBtn.onclick = async () => {
        exportBtn.disabled = true;
        exportBtn.textContent = 'Remixing Audio & Video...';
        
        const musicTrack = document.getElementById('editor-music-track').value;
        const volumeVal = parseFloat(volumeSlider.value) / 100.0;
        
        try {
            isRemixing = true;
            const controller = new AbortController();
            const timeoutId = setTimeout(() => controller.abort(), 15000);
            const res = await fetch(apiUrl(`/api/v2/jobs/${jobId}/remix`), {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'Authorization': `Bearer ${token}`
                },
                body: JSON.stringify({ music_track: musicTrack, volume: volumeVal }),
                signal: controller.signal
            });
            clearTimeout(timeoutId);
            if (!res.ok) throw new Error('Remix request failed.');
            
            // Reconnect to progress screen while the remix happens in background
            navigateTo(SCREENS.PROCESSING);
            connectSSEStream(jobId);
        } catch (err) {
            isRemixing = false;
            const message = err.name === 'AbortError'
                ? 'The remix request timed out. Your completed video is still safe; try again or download the current version.'
                : err.message;
            alert(message);
            exportBtn.disabled = false;
            exportBtn.textContent = 'Generate Video Export';
        }
    };
}

function renderSfxList() {
    const container = document.getElementById('sfx-events-container');
    container.innerHTML = '';

    if (currentSfxEvents.length === 0) {
        container.innerHTML = '<p class="sfx-name" style="color: var(--text-muted); text-align: center;">No active sound effects applied.</p>';
        return;
    }

    currentSfxEvents.forEach((evt, idx) => {
        const item = document.createElement('div');
        item.className = 'sfx-item';
        item.innerHTML = `
            <span class="sfx-name">🔔 ${evt.sfx} (at ${evt.time}s)</span>
            <button class="sfx-delete-btn" onclick="removeSfxItem(${idx})">Delete</button>
        `;
        container.appendChild(item);
    });
}

window.removeSfxItem = function (index) {
    currentSfxEvents.splice(index, 1);
    renderSfxList();
};

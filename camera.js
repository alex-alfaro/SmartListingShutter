const video = element.querySelector('video');
const status = element.querySelector('[role="status"]');
const start = element.querySelector('[data-start]');
const stop = element.querySelector('[data-stop]');
const snap = element.querySelector('[data-snap]');
snap.addEventListener('click', () => {
    if (!stream || snap.disabled || video.readyState < 2) return;
    const canvas = document.createElement('canvas');
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    if (canvas.width * canvas.height > 4000000) {
        status.textContent = 'Use a camera resolution of at most 4 megapixels.';
        return;
    }
    canvas.getContext('2d').drawImage(video, 0, 0);
    recordShot(canvas.toDataURL('image/png'));
});
let stream = null;
const info = element.querySelector('[data-camera-info]');
const cameraName = element.querySelector('[data-camera-name]');
const specs = element.querySelector('[data-camera-specs]');
function updateSpecs() {
    const track = stream?.getVideoTracks()[0];
    if (!track) return;
    const sections = [];
    for (const [heading, method] of [['Current settings', 'getSettings'], ['Capabilities', 'getCapabilities']]) {
        try {
            const rows = Object.entries(track[method]?.() || {}).map(([key, value]) => {
                const label = key.replace(/([a-z])([A-Z])/g, '$1 $2').toLowerCase();
                return label + ': ' + (typeof value === 'object' ? JSON.stringify(value) : value);
            });
            if (rows.length) sections.push([heading, ...rows].join('\n'));
        } catch {
            // Some browsers restrict camera capability queries.
        }
    }
    specs.textContent = sections.join('\n\n') || 'No camera specifications reported by this browser.';
}
info.addEventListener('mouseenter', updateSpecs);
cameraName.addEventListener('focus', updateSpecs);
// A late permission grant must never reconnect a stopped or superseded camera.
let generation = 0;
let disposed = false;

function release(message = 'Camera off.') {
    generation += 1;
    if (stream) stream.getTracks().forEach(track => track.stop());
    stream = null;
    info.hidden = true;
    specs.textContent = "";
    video.srcObject = null;
    start.disabled = disposed;
    stop.disabled = true;
    snap.disabled = true;
    status.textContent = message;
}

const picker = element.querySelector('[data-camera-picker]');
const select = element.querySelector('[data-camera-select]');
async function listCameras() {
    const request = generation;
    try {
        const devices = await navigator.mediaDevices.enumerateDevices();
        if (disposed || request !== generation) return;
        const cameras = devices.filter(device => device.kind === 'videoinput' && device.deviceId);
        const active = stream?.getVideoTracks()[0]?.getSettings?.().deviceId || select.value;
        select.replaceChildren(...cameras.map((device, index) =>
            new Option(device.label || 'Camera ' + (index + 1), device.deviceId)));
        if (cameras.some(device => device.deviceId === active)) select.value = active;
        picker.hidden = cameras.length < 2;
    } catch {
        // Keep the default camera usable when device enumeration is unavailable.
    }
}
navigator.mediaDevices?.addEventListener?.('devicechange', listCameras);
select.addEventListener('change', async () => {
    const wasRunning = !stop.disabled;
    if (wasRunning) {
        release();
        await startCamera();
    }
});
async function startCamera() {
    if (disposed || start.disabled) return;
    const request = ++generation;
    start.disabled = true;
    stop.disabled = false;
    status.textContent = 'Requesting camera access. Allow access in Vivaldi.';
    try {
        if (!navigator.mediaDevices?.getUserMedia) {
            release('Camera unavailable. Open the app on localhost or HTTPS in Vivaldi, then Start camera.');
            return;
        }
        const choice = select.value;
        // Prefer native QHD when available. Lower-resolution cameras can negotiate down.
        const constraints = {
            width: {ideal: 2560, max: 2560},
            height: {ideal: 1440, max: 1440},
            resizeMode: {ideal: 'none'},
        };
        if (choice) constraints.deviceId = {exact: choice};
        const acquired = await navigator.mediaDevices.getUserMedia({video: constraints, audio: false});
        if (disposed || request !== generation) {
            acquired.getTracks().forEach(track => track.stop());
            return;
        }
        stream = acquired;
        video.srcObject = acquired;
        acquired.getVideoTracks().forEach(track => {
            track.addEventListener('ended', () => {
                if (stream === acquired) release('Camera disconnected or access revoked. Reconnect or allow access, then Start camera.');
            });
        });
        status.textContent = 'Camera active — starting preview.';
        await video.play();
        if (request === generation) {
            refresh();
            const name = acquired.getVideoTracks()[0]?.label || 'Selected camera';
            cameraName.textContent = name;
            info.hidden = false;
            updateSpecs();
            status.textContent = "Camera active. Ready to snap.";
            await listCameras();
        }
    } catch (error) {
        if (request !== generation) return;
        const messages = {
            NotAllowedError: 'Camera permission denied. Allow Camera in Vivaldi site settings and Windows camera privacy settings, then Start camera (reload if required).',
            NotFoundError: 'No camera found. Connect the C920e, then Start camera.',
            NotReadableError: 'Camera could not start. Close other apps using it and check Windows camera access, then Start camera.',
        };
        release(messages[error.name] || 'Camera preview failed. Check the camera connection and browser permissions, then Start camera.');
    }
}
start.addEventListener('click', startCamera);
stop.addEventListener('click', () => release());
const onPageHide = () => release();
window.addEventListener('pagehide', onPageHide);
// Release tracks if Gradio removes this component without navigating away.
const observer = new MutationObserver(() => {
    if (!element.isConnected) {
        disposed = true;
        release();
        window.removeEventListener('pagehide', onPageHide);
        navigator.mediaDevices?.removeEventListener?.('devicechange', listCameras);
        observer.disconnect();
    }
});
observer.observe(document.documentElement, {childList: true, subtree: true});

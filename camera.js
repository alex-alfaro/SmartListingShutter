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
    trigger('click', {frame: canvas.toDataURL('image/png')});
});
let stream = null;
let generation = 0;
let disposed = false;

function release(message = 'Camera off.') {
    generation += 1;
    if (stream) stream.getTracks().forEach(track => track.stop());
    stream = null;
    video.srcObject = null;
    start.disabled = disposed;
    stop.disabled = true;
    snap.disabled = true;
    status.textContent = message;
}

start.addEventListener('click', async () => {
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
        const acquired = await navigator.mediaDevices.getUserMedia({video: true, audio: false});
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
            snap.disabled = false;
            const name = acquired.getVideoTracks()[0]?.label || 'Selected camera';
            status.textContent = `Camera active — ${name}. Ready to snap.`;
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
});
stop.addEventListener('click', () => release());
const onPageHide = () => release();
window.addEventListener('pagehide', onPageHide);
// Release tracks if Gradio removes this component without navigating away.
const observer = new MutationObserver(() => {
    if (!element.isConnected) {
        disposed = true;
        release();
        window.removeEventListener('pagehide', onPageHide);
        observer.disconnect();
    }
});
observer.observe(document.documentElement, {childList: true, subtree: true});

const video = element.querySelector('video');
const status = element.querySelector('[role="status"]');
const snap = element.querySelector('[data-snap]');
snap.addEventListener('click', () => {
    if (snap.disabled || !sourceReady() || video.readyState < 2) return;
    if (!freeze.hidden) {
        freeze.hidden = true;
        return;
    }
    const canvas = document.createElement('canvas');
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    if (canvas.width * canvas.height > 4000000) {
        status.textContent = 'Use a source resolution of at most 4 megapixels.';
        return;
    }
    const timestamp = video.currentTime;
    canvas.getContext('2d').drawImage(video, 0, 0);
    recordShot(canvas.toDataURL('image/png'), timestamp);
});

const clipList = find('[data-clips]');
let active = null;
function sourceReady() {
    return !!active && video.currentSrc === video.src && !video.error &&
        !video.seeking && video.readyState >= 2;
}
function selectClip(file, button) {
    if (active === file || saving || frozen) return;
    const pending = Object.keys(photos).length || category.value || brand.value || size.value || palette().length;
    if (pending && !window.confirm('Discard this unfinished item and switch recordings?')) return;
    resetDraft();
    message.textContent = '';
    clipList.querySelector('[aria-current]')?.removeAttribute('aria-current');
    button.setAttribute('aria-current', 'true');
    active = file;
    video.src = file.url;
    video.muted = true;
    video.load();
    status.textContent = 'Loading recording…';
    video.play().catch(error => {
        if (active === file && error.name === 'NotAllowedError') {
            status.textContent = 'Autoplay blocked by the browser. Press Play to start.';
        }
    });
    refresh();
}
exportButton.onclick = async () => {
    if (exportButton.disabled || !active) return;
    saving = true;
    refresh();
    try {
        const data = captureData();
        const path = await server.save_ground_truth({...data, folder: active.folder, name: active.name, timestamps});
        rememberChoice('brand', data.brand);
        rememberChoice('size', data.size);
        message.textContent = 'Ground truth saved to ' + path + '.';
    } catch {
        message.textContent = 'Ground truth could not be saved. Your captures are ready to retry.';
    } finally {
        saving = false;
        refresh();
    }
};
for (const event of ['loadeddata', 'seeked', 'seeking', 'canplay', 'error']) {
    video.addEventListener(event, () => {
        if (video.error) status.textContent = 'Cannot play this recording. Choose another file or check its codec.';
        else if (sourceReady()) status.textContent = 'Ready to snap. Play or seek to a frame.';
        refresh();
    });
}
async function loadClips() {
    try {
        const response = await fetch('/replay');
        if (!response.ok) throw Error();
        const clips = await response.json();
        if (!element.isConnected) return;
        if (!clips.length) {
            status.textContent = 'No MP4 or MOV recordings found in dataset1/ or videos/.';
            return;
        }
        const buttons = clips.map(file => {
            const button = document.createElement('button');
            button.textContent = file.name;
            button.title = file.folder + '/' + file.name;
            button.onclick = () => selectClip(file, button);
            return button;
        });
        clipList.replaceChildren(...buttons);
        selectClip(clips[0], buttons[0]);
    } catch {
        status.textContent = 'Could not list recordings. Reload to retry.';
    }
}
loadClips();

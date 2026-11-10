const clip = element.querySelector('[data-clip]');
let active = '';
function sourceReady() {
    return !!active && video.currentSrc === video.src && !video.error &&
        !video.seeking && video.readyState >= 2;
}
function selectClip() {
    active = clip.value;
    video.src = active;
    video.load();
    status.textContent = 'Loading recording…';
    refresh();
}
clip.onchange = () => {
    if (clip.value === active) return;
    const pending = Object.keys(photos).length || category.value || colors.value;
    if (saving || frozen || (pending && !window.confirm('Discard this unfinished item and switch recordings?'))) {
        clip.value = active;
        return;
    }
    photos = {};
    category.value = colors.value = '';
    selected = positions[0];
    message.textContent = '';
    selectClip();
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
        clip.replaceChildren(...clips.map(file => new Option(file.name + ' (' + file.folder + ')', file.url)));
        if (!clips.length) {
            status.textContent = 'No MP4 or MOV recordings found in dataset1/ or videos/.';
            return;
        }
        clip.disabled = false;
        selectClip();
    } catch {
        status.textContent = 'Could not list recordings. Reload to retry.';
    }
}
loadClips();

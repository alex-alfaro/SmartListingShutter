const find = selector => element.querySelector(selector);
const slots = [...element.querySelectorAll('[data-position]')];
const positions = slots.map(slot => slot.dataset.position);
const category = find('[data-category]');
const brand = find('[data-brand]');
const size = find('[data-size]');
const patterns = find('[data-patterns]');
const prints = find('[data-prints]');
const metadataStatus = find('[data-metadata-status]');
const metadataRetry = find('[data-metadata-retry]');
const metadataFields = find('[data-metadata-fields]');
const processingIndicator = find('[data-processing-indicator]');
const fields = {category, brand, size, patterns, prints};
let metadata = null;
let edited = new Set();
const colors = [...element.querySelectorAll('[data-colors] input')];
const clipList = find('[data-clips]');
let active = null;
let publicationPending = false;
const confirm = find('[data-confirm]');
const freeze = find('[data-freeze]');
const message = find('[data-message]');
let session = sessionStorage.getItem('sls-session') || crypto.randomUUID();
sessionStorage.setItem('sls-session', session);
let item = crypto.randomUUID();
let draft = null;
let draftPromise = null;
async function ensureDraft() {
    if (!draftPromise) draftPromise = server.create_draft({session, id: item});
    draft = (await draftPromise).draft;
    return draft;
}
async function waitJob(job, valid) {
    while (element.isConnected && valid()) {
        const state = await server.poll_job({session, id: item, draft, job});
        if (state.state === 'complete') return state.result;
        if (state.state === 'failed') throw Object.assign(Error(state.error), {jobFailed: true});
        await new Promise(resolve => setTimeout(resolve, 1000));
    }
    throw Error('Capture changed');
}
function rememberDraft() {
    try { sessionStorage.setItem('sls-draft', JSON.stringify({item, draft, photos, processing, timestamps, metadata, active})); }
    catch { message.textContent = 'Browser storage unavailable. Keep this tab open to finish the item.'; }
}
let selected = positions[0];
// Uploaded captures are retained as versioned files on the server.
let photos = {};
let processing = {};
const retry = find('[data-retry]');
let timestamps = {};
let ready = false;
let saving = false;
let frozen = false;

function palette() {
    const values = colors.map(color => color.value.trim()).filter(Boolean);
    return values.filter((value, index) =>
        values.findIndex(other => other.toLowerCase() === value.toLowerCase()) === index);
}
function refresh() {
    const locked = saving || publicationPending;
    const count = positions.filter(key => processing[key]?.state === 'complete').length;
    for (const slot of slots) {
        const key = slot.dataset.position;
        slot.disabled = locked || frozen;
        slot.setAttribute('aria-pressed', String(key === selected));
        const img = slot.querySelector('img');
        if (photos[key]) img.src = processing[key]?.cutout || photos[key];
        else img.removeAttribute('src');
        img.hidden = !photos[key];
        slot.querySelector('.guide').hidden = !!photos[key];
        slot.title = processing[key]?.state || 'Empty';
        slot.querySelector('[data-processing]').textContent = processing[key]?.state || '';
    }
    find('[data-target]').textContent = selected.toUpperCase();
    find('[data-count]').textContent = count + ' / ' + positions.length + ' cutouts ready';
    retry.hidden = processing[selected]?.state !== 'failed';
    retry.disabled = locked;
    snap.textContent = (photos[selected] ? 'Retake ' : 'Snap ') + selected;
    snap.disabled = !ready || !sourceReady() || locked || frozen;
    metadataFields.hidden = metadata?.state !== 'complete';
    for (const control of Object.values(fields)) control.disabled = locked || metadataFields.hidden;
    for (const color of colors) color.disabled = locked || metadataFields.hidden;
    metadataRetry.hidden = metadata?.state === 'complete';
    metadataRetry.textContent = metadata?.state === 'failed' ? 'Retry metadata' : 'Generate metadata';
    metadataRetry.disabled = locked || count !== positions.length || metadata?.state === 'processing';
    processingIndicator.hidden = !frozen;
    confirm.disabled = !ready || saving || frozen || count !== positions.length || !category.value || !palette().length || metadata?.state !== 'complete';
    confirm.textContent = publicationPending ? 'Retry ground truth' : 'Confirm item';
}
function recordShot(url, timestamp) {
    invalidateMetadata();
    const position = selected;
    const previous = processing[position]?.capture || null;
    processing[position] = {capture: crypto.randomUUID().replaceAll('-', ''), previous};
    photos[selected] = url;
    if (clipList) timestamps[selected] = timestamp;
    frozen = true;
    freeze.src = url;
    freeze.hidden = false;
    message.textContent = 'Captured ' + selected + '.';
    refresh();
    processPhoto(position);

}
async function processPhoto(position) {
    if (processing[position]?.state === 'processing') return;
    frozen = true;
    const shot = {...processing[position], state: 'processing'};
    processing[position] = shot;
    message.textContent = 'Processing ' + position + '…';
    refresh();
    try {
        await ensureDraft();
        if (!shot.job) {
            const submitted = await server.start_capture({session, id: item, draft, position,
                capture: shot.capture, previous: shot.previous, photo: photos[position]});
            shot.job = submitted.job;
            photos[position] = submitted.raw;
            rememberDraft();
        }
        const result = await waitJob(shot.job, () => processing[position] === shot);
        if (!element.isConnected || processing[position] !== shot) return;
        if (!result?.cutout || !result?.capture) throw Error('Incomplete processing response');
        Object.assign(shot, result, {state: 'complete'});
        photos[position] = result.cutout;
        rememberDraft();
        message.textContent = position + ' cutout ready.';
        if (selected === position) freeze.src = result.cutout;
    } catch (error) {
        if (!element.isConnected || processing[position] !== shot) return;
        if (error.jobFailed) delete shot.job;
        shot.state = 'failed';
        message.textContent = error.jobFailed ? error.message : 'Could not process ' + position + '. Select it to retry processing or retake.';
    }
    frozen = false;
    refresh();
}
retry.onclick = () => {
    if (!retry.disabled && processing[selected]?.state === 'failed') processPhoto(selected);
};
for (const slot of slots) slot.onclick = () => {
    if (slot.disabled) return;
    selected = slot.dataset.position;
    freeze.hidden = !photos[selected];
    freeze.src = processing[selected]?.cutout || photos[selected] || '';
    refresh();
};
for (const [field, control] of Object.entries(fields)) {
    control.oninput = control.onchange = () => {edited.add(field); refresh();};
}
for (const color of colors) color.oninput = color.onchange = () => {edited.add('colors'); refresh();};

function listValues(value) {
    return [...new Set(value.split(',').map(part => part.trim()).filter(Boolean))];
}
function invalidateMetadata() {
    metadata = null;
    for (const [field, control] of Object.entries(fields)) if (!edited.has(field)) control.value = '';
    if (!edited.has('colors')) for (const color of colors) color.value = '';
    metadataStatus.textContent = 'Generate metadata after reviewing all three cutouts.';
    find('[data-ocr]').textContent = '';
}
async function suggestMetadata() {
    if (metadataRetry.disabled) return;
    const request = {state: 'processing'};
    metadata = request;
    metadataStatus.textContent = 'Extracting metadata from the reviewed cutouts…';
    refresh();
    try {
        const submitted = await server.start_metadata(captureData());
        request.job = submitted.job;
        rememberDraft();
        const result = await waitJob(request.job, () => metadata === request);
        if (!element.isConnected || metadata !== request) return;
        if (!result?.suggestion?.fields) throw Error('Incomplete metadata response');
        Object.assign(request, result, {state: 'complete'});
        rememberDraft();
        for (const [field, value] of Object.entries(result.suggestion.fields)) {
            if (edited.has(field) || value == null) continue;
            if (field === 'colors') colors.forEach((control, index) => {control.value = value[index] || '';});
            else if (fields[field]) fields[field].value = Array.isArray(value) ? value.join(', ') : value;
        }
        const missing = result.suggestion.missing || [];
        metadataStatus.textContent = 'Review all suggestions. Confidence is unavailable.' +
            (missing.length ? ' Missing or unknown: ' + missing.join(', ') + '.' : '');
        find('[data-ocr]').textContent = 'Label size OCR: ' + (result.suggestion.ocr_text || '(unreadable)');
    } catch (error) {
        if (!element.isConnected || metadata !== request) return;
        request.state = 'failed';
        metadataStatus.textContent = error.jobFailed ? error.message : 'Metadata extraction failed or disconnected. Retry to reconnect or run again.';
    }
    refresh();
}
metadataRetry.onclick = () => {if (!metadataRetry.disabled) suggestMetadata();};

function renderGallery(items) {
    const gallery = find('[data-gallery]');
    gallery.replaceChildren();
    if (!items.length) gallery.textContent = 'Confirmed items will appear here.';
    for (const row of items) {
        const card = document.createElement('article');
        const title = document.createElement('strong');
        title.textContent = 'Item ' + row.number;
        const grid = document.createElement('div');
        grid.className = 'photos';
        for (const key of positions) {
            if (!row.photos[key]) continue;
            const img = document.createElement('img');
            img.src = row.photos[key];
            img.alt = key + ' of item ' + row.number;
            img.loading = 'lazy';
            grid.append(img);
        }
        const pills = document.createElement('div');
        pills.className = 'pills';
        const sizes = Array.isArray(row.size) ? row.size : [row.size];
        for (const value of [row.category, row.brand, ...sizes, ...row.colors, ...(row.patterns || []), ...(row.prints || [])].filter(Boolean)) {
            const pill = document.createElement('span');
            pill.textContent = value;
            pills.append(pill);
        }
        grid.append(pills);
        card.append(title, grid);
        gallery.append(card);
    }
}
async function loadItem() {
    const saved = sessionStorage.getItem('sls-draft');
    let restored = null;
    try { restored = saved ? JSON.parse(saved) : null; } catch {}
    if (restored) item = restored.item;
    ready = false;
    refresh();
    try {
        const result = await server.open_item({session, id: item});
        find('[data-number]').textContent = result.number;
        find('[data-session]').textContent = 'Session ' + result.session;
        renderGallery(result.gallery);
        for (const [field, value] of result.choices) rememberChoice(field, value);
        if (clipList && !active) await loadClips(result.version);
        ready = true;
        if (restored) {
            try {
                item = restored.item;
                draft = restored.draft;
                draftPromise = Promise.resolve({draft});
                photos = restored.photos;
                processing = restored.processing;
                timestamps = restored.timestamps;
                if (clipList && restored.active) {
                    active = restored.active;
                    video.src = active.url;
                    video.load();
                }
                for (const key of positions) {
                    if (processing[key]?.state === 'processing') {
                        processing[key].state = 'reconnecting';
                        processPhoto(key);
                    }
                }
                // Reuse the stored metadata job through the same deduplicated request.
                refresh();
                if (restored.metadata) suggestMetadata();
            } catch { message.textContent = 'Could not restore the draft. Capture a new item.'; }
        }
    } catch {
        message.textContent = 'Could not open the item. Reload to reconnect.';
    }
    refresh();
}
function rememberChoice(field, value) {
    const list = {brand: brand.list, size: size.list, color: colors[0].list}[field];
    if (value && ![...list.options].some(option => option.value.toLowerCase() === value.toLowerCase())) {
        list.append(new Option(value));
    }
}
function resetDraft() {
    draft = null;
    draftPromise = null;
    sessionStorage.setItem('sls-draft', '');
    edited = new Set();
    invalidateMetadata();
    selected = positions[0];
    photos = {};
    processing = {};
    frozen = false;
    freeze.hidden = true;
    timestamps = {};
    brand.value = size.value = category.value = '';
    for (const color of colors) color.value = '';
}
function captureData() {
    const captures = Object.fromEntries(positions.map(key => [key, processing[key]?.capture]));
    return {id: item, session, draft, captures, metadata_job: metadata?.job, category: category.value, colors: palette(),
        brand: brand.value.trim(), size: listValues(size.value).length ? listValues(size.value) : ['unknown'],
        patterns: listValues(patterns.value), prints: listValues(prints.value),
        suggestion: metadata?.suggestion || null, metadata_receipt: metadata?.receipt};
}
confirm.onclick = async () => {
    if (confirm.disabled) return;
    saving = true;
    refresh();
    try {
        const data = captureData();
        if (active) Object.assign(data, {folder: active.folder, name: active.name, timestamps});
        const result = await server.confirm_item(data);
        if (result?.ground_truth_pending) {
            publicationPending = true;
            saving = false;
            message.textContent = 'Item saved. Retry ground truth once the dataset is writable.';
            refresh();
            return;
        }
        publicationPending = false;
        if (active && clipList.querySelector('[aria-current]')) markAnnotated(clipList.querySelector('[aria-current]'));
    } catch {
        message.textContent = 'Confirmation failed. Your photos are ready to retry.';
        saving = false;
        refresh();
        return;
    }
    message.textContent = 'Item ' + find('[data-number]').textContent + ' confirmed.';
    item = crypto.randomUUID();
    resetDraft();
    saving = false;
    find('[data-number]').textContent = '…';
    await loadItem();
};

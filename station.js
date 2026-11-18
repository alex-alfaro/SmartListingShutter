const find = selector => element.querySelector(selector);
const slots = [...element.querySelectorAll('[data-position]')];
const positions = slots.map(slot => slot.dataset.position);
const category = find('[data-category]');
const brand = find('[data-brand]');
const size = find('[data-size]');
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
let selected = positions[0];
// Pending frames stay in the tab until the operator saves them.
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
    category.disabled = brand.disabled = size.disabled = locked;
    for (const color of colors) color.disabled = locked;
    confirm.disabled = !ready || saving || frozen || count !== positions.length || !category.value;
    confirm.textContent = publicationPending ? 'Retry ground truth' : 'Confirm item';
}
function recordShot(url, timestamp) {
    const position = selected;
    delete processing[position];
    photos[selected] = url;
    if (clipList) timestamps[selected] = timestamp;
    frozen = true;
    freeze.src = url;
    freeze.hidden = false;
    message.textContent = 'Captured ' + selected + '.';
    refresh();
    processPhoto(position);
    setTimeout(() => {
        if (!element.isConnected) return;
        freeze.hidden = true;
        freeze.removeAttribute('src');
        frozen = false;
        selected = positions.find(key => !photos[key]) || selected;
        refresh();
    }, 1000);
}
async function processPhoto(position) {
    if (processing[position]?.state === 'processing') return;
    const shot = {state: 'processing'};
    processing[position] = shot;
    message.textContent = 'Processing ' + position + '…';
    refresh();
    try {
        const result = await server.process_shot({session, id: item, position, photo: photos[position]});
        if (!element.isConnected || processing[position] !== shot) return;
        if (!result?.cutout || !result?.receipt) throw Error('Incomplete processing response');
        Object.assign(shot, result, {state: 'complete'});
        message.textContent = position + ' cutout ready.';
    } catch {
        if (!element.isConnected || processing[position] !== shot) return;
        shot.state = 'failed';
        message.textContent = 'Could not process ' + position + '. Select it to retry processing or retake.';
    }
    refresh();
}
retry.onclick = () => {
    if (!retry.disabled && processing[selected]?.state === 'failed') processPhoto(selected);
};
for (const slot of slots) slot.onclick = () => {
    selected = slot.dataset.position;
    refresh();
};
category.onchange = refresh;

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
        for (const value of [row.category, row.brand, row.size, ...row.colors].filter(Boolean)) {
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
    selected = positions[0];
    photos = {};
    processing = {};
    timestamps = {};
    brand.value = size.value = category.value = '';
    for (const color of colors) color.value = '';
}
function captureData() {
    const receipts = Object.fromEntries(positions.map(key => [key, processing[key]?.receipt]));
    const cutouts = Object.fromEntries(positions.map(key => [key, processing[key]?.cutout]));
    return {id: item, session, photos, cutouts, receipts, category: category.value, colors: palette(),
        brand: brand.value.trim(), size: size.value.trim()};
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
        if (active) markAnnotated(clipList.querySelector('[aria-current]'));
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

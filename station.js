const find = selector => element.querySelector(selector);
const slots = [...element.querySelectorAll('[data-position]')];
const positions = slots.map(slot => slot.dataset.position);
const category = find('[data-category]');
const brand = find('[data-brand]');
const size = find('[data-size]');
const colors = [...element.querySelectorAll('[data-colors] input')];
const exportButton = find('[data-export]');
const confirm = find('[data-confirm]');
const freeze = find('[data-freeze]');
const message = find('[data-message]');
let session = sessionStorage.getItem('sls-session') || crypto.randomUUID();
sessionStorage.setItem('sls-session', session);
let item = crypto.randomUUID();
let selected = positions[0];
// Pending frames stay in the tab until the operator saves them.
let photos = {};
let timestamps = {};
let ready = false;
let saving = false;
let frozen = false;

function palette() {
    return colors.filter(color => color.checked).map(color => color.value);
}
function refresh() {
    const count = Object.keys(photos).length;
    for (const slot of slots) {
        const key = slot.dataset.position;
        slot.disabled = saving || frozen;
        slot.setAttribute('aria-pressed', String(key === selected));
        const img = slot.querySelector('img');
        if (photos[key]) img.src = photos[key];
        else img.removeAttribute('src');
        img.hidden = !photos[key];
        slot.querySelector('.guide').hidden = !!photos[key];
    }
    find('[data-target]').textContent = selected.toUpperCase();
    find('[data-count]').textContent = count + ' / ' + positions.length + ' photos';
    snap.textContent = (photos[selected] ? 'Retake ' : 'Snap ') + selected;
    snap.disabled = !ready || !sourceReady() || saving || frozen;
    category.disabled = brand.disabled = size.disabled = saving;
    const fullPalette = palette().length >= 2;
    for (const color of colors) color.disabled = saving || (fullPalette && !color.checked);
    confirm.disabled = !ready || saving || frozen || count !== positions.length || !category.value;
    if (exportButton) exportButton.disabled = confirm.disabled;
}
function recordShot(url, timestamp) {
    photos[selected] = url;
    if (exportButton) timestamps[selected] = timestamp;
    frozen = true;
    freeze.src = url;
    freeze.hidden = false;
    message.textContent = 'Captured ' + selected + '.';
    refresh();
    setTimeout(() => {
        if (!element.isConnected) return;
        freeze.hidden = true;
        freeze.removeAttribute('src');
        frozen = false;
        selected = positions.find(key => !photos[key]) || selected;
        refresh();
    }, 1000);
}
for (const slot of slots) slot.onclick = () => {
    selected = slot.dataset.position;
    refresh();
};
category.onchange = refresh;
find('[data-colors]').onchange = refresh;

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
        ready = true;
    } catch {
        message.textContent = 'Could not open the item. Reload to reconnect.';
    }
    refresh();
}
function rememberChoice(field, value) {
    const list = field === 'brand' ? brand.list : size.list;
    if (value && ![...list.options].some(option => option.value.toLowerCase() === value.toLowerCase())) {
        list.append(new Option(value));
    }
}
function resetDraft() {
    selected = positions[0];
    photos = {};
    timestamps = {};
    brand.value = size.value = category.value = '';
    for (const color of colors) color.checked = false;
}
function captureData() {
    return {id: item, session, photos, category: category.value, colors: palette(),
        brand: brand.value.trim(), size: size.value.trim()};
}
confirm.onclick = async () => {
    if (confirm.disabled) return;
    saving = true;
    refresh();
    try {
        await server.confirm_item(captureData());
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

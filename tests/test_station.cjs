const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function setup(replay = false) {
    const node = () => ({value: '', disabled: false, hidden: false, textContent: '',
        children: [], setAttribute() {}, removeAttribute() {}, replaceChildren(...values) {this.children = values;}, append(...values) {this.children.push(...values);}});
    const controls = {};
    const slots = ['front', 'label', 'back'].map(position => {
        const image = node(), guide = node();
        return {...node(), dataset: {position}, querySelector: name => name === 'img' ? image : guide};
    });
    const find = name => controls[name] ||= node();
    const colors = [node(), node()];
    const timers = [], requests = [], saved = [], metadataRequests = [];
    const context = {
        element: {isConnected: true, querySelector: name => name === '[data-clips]' && !replay ? null : find(name),
            querySelectorAll: name => name === '[data-position]' ? slots : colors},
        sessionStorage: {getItem: () => 'session', setItem() {}},
        crypto: {randomUUID: () => 'item'},
        snap: find('[data-snap]'), sourceReady: () => true,
        setTimeout: callback => timers.push(callback),
        server: {create_draft: async () => ({draft: 'draft'}),
            start_capture: async data => {
                const job = 'capture-' + requests.length;
                const pending = {};
                pending.promise = new Promise(resolve => {
                    pending.resolve = result => resolve({state: 'complete', result: {...result, capture: data.capture}});
                    pending.reject = () => resolve({state: 'failed', error: 'GPU'});
                });
                requests.push({...pending, data, job});
                return {job, raw: data.photo};
            },
            start_metadata: async data => {
                const job = 'metadata-' + metadataRequests.length;
                const pending = {};
                pending.promise = new Promise(resolve => {
                    pending.resolve = result => resolve({state: 'complete', result});
                    pending.reject = () => resolve({state: 'failed', error: 'CUDA'});
                });
                metadataRequests.push({...pending, data, job});
                return {job};
            },
            poll_job: async data => [...requests, ...metadataRequests].find(request => request.job === data.job).promise,
            confirm_item: async data => {saved.push(data); throw Error('test save');}},
        document: {createElement: node}, Option: class {},
        window: {confirm: () => true}, status: node(),
        video: {readyState: 4, currentSrc: 'clip', src: 'clip', load() {}, play: async () => {}, addEventListener() {}},
    };
    vm.createContext(context);
    vm.runInContext(fs.readFileSync('sls/web/station.js', 'utf8') + (replay ? '\n' + fs.readFileSync('sls/web/replay.js', 'utf8') : '') + `
        ready = true;
        category.value = 'dress';
        edited.add('category');
        colors[0].value = 'red';
        edited.add('colors');
        globalThis.api = {recordShot, resetDraft, refresh, processPhoto, captureData, renderGallery,
            select: key => {selected = key; refresh();},
            states: () => processing, setCategory: value => {category.value = value; refresh();}};
    `, context);
    if (replay) {
        find('[data-clips]').querySelector = () => null;
        vm.runInContext("selectClip({url: 'clip', name: 'one.mov', folder: 'dataset1'}, {setAttribute() {}}); category.value = 'dress';", context);
    }
    vm.runInContext("category.value = 'dress'; edited.add('category'); colors[0].value = 'red'; edited.add('colors');", context);
    return {api: context.api, controls, requests, saved, context, timers, metadataRequests,
        thaw() {timers.splice(0).forEach(callback => callback());}};
}
const settle = () => new Promise(resolve => setImmediate(resolve));

test('disconnected capture polling reconnects without another upload', async () => {
    const ui = setup();
    const poll = ui.context.server.poll_job;
    ui.context.server.poll_job = async () => {throw Error('connection lost');};
    ui.api.recordShot('raw', 1);
    await settle();
    assert.equal(ui.api.states().front.state, 'failed');
    assert.equal(ui.requests.length, 1);
    ui.context.server.poll_job = poll;
    ui.controls['[data-retry]'].onclick();
    await settle();
    ui.requests[0].resolve({cutout: 'ready'});
    await settle();
    assert.equal(ui.requests.length, 1);
    assert.equal(ui.api.states().front.state, 'complete');
});

for (const replay of [false, true]) test(`front to label to back processing (${replay ? 'replay' : 'live'})`, async () => {
    const ui = setup(replay);
    for (const position of ['front', 'label', 'back']) {
        ui.api.select(position);
        ui.api.recordShot('raw-' + position, 12);
        assert.equal(ui.controls['[data-confirm]'].disabled, true);
        ui.thaw();
        await settle();
        const request = ui.requests.at(-1);
        assert.equal(request.data.position, position);
        request.resolve({cutout: 'cutout-' + position, receipt: 'receipt-' + position});
        await settle();
    }
    assert.equal(ui.controls['[data-confirm]'].disabled, true);
    ui.controls['[data-metadata-retry]'].onclick();
    await settle();
    ui.metadataRequests[0].resolve({suggestion: {fields: {category: 'top', colors: ['blue']}, missing: []}, receipt: 'metadata-proof'});
    await settle();
    assert.equal(ui.controls['[data-confirm]'].disabled, false);
    ui.api.setCategory('top');
    assert.equal(ui.requests.length, 3);
    const data = ui.api.captureData();
    assert.equal(data.photos, undefined);
    assert.equal(data.cutouts, undefined);
    assert.equal(data.captures.label, ui.requests[1].data.capture);
});

test('retake and recording reset discard stale responses', async () => {
    const ui = setup(true);
    ui.api.recordShot('old', 1); ui.thaw();
    await settle();
    ui.api.select('front');
    ui.api.recordShot('new', 2); ui.thaw();
    await settle();
    ui.requests[0].resolve({cutout: 'old-cutout', receipt: 'old'});
    await settle();
    assert.equal(ui.api.states().front.state, 'processing');
    ui.requests[1].resolve({cutout: 'new-cutout', receipt: 'new'});
    await settle();
    assert.equal(ui.api.states().front.cutout, 'new-cutout');
    ui.api.recordShot('label', 3); ui.thaw();
    await settle();
    ui.api.resetDraft();
    vm.runInContext("selectClip({url: 'other', name: 'two.mov', folder: 'dataset1'}, {setAttribute() {}});", ui.context);
    ui.requests[2].resolve({cutout: 'stale', receipt: 'stale'});
    await settle();
    assert.equal(Object.keys(ui.api.states()).length, 0);
});

test('retry reuses frozen raw pixels and duplicate requests are prevented', async () => {
    const ui = setup();
    ui.api.recordShot('raw', 1);
    ui.api.processPhoto('front');
    await settle();
    assert.equal(ui.requests.length, 1);
    ui.thaw();
    await settle();
    ui.requests[0].reject(Error('GPU'));
    await settle();
    assert.equal(ui.api.states().front.state, 'failed');
    ui.api.select('front');
    ui.controls['[data-retry]'].onclick();
    await settle();
    assert.equal(ui.requests[1].data.photo, 'raw');
    ui.requests[1].resolve({cutout: 'done', receipt: 'proof'});
    await settle();
    assert.equal(ui.api.states().front.state, 'complete');
});


test('gallery renders saved front first with matching secondary views and legacy front', () => {
    const ui = setup();
    const row = {number: 12, category: 'dress', colors: [], photos: {back: 'saved-back', label: 'saved-label', front: 'saved-front'}};
    ui.api.renderGallery([row]);
    let card = ui.controls['[data-gallery]'].children[0];
    assert.deepEqual(Array.from(card.children[1].children).slice(0, 3).map(image => image.src), ['saved-front', 'saved-label', 'saved-back']);
    ui.api.renderGallery([{...row, photos: {front: 'legacy-front'}}]);
    card = ui.controls['[data-gallery]'].children[0];
    assert.equal(card.children[1].children[0].src, 'legacy-front');
    assert.equal(card.children[1].children.length, 2);
});

async function finishCutouts(ui) {
    for (const position of ['front', 'label', 'back']) {
        ui.api.select(position);
        ui.api.recordShot('raw-' + position, 1);
        ui.thaw();
        await settle();
        ui.requests.at(-1).resolve({cutout: 'cutout-' + position, receipt: 'proof-' + position});
        await settle();
    }
}
const metadataResult = () => ({suggestion: {fields: {category: 'top', colors: ['blue'], brand: 'Model brand',
    size: ['98/104'], patterns: ['zebra'], prints: ['Paw Patrol', 'Chase']}, missing: [], ocr_text: '98 / 104'}, receipt: 'proof'});

test('metadata preserves edits during inference and records arrays and original suggestions', async () => {
    const ui = setup();
    await finishCutouts(ui);
    ui.controls['[data-brand]'].value = 'Worker brand';
    ui.controls['[data-brand]'].oninput();
    ui.controls['[data-metadata-retry]'].onclick();
    await settle();
    ui.metadataRequests[0].resolve(metadataResult());
    await settle();
    const data = ui.api.captureData();
    assert.equal(data.brand, 'Worker brand');
    assert.equal(data.category, 'dress');
    assert.equal(data.suggestion.fields.brand, 'Model brand');
    assert.deepEqual(Array.from(data.size), ['98/104']);
    assert.deepEqual(Array.from(data.patterns), ['zebra']);
    assert.deepEqual(Array.from(data.prints), ['Paw Patrol', 'Chase']);
    assert.equal(ui.requests.length, 3);
    assert.match(ui.controls['[data-ocr]'].textContent, /98 \/ 104/);
});

for (const reset of ['retake', 'recording', 'new item']) test(`metadata discards stale response after ${reset}`, async () => {
    const ui = setup(true);
    await finishCutouts(ui);
    ui.controls['[data-metadata-retry]'].onclick();
    await settle();
    if (reset === 'retake') {
        ui.api.select('front');
        ui.api.recordShot('retake', 2);
        ui.thaw();
        await settle();
    } else if (reset === 'recording') {
        ui.api.resetDraft();
    vm.runInContext("selectClip({url: 'other', name: 'two.mov', folder: 'dataset1'}, {setAttribute() {}});", ui.context);
    } else ui.api.resetDraft();
    ui.controls['[data-metadata-retry]'].onclick();
    await settle();
    ui.metadataRequests[0].resolve(metadataResult());
    await settle();
    assert.equal(ui.api.captureData().suggestion, null);
    assert.equal(ui.controls['[data-brand]'].value, '');
});

test('retakes clear automatic fields while retaining worker corrections', async () => {
    const ui = setup();
    await finishCutouts(ui);
    ui.controls['[data-metadata-retry]'].onclick();
    await settle();
    ui.metadataRequests[0].resolve(metadataResult());
    await settle();
    ui.controls['[data-prints]'].value = 'Chase';
    ui.controls['[data-prints]'].oninput();
    ui.api.select('label'); ui.api.recordShot('retake', 2); ui.thaw();
    await settle();
    assert.equal(ui.controls['[data-brand]'].value, '');
    assert.equal(ui.controls['[data-prints]'].value, 'Chase');
    assert.equal(ui.api.captureData().suggestion, null);
    ui.requests.at(-1).resolve({cutout: 'new-label', receipt: 'new-proof'});
    await settle();
    ui.controls['[data-metadata-retry]'].onclick();
    await settle();
    assert.equal(ui.metadataRequests.length, 2);
    ui.metadataRequests[1].resolve(metadataResult());
    await settle();
    assert.equal(ui.controls['[data-prints]'].value, 'Chase');
});

test('metadata failure keeps corrections hidden and retry reuses all cutouts', async () => {
    const ui = setup();
    await finishCutouts(ui);
    ui.controls['[data-metadata-retry]'].onclick();
    await settle();
    ui.metadataRequests[0].reject(Error('CUDA'));
    await settle();
    assert.equal(ui.controls['[data-metadata-retry]'].hidden, false);
    assert.equal(ui.controls['[data-confirm]'].disabled, true);
    assert.equal(ui.controls['[data-metadata-fields]'].hidden, true);
    ui.controls['[data-metadata-retry]'].onclick();
    await settle();
    ui.controls['[data-metadata-retry]'].onclick();
    await settle();
    ui.controls['[data-metadata-retry]'].onclick();
    await settle();
    assert.equal(ui.metadataRequests.length, 2);
    assert.equal(ui.requests.length, 3);
    ui.metadataRequests[1].resolve(metadataResult());
    await settle();
    assert.equal(ui.controls['[data-metadata-retry]'].hidden, true);
});

 test('cutout stays visible and metadata requires an explicit action', async () => {
    const ui = setup();
    ui.api.refresh();
    assert.equal(ui.controls['[data-metadata-fields]'].hidden, true);
    assert.equal(ui.controls['[data-brand]'].disabled, true);
    await finishCutouts(ui);
    assert.equal(ui.metadataRequests.length, 0);
    assert.equal(ui.controls['[data-freeze]'].hidden, false);
    assert.equal(ui.controls['[data-freeze]'].src, 'cutout-back');
    ui.controls['[data-metadata-retry]'].onclick();
    await settle();
    ui.metadataRequests[0].resolve(metadataResult());
    await settle();
    assert.equal(ui.controls['[data-metadata-fields]'].hidden, false);
    assert.equal(ui.controls['[data-brand]'].disabled, false);
});

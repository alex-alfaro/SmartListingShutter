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
    const timers = [], requests = [], saved = [];
    const context = {
        element: {isConnected: true, querySelector: name => name === '[data-clips]' && !replay ? null : find(name),
            querySelectorAll: name => name === '[data-position]' ? slots : colors},
        sessionStorage: {getItem: () => 'session', setItem() {}},
        crypto: {randomUUID: () => 'item'},
        snap: find('[data-snap]'), sourceReady: () => true,
        setTimeout: callback => timers.push(callback),
        server: {process_shot: data => new Promise((resolve, reject) => requests.push({data, resolve, reject})),
            confirm_item: async data => {saved.push(data); throw Error('test save');}},
        document: {createElement: node}, Option: class {},
        window: {confirm: () => true}, status: node(),
        video: {readyState: 4, currentSrc: 'clip', src: 'clip', load() {}, play: async () => {}, addEventListener() {}},
    };
    vm.createContext(context);
    vm.runInContext(fs.readFileSync('station.js', 'utf8') + (replay ? '\n' + fs.readFileSync('replay.js', 'utf8') : '') + `
        ready = true;
        category.value = 'dress';
        globalThis.api = {recordShot, resetDraft, refresh, processPhoto, captureData, renderGallery,
            select: key => {selected = key; refresh();},
            states: () => processing, setCategory: value => {category.value = value; refresh();}};
    `, context);
    if (replay) {
        find('[data-clips]').querySelector = () => null;
        vm.runInContext("selectClip({url: 'clip', name: 'one.mov', folder: 'dataset1'}, {setAttribute() {}}); category.value = 'dress';", context);
    }
    return {api: context.api, controls, requests, saved, context, timers,
        thaw() {timers.splice(0).forEach(callback => callback());}};
}
const settle = () => new Promise(resolve => setImmediate(resolve));

for (const replay of [false, true]) test(`front to label to back processing (${replay ? 'replay' : 'live'})`, async () => {
    const ui = setup(replay);
    for (const position of ['front', 'label', 'back']) {
        ui.api.recordShot('raw-' + position, 12);
        assert.equal(ui.controls['[data-confirm]'].disabled, true);
        ui.thaw();
        const request = ui.requests.at(-1);
        assert.equal(request.data.position, position);
        request.resolve({cutout: 'cutout-' + position, receipt: 'receipt-' + position});
        await settle();
    }
    assert.equal(ui.controls['[data-confirm]'].disabled, false);
    ui.api.setCategory('top');
    assert.equal(ui.requests.length, 3);
    const data = ui.api.captureData();
    assert.equal(data.photos.label, 'raw-label');
    assert.equal(data.cutouts.label, 'cutout-label');
    assert.equal(data.receipts.label, 'receipt-label');
});

test('retake and recording reset discard stale responses', async () => {
    const ui = setup(true);
    ui.api.recordShot('old', 1); ui.thaw();
    ui.api.select('front');
    ui.api.recordShot('new', 2); ui.thaw();
    ui.requests[0].resolve({cutout: 'old-cutout', receipt: 'old'});
    await settle();
    assert.equal(ui.api.states().front.state, 'processing');
    ui.requests[1].resolve({cutout: 'new-cutout', receipt: 'new'});
    await settle();
    assert.equal(ui.api.states().front.cutout, 'new-cutout');
    ui.api.recordShot('label', 3); ui.thaw();
    vm.runInContext("selectClip({url: 'other', name: 'two.mov', folder: 'dataset1'}, {setAttribute() {}});", ui.context);
    ui.requests[2].resolve({cutout: 'stale', receipt: 'stale'});
    await settle();
    assert.equal(Object.keys(ui.api.states()).length, 0);
});

test('retry reuses frozen raw pixels and duplicate requests are prevented', async () => {
    const ui = setup();
    ui.api.recordShot('raw', 1);
    ui.api.processPhoto('front');
    assert.equal(ui.requests.length, 1);
    ui.thaw();
    ui.requests[0].reject(Error('GPU'));
    await settle();
    assert.equal(ui.api.states().front.state, 'failed');
    ui.api.select('front');
    ui.controls['[data-retry]'].onclick();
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

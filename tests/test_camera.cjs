const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const code = ['snap.js', 'camera.js'].map(file =>
    fs.readFileSync(require('node:path').join(__dirname, '..', 'sls', 'web', file), 'utf8')).join('\n');


function setup(getUserMedia, play = async () => {}, enumerateDevices) {
    const control = () => ({disabled: false, listeners: {}, addEventListener(n, f) {this.listeners[n] = f;}});
    const start = {...control(), click() {}}, stop = control(), status = {}, video = {play};
    const snap = control();
    const info = control(), name = control(), specs = {};
    const select = {...control(), replaceChildren(...options) {this.options = options;}};
    const picker = {};
    const elements = {'[data-camera-picker]': picker, '[data-camera-select]': select, '[data-camera-info]': info, '[data-camera-name]': name, '[data-camera-specs]': specs, '[data-snap]': snap, 'video': video, '[role="status"]': status, '[data-start]': start, '[data-stop]': stop};
    const element = {isConnected: true, querySelector: s => elements[s]};
    const window = {...control(), removeEventListener(n) {delete this.listeners[n];}};
    let removal;
    vm.runInNewContext(code, {freeze: {hidden: true}, element, window, navigator: {mediaDevices: {getUserMedia, enumerateDevices}},
        Option: class {constructor(label, value) {this.label = label; this.value = value;}},
        refresh: () => {snap.disabled = false;}, recordShot: frame => {status.frame = frame;},
        document: {documentElement: {}, createElement: () => {
            let pixel;
            return {getContext: () => ({drawImage: v => {pixel = v.pixel;}}), toDataURL: () => pixel};
        }}, MutationObserver: class {
            constructor(fn) {removal = fn;} observe() {} disconnect() {}
        }});
    return {select, picker, info, name, specs, snap, start, stop, status, video, element, window, remove: () => removal()};
}
function camera() {
    const track = {label: 'Logitech C920e', stops: 0, stop() {this.stops++;},
        addEventListener(n, f) {this[n] = f;}};
    return {track, getTracks: () => [track], getVideoTracks: () => [track]};
}
test('preview starts without audio, repeated Start is ignored, Stop releases and restart works', async () => {
    const media = camera(); let calls = 0;
    const ui = setup(async constraints => {
        assert.equal(constraints.audio, false); assert.equal(constraints.video.width.ideal, 2560);
        assert.equal(constraints.video.height.ideal, 1440);
        calls++; return media;
    });
    await ui.start.listeners.click();
    assert.equal(ui.name.textContent, "Logitech C920e");
    media.track.getSettings = () => ({width: 1280});
    media.track.getCapabilities = () => ({frameRate: {max: 60}});
    ui.info.listeners.mouseenter();
    assert.match(ui.specs.textContent, /width: 1280/);
    assert.match(ui.specs.textContent, /frame rate: .*60/);
    assert.equal(ui.video.srcObject, media);
    await ui.start.listeners.click(); assert.equal(calls, 1);
    ui.stop.listeners.click();
    assert.equal(ui.info.hidden, true);
    assert.equal(media.track.stops, 1); assert.equal(ui.video.srcObject, null);
    assert.equal(ui.start.disabled, false);
    await ui.start.listeners.click(); assert.equal(calls, 2);
});
test('permission denial is actionable and can recover', async () => {
    let denied = true;
    const ui = setup(async () => {if (denied) throw {name: 'NotAllowedError'}; return camera();});
    await ui.start.listeners.click();
    assert.match(ui.status.textContent, /permission denied.*Vivaldi/);
    assert.equal(ui.start.disabled, false);
    denied = false; await ui.start.listeners.click();
    assert.match(ui.status.textContent, /Camera active/);
});
test('Stop invalidates late permission grants without interrupting a newer stream', async () => {
    let resolve; const old = camera(), current = camera(); let calls = 0;
    const ui = setup(() => ++calls === 1 ? new Promise(r => resolve = r) : Promise.resolve(current));
    const pending = ui.start.listeners.click(); ui.stop.listeners.click();
    await ui.start.listeners.click(); resolve(old); await pending;
    assert.equal(old.track.stops, 1); assert.equal(current.track.stops, 0);
    assert.equal(ui.video.srcObject, current);
});
test('device loss, navigation, component removal, and playback failure release camera', async () => {
    for (const event of ['ended', 'pagehide', 'remove', 'playback']) {
        const media = camera();
        const ui = setup(async () => media, async () => {if (event === 'playback') throw Error();});
        await ui.start.listeners.click();
        if (event === 'ended') media.track.ended();
        if (event === 'pagehide') ui.window.listeners.pagehide();
        if (event === 'remove') {ui.element.isConnected = false; ui.remove();}
        assert.equal(media.track.stops, 1); assert.equal(ui.video.srcObject, null);
    }
});
test('unavailable camera API, missing device, and busy camera allow retry', async () => {
    for (const name of ['NotFoundError', 'NotReadableError', null]) {
        const ui = setup(name ? async () => {throw {name};} : undefined);
        await ui.start.listeners.click();
        assert.match(ui.status.textContent, /Start camera/);
        assert.equal(ui.start.disabled, false);
    }
});

test('Snap freezes the displayed frame before the garment moves', async () => {
    const ui = setup(async () => camera());
    await ui.start.listeners.click();
    Object.assign(ui.video, {readyState: 4, videoWidth: 10, videoHeight: 10, pixel: 'left'});
    ui.snap.listeners.click();
    ui.video.pixel = 'right';
    assert.equal(ui.status.frame, 'left');
});

test('selecting a second camera releases the first and requests the chosen device', async () => {
    const first = camera(), second = camera();
    first.track.getSettings = () => ({deviceId: 'front'});
    second.track.getSettings = () => ({deviceId: 'detail'});
    const ui = setup(async ({video}) => !video.deviceId ? first :
        (assert.equal(video.deviceId.exact, 'detail'), second), undefined,
        async () => ['front', 'detail'].map(deviceId => ({deviceId, kind: 'videoinput'})));
    await ui.start.listeners.click();
    assert.equal(ui.picker.hidden, false);
    assert.equal(ui.select.value, 'front');
    ui.select.value = 'detail';
    await ui.select.listeners.change();
    assert.equal(first.track.stops, 1);
    assert.equal(ui.video.srcObject, second);
});

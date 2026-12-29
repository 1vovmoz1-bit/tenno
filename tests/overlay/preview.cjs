// After building electron_ui, run: node tests/overlay/preview.cjs
// Exercise the real sandboxed overlay and preload without starting Tenno's main process.
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const root = path.resolve(__dirname, '../..');
const ui = path.join(root, 'electron_ui');
const out = path.join(root, 'build_logs', 'world-overlay');

if (!process.versions.electron) {
  const { spawnSync } = require('node:child_process');
  const electron = require(path.join(ui, 'node_modules/electron'));
  fs.accessSync(path.join(ui, 'dist', 'wukong', 'archive', 'grain.svg'));
  fs.mkdirSync(out, { recursive: true });
  for (const scale of [1, 1.25, 1.5, 1.75, 2]) {
    const child = spawnSync(electron, [
      '--user-data-dir=' + path.join(root, 'build_logs', 'world-overlay-profile'),
      '--force-device-scale-factor=' + scale, __filename,
    ], { windowsHide: true, stdio: 'inherit', timeout: 30000 });
    if (child.error) throw child.error;
    assert.equal(child.status, 0, 'World overlay failed at ' + scale * 100 + '%');
    console.log('World overlay passed at ' + scale * 100 + '%');
  }
  return;
}

const { app, BrowserWindow, session } = require('electron');
const { safeWorldOverlay } = require('../../electron_ui/native/world-overlay-utils.cjs');
const now = 1900000000;
const fixture = {
  cycles: ['earth', 'cetus', 'vallis', 'cambion'].map((key, i) => ({
    key, state: ['День', 'Ночь', 'Холод', 'Фасс'][i], expiry: now + [8968, 2336, 189, 2336][i],
  })),
  fissures: [
    ['Спасение', 'Garus (Крепость Кувы)'], ['Мобильная оборона', 'Rotuma (Крепость Кувы)'],
    ['Оборона', 'Nabuk (Крепость Кувы)'], ['Сбой', 'Tamu (Крепость Кувы)'],
    ['Выживание', 'Циркулярная впадина (Луа)'], ['Каскад Бездны', 'Тувул Коммонс (Зариман)'],
  ].map(([mission, node], i) => ({
    tier: i < 4 ? 'Реквием' : 'Омния', mission, node, is_hard: i % 2 === 0,
    expiry: now + [48, 3322, 4221, 4989, 5180, 6061][i],
  })),
};
const long = structuredClone(fixture);
for (const c of long.cycles) c.state = 'Длинное состояние без сокращений';
for (const f of long.fissures) {
  f.node = 'Локация на планете с очень длинным названием сектора и узла (Крепость Кувы)';
  f.mission = 'Мобильная оборона с очень длинным названием';
}

function measure() {
  const all = selector => [...document.querySelectorAll(selector)];
  const rect = element => element.getBoundingClientRect();
  const panel = rect(document.querySelector('.panel'));
  const footer = rect(document.querySelector('footer'));
  const rows = all('.fissure, .empty');
  const outside = all('.fissure, .cycle, footer').some(e => [...e.children].some(child =>
    rect(child).top < rect(e).top - 0.5 || rect(child).bottom > rect(e).bottom + 0.5 ||
    rect(child).right > rect(e).right + 0.5));
  const clipped = all('time, .fissure b, .fissure small, .cycle strong, footer, h1')
    .filter(e => e.scrollWidth > e.clientWidth + 1).map(e => e.textContent);
  const gap = footer.top - rect(rows.at(-1)).bottom;
  return { dpr: devicePixelRatio, width: innerWidth, height: innerHeight, gap, clipped,
    symbols: all('.fissure svg').length, cycles: all('.cycle').length, count: all('.fissure').length, empty: all('.empty').length,
    fits: panel.bottom <= innerHeight && footer.bottom <= panel.bottom && gap >= 0 && !outside && !clipped.length };
}

app.on('window-all-closed', () => {});
app.whenReady().then(async () => {
  session.defaultSession.webRequest.onBeforeRequest(({ url }, done) => done({ cancel: !url.startsWith('file:') }));
  const scale = Number(app.commandLine.getSwitchValue('force-device-scale-factor'));
  const report = [];
  for (const [name, width, height, payload] of [
    ['full', 610, 450, fixture], ['long', 610, 450, long], ['compact', 510, 378, long],
    ['short', 460, 315, fixture], ['small', 378, 240, fixture],
    ['empty', 610, 450, {}], ['one', 610, 450, { fissures: fixture.fissures.slice(0, 1) }],
  ]) {
    const win = new BrowserWindow({
      width, height, frame: false, transparent: true, show: false, focusable: false, resizable: false,
      skipTaskbar: true, hasShadow: false,
      webPreferences: { sandbox: true, nodeIntegration: false, contextIsolation: true,
        preload: path.join(ui, 'native', 'overlay-preload.cjs') },
    });
    win.setIgnoreMouseEvents(true, { forward: true });
    await win.loadFile(path.join(ui, 'native', 'world-overlay.html'));
    const data = safeWorldOverlay(payload, now);
    win.webContents.send('game-info', { kind: 'world', ...data });
    const result = await win.webContents.executeJavaScript(
      'new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve((' + measure + ')()))))');
    const filename = path.join(out, scale * 100 + '-' + name + '.png');
    fs.writeFileSync(filename, (await win.webContents.capturePage()).toPNG());
    win.destroy();
    report.push({ name, ...result });
    assert.equal(result.dpr, scale);
    assert.equal(result.cycles, 4);
    assert.equal(result.symbols, data.fissures.length);
    assert.equal(result.count, data.fissures.length);
    assert.equal(result.empty, data.fissures.length ? 0 : 1);
    assert.ok(result.fits, JSON.stringify(report.at(-1)));
  }
  fs.writeFileSync(path.join(out, scale * 100 + '.json'), JSON.stringify(report, null, 2));
  app.exit(0);
}).catch(error => {
  console.error(error);
  app.exit(1);
});

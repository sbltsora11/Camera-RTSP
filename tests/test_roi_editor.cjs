// Run with: node tests/test_roi_editor.cjs
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../src/camera_guard/web/static/js/app.js'), 'utf8');
const elements = {};
function element(id) {
  return elements[id] ||= {
    value: '', naturalWidth: 640, handlers: {},
    addEventListener(name, handler) { this.handlers[name] = handler; },
    getBoundingClientRect() { return { left: 10, top: 20, width: 200, height: 100 }; },
    setPointerCapture(id) { this.captured = id; },
  };
}
const canvas = element('roi-canvas');
element('roi-mode').value = 'rectangle';
const context = vm.createContext({
  $: element, roi: [], roiDrag: null, roiHistory: [], drawRoi() {},
  ResizeObserver: class { observe() {} },
});
vm.runInContext(source.slice(source.indexOf('new ResizeObserver(drawRoi)'), source.indexOf("$('schedule-add').onclick")), context);
function pointer(name, x, y, id = 1) {
  canvas.handlers[name]({clientX: x, clientY: y, pointerId: id, button: 0, isPrimary: true, currentTarget: canvas, preventDefault() {}});
}
function points() { return JSON.parse(JSON.stringify(context.roi)); }

for (const [start, end] of [ [[50, 40], [170, 100]], [[170, 100], [50, 40]], [[170, 40], [50, 100]], [[50, 100], [170, 40]] ]) {
  pointer('pointerdown', ...start);
  assert.equal(canvas.captured, 1);
  pointer('pointermove', ...end);
  assert.deepEqual(points(), [[.2, .2], [.8, .2], [.8, .8], [.2, .8]]);
  pointer('pointerup', ...end);
  pointer('click', ...end);
  assert.deepEqual(JSON.parse(element('roi-points').value), points());
  assert.equal(points().length, 4);
}
const previous = points();
pointer('pointerdown', 80, 60);
pointer('pointerup', 81, 61);
assert.deepEqual(points(), previous); // Accidental clicks keep the existing region.
pointer('pointerdown', 10, 20);
pointer('pointermove', 500, 500, 2);
assert.deepEqual(points(), previous); // Ignore another finger.
pointer('pointermove', 500, 500);
assert.deepEqual(points(), [[0, 0], [1, 0], [1, 1], [0, 1]]);
pointer('lostpointercapture', 500, 500);
assert.deepEqual(points(), previous); // Cancel restores the region.
pointer('pointerdown', 10, 20);
pointer('pointerup', 500, 500);
assert.deepEqual(points(), [[0, 0], [1, 0], [1, 1], [0, 1]]);
element('roi-undo').onclick();
assert.deepEqual(points(), previous);
element('roi-clear').onclick();
assert.deepEqual(points(), []);
element('roi-mode').value = 'polygon';
pointer('click', 50, 40);
assert.deepEqual(points(), [[.2, .2]]);
element('roi-undo').onclick();
assert.deepEqual(points(), []);
element('roi-points').value = '[[0,0],[1,0],[1,1]]';
element('roi-points').handlers.change();
assert.deepEqual(points(), [[0, 0], [1, 0], [1, 1]]);
element('roi-points').value = '[null]';
element('roi-points').handlers.change();
assert.deepEqual(points(), [[0, 0], [1, 0], [1, 1]]);
assert.ok(element('settings-error').textContent);
element('roi-mode').value = 'rectangle';
element('roi-image').naturalWidth = 0;
pointer('pointerdown', 10, 20);
assert.equal(context.roiDrag, null);
console.log('ROI editor checks passed');

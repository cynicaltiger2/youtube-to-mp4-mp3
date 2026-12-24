// Run: node test_popup.js
const assert = require('assert');
const fs = require('fs');
const vm = require('vm');

let widths = {}; // size name -> width; missing = YouTube's 120px placeholder, null = network error
const el = new Proxy({}, { get: () => () => {}, set: () => true });
const ctx = vm.createContext({
  URL,
  document: { getElementById: () => el },
  chrome: {
    runtime: { connect: () => ({ onMessage: { addListener() {} } }) },
    tabs: { query: () => Promise.resolve([]) },
  },
  Image: class {
    set src(url) {
      this.url = url;
      const w = widths[url.match(/([^/]+)\.jpg$/)[1]];
      this.naturalWidth = w === undefined ? 120 : w;
      setImmediate(() => (w === null ? this.onerror() : this.onload()));
    }
  },
});
vm.runInContext(fs.readFileSync(`${__dirname}/extension/popup.js`, 'utf8'), ctx);

(async () => {
  const id = 'dQw4w9WgXcQ';
  widths = { maxresdefault: 1280, hq720: 1280, sddefault: 640, hqdefault: 480, mqdefault: 320 };
  assert.match((await ctx.bestThumbnail(id)).url, /maxresdefault/);
  widths = { hqdefault: 480, mqdefault: 320 };
  assert.match((await ctx.bestThumbnail(id)).url, /hqdefault/);
  widths = {};
  await assert.rejects(ctx.bestThumbnail(id), /no thumbnail/);
  widths = { maxresdefault: null, hqdefault: 480 }; // never silently save a smaller one
  await assert.rejects(ctx.bestThumbnail(id), /could not be reached/);

  const name = (title) => ctx.thumbFilename({ id, title });
  assert.equal(name('A: "b" / c? ~ é 日本'), `A b  c  é 日本 [${id}].jpg`);
  assert.equal(name('...hidden\u200b'), `hidden [${id}].jpg`);
  assert.equal(name('???'), `[${id}].jpg`);
  assert.equal(name('😀'.repeat(200)), `${'😀'.repeat(150)} [${id}].jpg`);
  console.log('popup tests passed');
})();

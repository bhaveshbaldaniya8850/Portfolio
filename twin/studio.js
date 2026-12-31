// The studio: a stage beside the chat where an app takes shape while the twin writes it, and then runs.
//
// The app is code from a language model, steered by a stranger, so it is kept away from the site:
// - the frame is sandboxed without allow-same-origin, so it can't read this page, its cookies or its storage
// - a content policy inside the frame blocks every network request, so nothing typed into it can leave
// - a policy on this page stops the frame from loading any other site
// It exists only in this visitor's tab. There is no address to share, so nobody can publish a page under this domain.
// Bhavesh's private list (/ideas) shows saved apps with this same file, so they get the same treatment there.
const twinStudio = (el, onHide, onReal) => {
  const POLICY = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; media-src data: blob:; form-action 'none'; base-uri 'none'";
  const policy = `<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="${POLICY}">`;

  // Form fields and long words can push a page wider than a phone. These have no weight, so the app's own styles win.
  const fit = `<style>@media (max-width: 700px) { :where(body, body *:not(svg, img, canvas, video, h1, h2, h3, button)) { min-width: 0; } :where(body) { overflow-wrap: break-word; } :where(img, svg, canvas, video, input, select, textarea) { max-width: 100%; } :where(svg) { flex-shrink: 0; } }</style>`;

  // When it is finished: the real thing, with small stand-ins for what the sandbox takes away
  const helper = `<script>(() => {
    for (const name of ['localStorage', 'sessionStorage']) {
      const m = new Map();
      const store = { getItem: k => m.has(String(k)) ? m.get(String(k)) : null, setItem: (k, v) => void m.set(String(k), String(v)),
        removeItem: k => void m.delete(String(k)), clear: () => m.clear(), key: i => [...m.keys()][i] ?? null, get length() { return m.size; } };
      try { Object.defineProperty(window, name, { value: store }); } catch {}
    }
    addEventListener('click', e => {
      const a = e.target.closest?.('a[href]');
      if (!a) return;
      e.preventDefault();
      const to = a.getAttribute('href');
      if (to.length > 1 && to[0] === '#') document.getElementById(to.slice(1))?.scrollIntoView({ behavior: 'smooth' });
    });
    addEventListener('submit', e => e.preventDefault());
  })()<\/script>`;
  const wrap = html => '<!doctype html>' + policy + fit + helper + html.replace(/^\s*<!doctype[^>]*>/i, '');

  const name = el('b', {}, '');
  const state = el('span', {}, '');
  state.setAttribute('role', 'status');
  const save = el('button', { type: 'button', hidden: true, className: 'save', onclick: () => download(current, title) }, 'Download');
  const real = el('button', { type: 'button', className: 'real', hidden: true, onclick: () => onReal() }, 'Make it real');
  const hideButton = el('button', { type: 'button', onclick: () => hide() }, 'Close');
  const holder = el('div', { className: 'twin-frame' });
  const stage = el('section', { className: 'twin-studio', hidden: true },
    el('header', {}, el('div', {}, name, state), save, real, hideButton), holder);
  stage.setAttribute('aria-label', 'App built by the AI twin');
  document.body.append(stage);

  let current = '', title = '', guarded = false;

  function newFrame(doc) {
    if (!guarded) {
      guarded = true;
      document.head.append(el('meta', { httpEquiv: 'Content-Security-Policy', content: "frame-src 'none'" }));
    }
    const f = el('iframe', { title: 'The app' });
    f.setAttribute('sandbox', 'allow-scripts allow-forms');
    f.setAttribute('allow', '');
    f.referrerPolicy = 'no-referrer';
    f.srcdoc = doc;
    // The building site clears away over the finished app
    const site = holder.querySelector('.twin-site');
    holder.replaceChildren(f, ...(site ? [site] : []));
    if (!site) return;
    site.classList.add('done');
    setTimeout(() => site.remove(), 1000);
  }
  function reveal() {
    stage.hidden = false;
    document.body.classList.add('twin-making');
  }
  function hide() {
    stage.hidden = true;
    document.body.classList.remove('twin-making');
    onHide();
  }
  const say = text => { if (state.textContent !== text) state.textContent = text; };

  // The building site. It shows no code, but it is fed by the app as it is written: the name, the colours and how far
  // along it is are the real ones. Everything goes in as text or as a checked colour.
  const PARTS = ['bar', 'hero', 'tile', 'tile', 'tile', 'row', 'row', 'row', 'dock'];
  function buildingSite() {
    const parts = PARTS.map(kind => el('i', { className: 'part ' + kind }));
    const rest = [el('p', { className: 'twin-app-name' }, 'Your app'), el('div', { className: 'twin-paints' }), el('div', { className: 'twin-meter' }, el('i'))];
    const sparks = el('div', { className: 'twin-sparks' });
    for (let i = 0; i < 16; i++) {
      const dot = el('i');
      dot.style.setProperty('--turn', i * 137.5 + 'deg');
      dot.style.setProperty('--wait', -(i * 0.61 % 3.4) + 's');
      sparks.append(dot);
    }
    const site = el('div', { className: 'twin-site' }, el('div', { className: 'twin-yard' }, el('div', { className: 'twin-glow' }), sparks,
      el('div', { className: 'twin-sheet' }, ...parts, el('u'))), ...rest);
    site.setAttribute('aria-hidden', 'true');
    return { site, parts, rest };
  }
  function start() {
    const { site, parts, rest: [appName, paints, meter] } = buildingSite();
    name.textContent = 'Your app';
    say('Reading the idea');
    save.hidden = real.hidden = true;
    hideButton.textContent = small.matches ? 'Back to chat' : 'Close';
    stage.classList.add('drawing');
    holder.replaceChildren(site);
    reveal();
    const colours = [];
    return html => {
      const title = /<title>([^<]{1,60})<\/title>/i.exec(html)?.[1].trim();
      if (title && appName.textContent !== title) appName.textContent = name.textContent = title;
      if (colours.length < 5) for (const [c] of html.matchAll(/#[0-9a-f]{6}\b/gi)) {
        if (colours.length === 5) break;
        if (colours.includes(c.toLowerCase())) continue;
        colours.push(c.toLowerCase());
        const dot = el('i');
        dot.style.background = c;
        paints.append(dot);
        site.style.setProperty('--c' + colours.length, c);
      }
      // An app is usually about 13,000 characters. A longer one slows down near the end instead of claiming to be done.
      const n = html.length / 13000;
      const far = /<\/html>/i.test(html) ? 1 : n < .8 ? n : 1 - .2 * Math.exp(-(n - .8) * 4);
      meter.firstChild.style.transform = `scaleX(${far})`;
      parts.forEach((part, i) => {
        part.classList.toggle('in', far > i * .07);
        part.classList.toggle('painted', far > .3 + i * .07);
      });
    };
  }
  // On a small screen the stage covers the chat, so its button says where it leads
  const small = matchMedia('(max-width: 1099px)');
  function show(html, label, note) {
    const again = html === current && holder.querySelector('iframe');
    current = html;
    title = label;
    name.textContent = label;
    say(note);
    save.hidden = false;
    real.hidden = !onReal;
    hideButton.textContent = small.matches ? 'Back to chat' : 'Close';
    stage.classList.remove('drawing');
    if (!again) newFrame(wrap(html)); // opened again, it is as they left it
    reveal();
  }
  // The file keeps the policy, so an app opened from the downloads folder has no network either
  function download(html, label) {
    const url = URL.createObjectURL(new Blob([wrap(html)], { type: 'text/html' }));
    el('a', { href: url, download: (label.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'app') + '.html' }).click();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
  }
  return { start, show, say, hide, reveal, download, get hidden() { return stage.hidden; } };
};

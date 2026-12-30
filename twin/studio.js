// The studio: a stage beside the chat where an app is drawn while the twin writes it.
//
// The app is code from a language model, steered by a stranger, so it is kept away from the site:
// - the frame is sandboxed without allow-same-origin, so it can't read this page, its cookies or its storage
// - a content policy inside the frame blocks every network request, so nothing typed into it can leave
// - a policy on this page stops the frame from loading any other site
// It exists only in this visitor's tab. There is no address to share, so nobody can publish a page under this domain.
// Bhavesh's private list (/ideas) shows saved apps with this same file, so they get the same treatment there.
const twinStudio = (el, onHide) => {
  const POLICY = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; media-src data: blob:; form-action 'none'; base-uri 'none'";
  const policy = `<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="${POLICY}">`;

  // Form fields and long words can push a page wider than a phone. These have no weight, so the app's own styles win.
  const fit = `<style>@media (max-width: 700px) { :where(body, body *:not(svg, img, canvas, video, h1, h2, h3, button)) { min-width: 0; } :where(body) { overflow-wrap: break-word; } :where(img, svg, canvas, video, input, select, textarea) { max-width: 100%; } :where(svg) { flex-shrink: 0; } }</style>`;

  // While it is being written: redraw from what has arrived so far. Scripts set this way do not run.
  const easel = `<!doctype html><html><head>${policy}${fit}<style id="still">*,*::before,*::after{animation:none!important;transition:none!important}</style><style id="s"></style></head><body><script>
    addEventListener('message', e => {
      if (e.source !== parent) return;
      const d = new DOMParser().parseFromString(e.data, 'text/html');
      d.querySelectorAll('script').forEach(n => n.remove());
      document.getElementById('s').textContent = [...d.querySelectorAll('style')].map(n => n.textContent).join('\\n');
      for (const a of ['class', 'style']) document.body.setAttribute(a, d.body.getAttribute(a) || '');
      document.body.innerHTML = d.body.innerHTML;
      scrollTo(0, document.documentElement.scrollHeight);
    });
  <\/script></body></html>`;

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
  const save = el('button', { type: 'button', hidden: true, onclick: () => download(current, title) }, 'Download');
  const hideButton = el('button', { type: 'button', onclick: () => hide() }, 'Close');
  const code = el('pre', { className: 'twin-code' });
  code.setAttribute('aria-hidden', 'true');
  const holder = el('div', { className: 'twin-frame' });
  const stage = el('section', { className: 'twin-studio', hidden: true },
    el('header', {}, el('div', {}, name, state), save, hideButton), holder);
  stage.setAttribute('aria-label', 'App built by the AI twin');
  document.body.append(stage);

  let current = '', title = '', guarded = false, frame = null, timer = 0, waiting = null;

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
    frame = f;
    holder.replaceChildren(f, code);
    return f;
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

  function start(label) {
    clearTimeout(timer);
    timer = 0;
    waiting = null;
    name.textContent = label;
    say('Reading the idea');
    save.hidden = true;
    hideButton.textContent = small.matches ? 'Back to chat' : 'Close';
    stage.classList.add('drawing');
    code.textContent = '';
    code.classList.remove('gone');
    let ready = false;
    const f = newFrame(easel);
    f.addEventListener('load', () => { ready = true; });
    reveal();
    // Draw at most twice a second: often enough to feel live, seldom enough to stay smooth
    return html => {
      waiting = html;
      // Until there is a page to draw, show the code being written
      const drawing = /<body[^>]*>\s*<\w[^]{200}/i.test(html);
      code.classList.toggle('gone', drawing);
      if (!drawing) code.textContent = html.slice(-2600);
      if (timer) return;
      timer = setTimeout(function draw() {
        timer = 0;
        if (frame !== f) return;
        if (!ready) { timer = setTimeout(draw, 100); return; }
        f.contentWindow.postMessage(waiting, '*'); // the frame has no origin of its own to name
      }, 450);
    };
  }
  // On a small screen the stage covers the chat, so its button says where it leads
  const small = matchMedia('(max-width: 1099px)');
  function show(html, label, note, last = false) {
    clearTimeout(timer);
    timer = 0;
    current = html;
    title = label;
    name.textContent = label;
    say(note);
    save.hidden = false;
    hideButton.textContent = !small.matches ? 'Close' : last ? 'Let\u2019s connect' : 'Back to chat';
    stage.classList.remove('drawing');
    code.classList.add('gone');
    newFrame(wrap(html));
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

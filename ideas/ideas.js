// Bhavesh's private list. What visitors wrote is always shown as text, and their apps only run inside the studio's sandbox.
{
  const $ = id => document.getElementById(id);
  const el = (tag, props = {}, ...kids) => {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...kids);
    return node;
  };
  const studio = twinStudio(el, () => {});
  let cursor = null, days = 0;

  const OUTCOMES = {
    declined: 'My twin turned it down', failed: 'The builder didn\u2019t finish', left: 'They left before it was finished',
    limit: 'The day\u2019s building was used up', asked: 'Asked for, not built', earlier: 'The first version wasn\u2019t saved',
  };

  async function call(method, query = '', body) {
    const r = await fetch('/api/ideas' + query, { method, body: body && JSON.stringify(body) });
    const answer = await r.json().catch(() => ({}));
    if (r.ok) return answer;
    const e = new Error(answer.error || 'Something went wrong. Try again.');
    e.signedOut = r.status === 401;
    throw e;
  }
  const say = text => { $('status').textContent = text; };
  function trouble(e) {
    if (e.signedOut) lock();
    say(e instanceof TypeError ? 'No connection. Try again.' : e.message);
  }

  function lock() {
    studio.hide();
    $('list').replaceChildren();
    for (const id of ['out', 'more', 'wipe']) $(id).hidden = true;
    $('door').hidden = false;
    $('word').focus();
  }
  const summary = () => {
    const n = $('list').childElementCount;
    $('wipe').hidden = !n;
    say(n ? `What visitors asked my twin to build, newest first. Each is deleted ${days} days after its last change.`
      : cursor ? 'These are deleted. There are older ones below.' : 'No ideas yet. They show up here as soon as a visitor asks for an app.');
  };

  async function load(more = false) {
    say('Loading');
    const page = await call('GET', more && cursor ? '?cursor=' + encodeURIComponent(cursor) : '');
    if (!more) $('list').replaceChildren();
    cursor = page.cursor;
    days = page.days;
    $('list').append(...page.ideas.map(draw));
    $('door').hidden = true;
    $('out').hidden = false;
    $('more').hidden = !cursor;
    summary();
  }

  // The first press asks, the second one within four seconds deletes
  function twice(button, words, run) {
    const usual = button.textContent;
    let timer = 0;
    const calm = () => { clearTimeout(timer); timer = 0; button.textContent = usual; button.classList.remove('sure'); };
    button.addEventListener('click', async () => {
      if (!timer) {
        button.textContent = words;
        button.classList.add('sure');
        timer = setTimeout(calm, 4000);
        return;
      }
      calm();
      button.disabled = true;
      try { await run(); } catch (e) { trouble(e); } finally { button.disabled = false; }
    });
    return button;
  }

  function draw(idea) {
    const when = new Date(idea.at * 1000).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' });
    const row = el('li', {}, el('h2', {}, idea.idea),
      el('p', { className: 'facts' }, [when, idea.app ? idea.title || 'App made' : '', OUTCOMES[idea.outcome]].filter(Boolean).join(' \u00b7 ')));
    if (idea.changes.length) {
      row.append(el('ul', {}, ...idea.changes.map(c =>
        el('li', {}, 'Then: ' + c.text + (OUTCOMES[c.outcome] ? ` (${OUTCOMES[c.outcome].toLowerCase()})` : '')))));
    }
    const remove = twice(el('button', { type: 'button', className: 'plain' }, 'Delete'), 'Delete for good?', async () => {
      await call('DELETE', '?key=' + idea.key);
      row.remove();
      summary();
    });
    const withApp = (words, className, run) => {
      const button = el('button', { type: 'button', className, onclick: async () => {
        button.disabled = true;
        try {
          const { html, title } = await call('GET', '?key=' + idea.key);
          await run(html, title || 'App', button);
        } catch (e) { trouble(e); } finally { button.disabled = false; }
      } }, words);
      return button;
    };
    const app = idea.app ? [
      withApp('Open the app', '', (html, title) => studio.show(html, title, 'Made for a visitor. It runs locked away from your site.')),
      withApp('Copy code', 'plain', async (html, title, button) => {
        try { await navigator.clipboard.writeText(html); } catch { throw new Error('Your browser didn\u2019t allow copying. Use Download instead.'); }
        button.textContent = 'Copied';
        setTimeout(() => { button.textContent = 'Copy code'; }, 2000);
      }),
      withApp('Download', 'plain', (html, title) => studio.download(html, title)),
    ] : [];
    row.append(el('div', { className: 'do' }, ...app, remove));
    return row;
  }

  $('door').addEventListener('submit', async e => {
    e.preventDefault();
    try {
      await call('POST', '', { password: $('word').value });
      $('word').value = '';
      await load();
    } catch (err) {
      say(err.message);
      $('word').select();
    }
  });
  $('out').addEventListener('click', () => call('POST', '', { out: true }).then(() => { lock(); say('Signed out.'); }).catch(trouble));
  $('more').addEventListener('click', () => load(true).catch(trouble));
  twice($('wipe'), 'Delete all of them for good?', async () => { await call('DELETE', '?all=1'); await load(); });
  addEventListener('keydown', e => { if (e.key === 'Escape' && !studio.hidden) studio.hide(); });
  load().catch(trouble);
}

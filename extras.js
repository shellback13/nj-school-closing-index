// Share button, suggestion / problem form, and tip jar. Used by index.html and how-it-works.html.
//
// SETUP
//   FEEDBACK_KEY: a free Web3Forms access key (web3forms.com: enter the address the messages
//     should go to, and the key arrives by email). The key is safe to publish: it can only send
//     to that one address, and the address itself never appears on the site.
//   TIPS: one or more tip links, e.g. {label: 'Buy me a coffee', url: 'https://buymeacoffee.com/…'}.
// Leave either empty and that part stays hidden.
const SITE = {
  FEEDBACK_KEY: 'e6941112-62a4-47fc-a8a1-38340228f4ff',
  TIPS: [
    {label: 'Tip with Venmo', url: 'https://venmo.com/u/Jeffb2517'},
    {label: 'Tip with PayPal', url: 'https://paypal.me/jeffbeyerle'},
  ],
};

(() => {
  const $ = s => document.querySelector(s);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const BASE = location.origin + location.pathname.replace(/[^/]*$/, '');
  const onIndex = !!$('#map');
  const canFeedback = !!SITE.FEEDBACK_KEY || /[?&]setup-preview\b/.test(location.search);

  document.head.insertAdjacentHTML('beforeend', `<style>
.xbtn{font:600 15px Overpass,sans-serif;display:inline-flex;align-items:center;gap:7px;border-radius:10px;padding:9px 14px;min-height:42px;cursor:pointer;text-decoration:none}
nav .xshare{background:rgba(255,255,255,.14);color:#fff;border:0}
nav .xshare:hover{background:rgba(255,255,255,.24)}
.xline{display:flex;flex-wrap:wrap;gap:10px;margin:18px 0 6px}
.xline .xbtn{background:rgba(255,255,255,.12);color:#fff;border:1px solid rgba(255,255,255,.35)}
.xline .xbtn:hover{background:rgba(255,255,255,.22)}
.xline .xtip{background:#ffd43b;color:#1b1400;border-color:#ffd43b}
.xline .xtip:hover{background:#ffe27a}
.xtipnote{max-width:60ch;margin:22px 0 0}
.xinline{font:600 14px Overpass,sans-serif;background:none;border:0;padding:6px 0;color:var(--ink);text-decoration:underline;cursor:pointer}
.xdlg{border:0;border-radius:16px;padding:0;width:min(520px,calc(100vw - 24px));background:var(--bg);color:var(--ink);box-shadow:0 20px 60px rgba(0,0,0,.35)}
.xdlg::backdrop{background:rgba(5,12,20,.55)}
.xdlg form,.xdlg .xin{padding:22px 22px 20px}
.xdlg h2{margin:0 0 6px;font-size:22px;line-height:1.2}
.xdlg p{margin:0 0 14px;color:var(--soft);font-size:15px}
.xdlg label{display:block;font-weight:600;font-size:14px;margin:12px 0 5px}
.xdlg label small{font-weight:400;color:var(--soft)}
.xdlg input,.xdlg select,.xdlg textarea{width:100%;box-sizing:border-box;font:16px/1.4 Overpass,system-ui,sans-serif;color:var(--ink);background:var(--panel);border:1px solid var(--line);border-radius:9px;padding:10px 12px}
.xdlg textarea{min-height:120px;resize:vertical}
.xdlg .xrow{display:flex;gap:10px;justify-content:flex-end;flex-wrap:wrap;margin-top:18px}
.xdlg .xgo{background:var(--band);color:#fff;border:0}
.xdlg .xno{background:none;color:var(--ink);border:1px solid var(--line)}
.xdlg .xmsg{margin:12px 0 0;font-size:15px;color:var(--ink)}
.xdlg .xmsg.bad{color:#c0362c}
.xdlg .xhp{position:absolute;left:-9999px;width:1px;height:1px;overflow:hidden}
.xopts{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:8px;margin-top:6px}
.xopts .xbtn{justify-content:center;background:var(--panel);color:var(--ink);border:1px solid var(--line)}
.xopts .xbtn:hover{border-color:var(--ink)}
</style>`);

  // ---------- Share ----------
  const shareIcon = '<svg width="17" height="17" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v12M7 8l5-5 5 5"/><path d="M5 12v7a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-7"/></svg>';

  function shareInfo(zoneId) {
    const general = {title: 'NJ School Closing Index',
      text: 'Snow-day chances, 0 to 10, for schools in Burlington, Camden, Ocean and Atlantic counties.', url: BASE};
    try {
      if (!window.NJSCI) return general;
      const {cfg, data, day, area, val} = window.NJSCI();
      const id = zoneId || area;
      if (!id || !cfg || !data || data.sample) return general;
      const z = cfg.zones.find(x => x.id === id), d = data.days[day];
      if (!z || !d) return general;
      const v = val(z.id, day, 'i') ?? 0, dv = val(z.id, day, 'd') ?? 0;
      const text = d.off ? `${z.name}: no school ${d.label}.`
        : `${d.label}, ${z.name}: ${v} out of 10 for a closing, ${dv} out of 10 for a delayed opening.`;
      return {title: 'NJ School Closing Index', text, url: BASE + '#' + z.id};
    } catch (e) { return general; }
  }

  async function share(zoneId) {
    const s = shareInfo(zoneId);
    if (navigator.share) {
      try { await navigator.share(s); return; } catch (e) { if (e.name === 'AbortError') return; }
    }
    openShareDialog(s);
  }

  function openShareDialog(s) {
    const u = encodeURIComponent(s.url), t = encodeURIComponent(s.text), both = encodeURIComponent(s.text + ' ' + s.url);
    const d = dialog(`<div class="xin"><h2>Share</h2><p>${esc(s.text)}</p>
      <div class="xopts">
        <button type="button" class="xbtn" data-copy>Copy link</button>
        <a class="xbtn" href="sms:?&body=${both}">Text message</a>
        <a class="xbtn" href="mailto:?subject=${encodeURIComponent('Snow day chances')}&body=${both}">Email</a>
        <a class="xbtn" href="https://www.facebook.com/sharer/sharer.php?u=${u}" target="_blank" rel="noopener">Facebook</a>
        <a class="xbtn" href="https://x.com/intent/post?text=${t}&url=${u}" target="_blank" rel="noopener">X</a>
      </div>
      <p class="xmsg" role="status" aria-live="polite"></p>
      <div class="xrow"><button type="button" class="xbtn xno" data-close>Done</button></div></div>`);
    d.querySelector('[data-copy]').onclick = async () => {
      const msg = d.querySelector('.xmsg');
      try { await navigator.clipboard.writeText(s.url); msg.textContent = 'Link copied.'; }
      catch (e) { msg.textContent = s.url; }
    };
  }

  // ---------- Suggestions and problems ----------
  const KINDS = ['A suggestion', 'Something looks wrong', 'A closing or delay the site missed or got wrong', 'Something else'];

  function openFeedback(kind) {
    const d = dialog(`<form novalidate><h2>Send a suggestion or report a problem</h2>
      <p>Goes straight to the person who runs this site. Your name is optional.</p>
      <label for="xk">What is it about?</label>
      <select id="xk" name="kind">${KINDS.map(k => `<option${k === kind ? ' selected' : ''}>${esc(k)}</option>`).join('')}</select>
      <label for="xm">Your message</label>
      <textarea id="xm" name="message" maxlength="3000" required placeholder="For a missed closing, include the district and the day."></textarea>
      <label for="xn">Your name <small>(optional, leave blank to stay anonymous)</small></label>
      <input id="xn" name="name" maxlength="100" autocomplete="name">
      <label for="xe">Your email <small>(optional, only if you'd like a reply)</small></label>
      <input id="xe" name="email" type="email" maxlength="200" autocomplete="email">
      <div class="xhp" aria-hidden="true"><label>Leave this empty <input name="botcheck" tabindex="-1" autocomplete="off"></label></div>
      <p class="xmsg" role="status" aria-live="polite"></p>
      <div class="xrow"><button type="button" class="xbtn xno" data-close>Cancel</button><button type="submit" class="xbtn xgo">Send</button></div>
    </form>`);
    const f = d.querySelector('form'), msg = d.querySelector('.xmsg'), go = d.querySelector('.xgo');
    f.onsubmit = async e => {
      e.preventDefault();
      const v = Object.fromEntries(new FormData(f));
      msg.className = 'xmsg';
      if (!v.message.trim()) { msg.className = 'xmsg bad'; msg.textContent = 'Please type a message first.'; f.message.focus(); return; }
      if (v.email && !f.email.checkValidity()) { msg.className = 'xmsg bad'; msg.textContent = 'That email address doesn\'t look right. You can also leave it blank.'; return; }
      if (v.botcheck) { msg.textContent = 'Thanks, it\'s on its way.'; return; }
      let where = location.pathname.split('/').pop() || 'index.html';
      try {
        const {cfg, data, day, area} = window.NJSCI ? window.NJSCI() : {};
        if (data) {
          const z = area && cfg.zones.find(x => x.id === area);
          where += ` | day shown: ${data.days[day].label}${z ? ' | area: ' + z.name : ''}${data.sample ? ' | sample storm on' : ''}`;
        }
      } catch (x) {}
      const who = v.name.trim() || 'Anonymous';
      go.disabled = true; msg.textContent = 'Sending…';
      try {
        if (!SITE.FEEDBACK_KEY) throw new Error('Not set up yet (preview only).');
        const r = await fetch('https://api.web3forms.com/submit', {
          method: 'POST', headers: {'Content-Type': 'application/json', Accept: 'application/json'},
          body: JSON.stringify({
            access_key: SITE.FEEDBACK_KEY,
            subject: `NJ School Closing Index: ${v.kind}`,
            from_name: `NJ School Closing Index (${who})`,
            'Type': v.kind, 'Message': v.message.trim(), 'From': who,
            ...(v.email ? {email: v.email.trim(), 'Reply to': v.email.trim()} : {}),
            'Page': where, botcheck: false,
          }),
        });
        const j = await r.json().catch(() => ({}));
        if (!r.ok || j.success === false) throw new Error(j.message || 'The message service said no.');
        f.querySelectorAll('input,select,textarea').forEach(x => x.disabled = true);
        msg.textContent = v.email ? 'Thanks! Your message was sent, and you may get a reply by email.' : 'Thanks! Your message was sent.';
        go.hidden = true; d.querySelector('[data-close]').textContent = 'Close';
      } catch (err) {
        go.disabled = false; msg.className = 'xmsg bad';
        msg.textContent = 'Sorry, it didn\'t send. ' + (err.message || '') + ' Please try again in a bit.';
      }
    };
    setTimeout(() => f.message.focus(), 50);
  }

  // ---------- Dialog helper ----------
  function dialog(html) {
    const d = document.createElement('dialog');
    d.className = 'xdlg';
    d.innerHTML = html;
    document.body.append(d);
    d.addEventListener('click', e => { if (e.target === d || e.target.closest('[data-close]')) d.close(); });
    d.addEventListener('close', () => d.remove());
    d.showModal();
    return d;
  }

  // ---------- Put the buttons on the page ----------
  const links = $('nav .links');
  const chatIcon = '<svg width="17" height="17" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z"/></svg>';
  if (links) links.insertAdjacentHTML('beforeend', `<button type="button" class="xbtn xshare" data-share>${shareIcon}Share</button>` +
    (canFeedback ? `<button type="button" class="xbtn xshare" data-feedback>${chatIcon}Feedback</button>` : ''));

  const footer = $('footer .wrap');
  if (footer) {
    const tips = SITE.TIPS.filter(t => t && t.url);
    footer.insertAdjacentHTML('beforeend', `${tips.length ? `<p class="xtipnote"><b>Keep it going.</b> This site is free and has no ads. If it helped you plan around a snow day, a tip helps cover the time and costs of running it.</p>` : ''}
      <div class="xline">
        ${tips.map(t => `<a class="xbtn xtip" href="${esc(t.url)}" target="_blank" rel="noopener">☕ ${esc(t.label || 'Leave a tip')}</a>`).join('')}
        <button type="button" class="xbtn" data-share>${shareIcon}Share this site</button>
        ${canFeedback ? '<button type="button" class="xbtn" data-feedback>Send a suggestion or report a problem</button>' : ''}
      </div>`);
  }
  const lede = $('#repLede');
  if (lede && canFeedback) lede.insertAdjacentHTML('afterend', '<button type="button" class="xinline" data-feedback="' + esc(KINDS[2]) + '">See a closing we missed or got wrong? Tell us</button>');

  document.addEventListener('click', e => {
    const s = e.target.closest('[data-share]');
    if (s) { e.preventDefault(); share(s.dataset.share || null); return; }
    const f = e.target.closest('[data-feedback]');
    if (f) { e.preventDefault(); openFeedback(f.dataset.feedback || KINDS[0]); }
  });
})();

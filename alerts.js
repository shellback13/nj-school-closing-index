// Alerts: phone/computer notifications (web push) and email for up to 5 areas.
// Sign-ups go to the Cloudflare Worker in notify/; alerts.py (GitHub workflow) sends them.
// Load after extras.js (uses its dialog styles). After editing, bump ?v= on its <script> tag.
const ALERTS = {
  API: 'https://nj-closing-alerts.njsnowindex.workers.dev',   // the Cloudflare Worker in notify/ (empty = alerts hidden)
  VAPID: 'BPCE4KCItMEsYZm3gp_dFVbJ_FHWY8e6quaNsd8cMPA4WTm5XhxBmB7ou6ybKOnMbJbaSAHc6qkQuWiLs5tJIPo',   // web push public key (the private half is a GitHub secret)
  MAX: 5,       // areas per sign-up (the Worker allows the same)
};

(() => {
  // Opening the site counts as having seen the alerts: clear the red number on the Home Screen icon.
  const seen = () => { if (document.visibilityState === 'visible' && navigator.clearAppBadge) navigator.clearAppBadge().catch(() => {}); };
  seen(); document.addEventListener('visibilitychange', seen);
  if (!ALERTS.API || !document.getElementById('map')) return;
  const $ = s => document.querySelector(s);
  const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
  const bell = '<svg width="17" height="17" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 8a6 6 0 1 1 12 0c0 7 3 8 3 8H3s3-1 3-8"/><path d="M10.3 21a1.9 1.9 0 0 0 3.4 0"/></svg>';
  const ios = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  const standalone = matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
  const canPush = 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window;
  // this device's notification areas, [{zone, town}] or null (older saves held one {zone, town})
  const pushState = () => {
    try { const p = JSON.parse(localStorage.getItem('njsci-push')); return p ? (p.areas || [{zone: p.zone, town: p.town || null}]) : null; } catch (e) { return null; }
  };
  const same = (a, b) => !!a && !!b && JSON.stringify(a.map(x => x.zone + '|' + x.town).sort()) === JSON.stringify(b.map(x => x.zone + '|' + x.town).sort());
  const post = (path, body) => fetch(ALERTS.API + path, {method: 'POST', headers: {'content-type': 'application/json'}, body: JSON.stringify(body)})
    .then(async r => { const j = await r.json().catch(() => ({})); if (!r.ok) throw new Error(j.error || 'Something went wrong. Try again.'); return j; });
  let emailReady = null;
  fetch(ALERTS.API + '/').then(r => r.json()).then(j => { emailReady = !!j.email; }).catch(() => { emailReady = false; });

  document.head.insertAdjacentHTML('beforeend', `<style>
.xal h3{font-size:15px;margin:18px 0 6px}
.xal ul{margin:0 0 6px;padding-left:20px;color:var(--soft);font-size:14.5px}
.xal ul.xareas{list-style:none;padding:0;margin:0;color:var(--ink)}
.xal .xareas li{display:flex;align-items:center;gap:10px;background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:6px 6px 6px 12px;margin-bottom:6px;font-size:15px}
.xal .xareas li span{flex:1;min-width:0}.xal .xareas small{display:block;color:var(--soft);font-size:12.5px;line-height:1.3}
.xal .xareas button{flex:none;width:36px;height:36px;border:0;border-radius:8px;background:none;color:var(--soft);font-size:18px;cursor:pointer}
.xal .xareas button:hover{background:var(--bg);color:var(--ink)}
.xal .xareas .none{background:none;border-style:dashed;color:var(--soft);padding:10px 12px}
.xal .xpick{display:grid;grid-template-columns:1fr 1fr auto;gap:8px;align-items:end;margin-top:4px}
.xal .xpick label{margin:0 0 4px;font-size:13px}
.xal .xpick .xbtn{min-height:44px}
@media(max-width:520px){.xal .xpick{grid-template-columns:1fr}}
.xal .xon{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:10px 12px;font-size:15px}
.xal .xsteps{margin:6px 0 0;padding-left:20px;font-size:14.5px}
.xal .xin2{display:flex;gap:8px}.xal .xin2 input{flex:1}
.xal .xbtns{display:flex;gap:8px;flex-wrap:wrap;margin-top:8px}
.xal .xsmall{font-size:12.5px;color:var(--soft);margin:16px 0 0}
#mine .xalb{margin-left:auto;flex:none;background:var(--band);color:#fff;border:0}
#mine .mine>div{flex:1 1 220px;min-width:0}
@media(max-width:600px){#mine .mine{flex-wrap:wrap}#mine .xalb{margin-left:80px}}
nav .xshare.on{box-shadow:inset 0 0 0 2px #ffd43b}
#mine .many .xalb{margin-left:auto}
.xtoast{position:fixed;left:50%;bottom:16px;transform:translateX(-50%);z-index:50;display:flex;align-items:center;gap:10px;flex-wrap:wrap;width:max-content;max-width:calc(100vw - 24px);box-sizing:border-box;
  background:var(--ink);color:var(--bg);border-radius:12px;padding:8px 8px 8px 14px;box-shadow:0 10px 30px #0006;font-size:15px}
.xtoast span{flex:1 1 180px}
.xtoast .xbtn{background:#ffd43b;color:#1b1400;border:0;min-height:38px;padding:7px 12px}
.xtoast .xx{background:none;color:inherit;border:0;width:36px;height:36px;font-size:18px;cursor:pointer;opacity:.7}
</style>`);

  // ---------- urlsafe base64 -> bytes (for the push key) ----------
  const key = b => { const s = atob((b + '='.repeat((4 - b.length % 4) % 4)).replace(/-/g, '+').replace(/_/g, '/')); return Uint8Array.from(s, c => c.charCodeAt(0)); };

  async function pushOn(areas) {
    const perm = await Notification.requestPermission();
    if (perm !== 'granted') throw new Error('Notifications are turned off for this site. Turn them on in your browser or phone settings, then try again.');
    const reg = await navigator.serviceWorker.register('sw.js');
    await navigator.serviceWorker.ready;
    const sub = await reg.pushManager.getSubscription() || await reg.pushManager.subscribe({userVisibleOnly: true, applicationServerKey: key(ALERTS.VAPID)});
    await post('/subscribe', {kind: 'push', sub: sub.toJSON(), areas});
    localStorage.setItem('njsci-push', JSON.stringify({areas}));
  }
  async function pushOff() {
    const reg = await navigator.serviceWorker.getRegistration();
    const sub = reg && await reg.pushManager.getSubscription();
    if (sub) { await post('/unsubscribe', {kind: 'push', endpoint: sub.endpoint}).catch(() => {}); await sub.unsubscribe(); }
    localStorage.removeItem('njsci-push');
  }

  function dialog(html) {
    const d = document.createElement('dialog');
    d.className = 'xdlg xal'; d.innerHTML = html; document.body.append(d);
    d.addEventListener('click', e => { if (e.target === d || e.target.closest('[data-close]')) d.close(); });
    d.addEventListener('close', () => { d.remove(); paint(); });
    d.showModal(); return d;
  }

  function openAlerts(opts = {}) {
    const S = window.NJSCI && window.NJSCI(); if (!S || !S.cfg) return;
    const zones = S.cfg.zones, counties = S.cfg.counties, zname = id => (zones.find(z => z.id === id) || {}).name || id;
    const townsOf = id => (zones.find(z => z.id === id) || {towns: ''}).towns.split(', ').filter(Boolean);
    const saved = pushState(), favs = (S.favs || []).filter(f => zones.some(z => z.id === f.zone));
    // the list being edited: this device's alert areas, else your starred areas, else the area open now
    let list = saved ? saved.map(a => ({...a})) : favs.length ? favs.slice(0, ALERTS.MAX) : S.area ? [{zone: S.area, town: null}] : [];
    if (opts.add && !list.some(a => a.zone === opts.add.zone && a.town === opts.add.town) && list.length < ALERTS.MAX) list.push({...opts.add});
    const d = dialog(`<div class="xin">
      <h2>Get alerts</h2>
      <p>We'll let you know when a storm could close or delay schools where you follow. Usually 2 or 3 alerts a storm, nothing in a quiet week.</p>
      <label>Your alert areas <small>(up to ${ALERTS.MAX}, such as home, work and the grandparents')</small></label>
      <ul class="xareas" id="xa-list"></ul>
      <div class="xpick" id="xa-pick">
        <div><label for="xa-zone">Add an area</label><select id="xa-zone">${Object.entries(counties).map(([f, c]) => `<optgroup label="${esc(c)} County">${zones.filter(z => z.county === f).map(z => `<option value="${z.id}">${esc(z.name)}</option>`).join('')}</optgroup>`).join('')}</select></div>
        <div><label for="xa-town">Town <small>(for school posts)</small></label><select id="xa-town"></select></div>
        <button type="button" class="xbtn xno" id="xa-add">+ Add</button>
      </div>
      <ul style="margin-top:14px">
        <li>When the chance of a closing or delayed opening reaches 5, 7 or 9 out of 10</li>
        <li>An evening outlook the night before, if it's 3 or more</li>
        <li>When a school district serving your town posts a closing, delay, virtual day or early dismissal</li>
      </ul>
      <h3>On this ${/Mobi|Android|iPhone/.test(navigator.userAgent) ? 'phone' : 'device'}</h3>
      <div id="xa-push"></div>
      <h3>By email</h3>
      <div id="xa-email"></div>
      <p class="xmsg" id="xa-msg" role="status"></p>
      <p class="xsmall">We keep only your areas and towns, plus this device's notification address or your email. Nothing else, never shared. Turn off here, or use the unsubscribe link in any email.</p>
      <div class="xrow"><button type="button" class="xbtn xno" data-close>Done</button></div></div>`);
    const zSel = d.querySelector('#xa-zone'), tSel = d.querySelector('#xa-town'), msg = d.querySelector('#xa-msg');
    const say = (t, bad) => { msg.textContent = t; msg.classList.toggle('bad', !!bad); };
    const label = a => a.town ? `${a.town} (${zname(a.zone)})` : zname(a.zone);

    const fillTowns = () => { tSel.innerHTML = '<option value="">Any town in this area</option>' + townsOf(zSel.value).map(t => `<option>${esc(t)}</option>`).join(''); };
    zSel.value = (S.area && !list.some(a => a.zone === S.area)) ? S.area : (zones.find(z => !list.some(a => a.zone === z.id)) || zones[0]).id;
    fillTowns();
    zSel.onchange = fillTowns;
    d.querySelector('#xa-add').onclick = () => {
      const a = {zone: zSel.value, town: tSel.value || null};
      if (list.some(x => x.zone === a.zone && x.town === a.town)) return say('That one is already on your list.', true);
      if (list.length >= ALERTS.MAX) return say(`You can follow up to ${ALERTS.MAX} areas. Remove one first.`, true);
      list.push(a); say(''); draw();
    };

    function draw() {
      d.querySelector('#xa-list').innerHTML = list.length ? list.map((a, i) => `<li><span>${a.town ? `<b>${esc(a.town)}</b><small>${esc(zname(a.zone))}</small>` : `<b>${esc(zname(a.zone))}</b><small>Any town in this area</small>`}</span>
        <button type="button" data-rm="${i}" aria-label="Remove ${esc(label(a))}">✕</button></li>`).join('') : '<li class="none">No areas yet. Add one below.</li>';
      d.querySelectorAll('[data-rm]').forEach(b => b.onclick = () => { list.splice(+b.dataset.rm, 1); say(''); draw(); });
      d.querySelector('#xa-pick').hidden = list.length >= ALERTS.MAX;
      drawPush();
    }

    function drawPush() {
      const box = d.querySelector('#xa-push'), now = pushState();
      const offBtn = '<button type="button" class="xbtn xno" id="xa-off">Turn off</button>';
      if (ios && !standalone) {
        box.innerHTML = `<div class="xon">On iPhone and iPad, notifications work once the site is on your Home Screen:<ol class="xsteps"><li>Tap the Share button <b>⎋</b> in Safari</li><li>Choose <b>Add to Home Screen</b></li><li>Open the site from the new icon and tap <b>Alerts</b> again</li></ol></div>`;
        return;
      }
      if (!canPush) { box.innerHTML = '<div class="xon">This browser cannot show notifications. Try email below, or Chrome, Edge, Firefox or Safari.</div>'; return; }
      if (now && same(now, list)) {
        box.innerHTML = `<div class="xon">✓ Notifications are on for ${list.length === 1 ? 'this area' : `these ${list.length} areas`}.</div><div class="xbtns">${offBtn}</div>`;
      } else if (now) {
        box.innerHTML = `<div class="xbtns"><button type="button" class="xbtn xgo" id="xa-on"${list.length ? '' : ' disabled'}>${bell}Save changes</button>${offBtn}</div>`;
      } else {
        box.innerHTML = `<button type="button" class="xbtn xgo" id="xa-on"${list.length ? '' : ' disabled'}>${bell}Turn on notifications</button>`;
      }
      const on = box.querySelector('#xa-on'), off = box.querySelector('#xa-off');
      if (on) on.onclick = async () => {
        on.disabled = true; say(now ? 'Saving…' : 'Turning on…');
        try { await pushOn(list.map(a => ({...a}))); say(now ? 'Saved. Alerts will follow your new list.' : 'Notifications are on. You can close this.'); }
        catch (err) { say(err.message || 'Could not turn on notifications.', true); }
        drawPush();
      };
      if (off) off.onclick = async () => { try { await pushOff(); say('Notifications are off on this device.'); } catch (e) { say(e.message, true); } drawPush(); };
    }

    function drawEmail() {
      const box = d.querySelector('#xa-email');
      if (emailReady === false) { box.innerHTML = '<div class="xon">Email alerts are coming soon.</div>'; return; }
      box.innerHTML = `<form class="xin2" style="padding:0" novalidate><input type="email" id="xa-mail" placeholder="you@example.com" autocomplete="email" aria-label="Email address" required><button class="xbtn xgo">Email me</button>
        <input class="xhp" tabindex="-1" autocomplete="off" name="hp" aria-hidden="true"></form>`;
      const f = box.querySelector('form');
      f.onsubmit = async e => {
        e.preventDefault();
        const email = f.querySelector('#xa-mail').value.trim();
        if (!list.length) return say('Add an area first.', true);
        if (!/^\S+@\S+\.\S+$/.test(email)) return say('Enter your email address.', true);
        f.querySelector('button').disabled = true; say('Sending…');
        try {
          await post('/subscribe', {kind: 'email', email, areas: list, label: list.map(label).join('; '), hp: f.hp.value});
          say(`Almost done: check ${email} for a confirmation link (look in spam if it's not there in a few minutes). Emails will follow the areas listed above.`);
        } catch (err) { say(err.message, true); }
        f.querySelector('button').disabled = false;
      };
    }
    draw(); drawEmail();
    if (emailReady === null) setTimeout(drawEmail, 1200);
  }

  // ---------- buttons: nav, and the "Your area" box ----------
  const links = $('nav .links');
  if (links) links.insertAdjacentHTML('beforeend', `<button type="button" class="xbtn xshare" data-alerts>${bell}Alerts</button>`);
  function paint() {
    const n = $('nav [data-alerts]'); if (n) n.classList.toggle('on', !!pushState());
    const m = $('#mine .xslot') || $('#mine .mine');
    if (m && !m.querySelector('[data-alerts]')) m.insertAdjacentHTML('beforeend', `<button type="button" class="xbtn xalb" data-alerts>${bell}${pushState() ? 'Alerts on' : 'Get alerts'}</button>`);
  }
  new MutationObserver(paint).observe($('#mine'), {childList: true});
  paint();
  document.addEventListener('click', e => { if (e.target.closest('[data-alerts]')) { e.preventDefault(); openAlerts(); } });

  // ---------- a star (or "Add to my areas") was tapped: offer alerts for that area too ----------
  let toastTimer;
  function toast(html, ms) {
    document.querySelector('.xtoast')?.remove(); clearTimeout(toastTimer);
    const t = document.createElement('div');
    t.className = 'xtoast'; t.setAttribute('role', 'status'); t.innerHTML = html + '<button type="button" class="xx" aria-label="Close">✕</button>';
    document.body.append(t);
    t.querySelector('.xx').onclick = () => t.remove();
    toastTimer = setTimeout(() => t.remove(), ms);
    return t;
  }
  document.addEventListener('njsci:fav', e => {
    const S = window.NJSCI && window.NJSCI(); if (!S || !S.cfg) return;
    const a = {zone: e.detail.zone, town: e.detail.town || null}, saved = pushState() || [];
    const zone = S.cfg.zones.find(z => z.id === a.zone); if (!zone) return;
    const name = esc(a.town || zone.name), covered = saved.some(x => x.zone === a.zone && (!x.town || x.town === a.town || !a.town));
    if (!e.detail.added) {
      if (saved.some(x => x.zone === a.zone)) {
        const t = toast(`<span>Removed from your areas. You still get alerts for it.</span><button type="button" class="xbtn">${bell}Change alerts</button>`, 9000);
        t.querySelector('.xbtn').onclick = () => { t.remove(); openAlerts(); };
      }
      return;
    }
    if (covered) { toast(`<span>★ Added ${name} to your areas. You already get alerts for it.</span>`, 5000); return; }
    const t = toast(`<span>★ Added ${name} to your areas.</span><button type="button" class="xbtn">${bell}Get alerts for it too</button>`, 12000);
    t.querySelector('.xbtn').onclick = async () => {
      const quick = saved.length && saved.length < ALERTS.MAX && canPush && Notification.permission === 'granted' && !(ios && !standalone);
      if (!quick) { t.remove(); openAlerts({add: a}); return; }
      t.querySelector('.xbtn').disabled = true;
      try { await pushOn([...saved, a]); paint(); toast(`<span>${bell} Alerts are on for ${name} too.</span>`, 5000); }
      catch (err) { t.remove(); openAlerts({add: a}); }
    };
  });
  if (location.hash === '#alerts') setTimeout(openAlerts, 800);
})();

// Alerts: phone/computer notifications (web push) and email for one area.
// Sign-ups go to the Cloudflare Worker in notify/; alerts.py (GitHub workflow) sends them.
// Load after extras.js (uses its dialog styles). After editing, bump ?v= on its <script> tag.
const ALERTS = {
  API: 'https://nj-closing-alerts.njsnowindex.workers.dev',   // the Cloudflare Worker in notify/ (empty = alerts hidden)
  VAPID: 'BPCE4KCItMEsYZm3gp_dFVbJ_FHWY8e6quaNsd8cMPA4WTm5XhxBmB7ou6ybKOnMbJbaSAHc6qkQuWiLs5tJIPo',   // web push public key (the private half is a GitHub secret)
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
  const pushState = () => { try { return JSON.parse(localStorage.getItem('njsci-push')); } catch (e) { return null; } };
  const post = (path, body) => fetch(ALERTS.API + path, {method: 'POST', headers: {'content-type': 'application/json'}, body: JSON.stringify(body)})
    .then(async r => { const j = await r.json().catch(() => ({})); if (!r.ok) throw new Error(j.error || 'Something went wrong. Try again.'); return j; });
  let emailReady = null;
  fetch(ALERTS.API + '/').then(r => r.json()).then(j => { emailReady = !!j.email; }).catch(() => { emailReady = false; });

  document.head.insertAdjacentHTML('beforeend', `<style>
.xal h3{font-size:15px;margin:18px 0 6px}
.xal ul{margin:0 0 6px;padding-left:20px;color:var(--soft);font-size:14.5px}
.xal .xon{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:10px 12px;font-size:15px}
.xal .xsteps{margin:6px 0 0;padding-left:20px;font-size:14.5px}
.xal .xin2{display:flex;gap:8px}.xal .xin2 input{flex:1}
.xal .xsmall{font-size:12.5px;color:var(--soft);margin:16px 0 0}
#mine .xalb{margin-left:auto;flex:none;background:var(--band);color:#fff;border:0}
#mine .mine>div{flex:1 1 220px;min-width:0}
@media(max-width:600px){#mine .mine{flex-wrap:wrap}#mine .xalb{margin-left:80px}}
nav .xshare.on{box-shadow:inset 0 0 0 2px #ffd43b}
</style>`);

  // ---------- urlsafe base64 -> bytes (for the push key) ----------
  const key = b => { const s = atob((b + '='.repeat((4 - b.length % 4) % 4)).replace(/-/g, '+').replace(/_/g, '/')); return Uint8Array.from(s, c => c.charCodeAt(0)); };

  async function pushOn(zone, town) {
    const perm = await Notification.requestPermission();
    if (perm !== 'granted') throw new Error('Notifications are turned off for this site. Turn them on in your browser or phone settings, then try again.');
    const reg = await navigator.serviceWorker.register('sw.js');
    await navigator.serviceWorker.ready;
    const sub = await reg.pushManager.getSubscription() || await reg.pushManager.subscribe({userVisibleOnly: true, applicationServerKey: key(ALERTS.VAPID)});
    await post('/subscribe', {kind: 'push', sub: sub.toJSON(), zone, town});
    localStorage.setItem('njsci-push', JSON.stringify({zone, town}));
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

  function openAlerts() {
    const S = window.NJSCI && window.NJSCI(); if (!S || !S.cfg) return;
    const zones = S.cfg.zones, counties = S.cfg.counties;
    let mineTown = null; try { mineTown = localStorage.getItem('njsci-mine-town'); } catch (e) {}
    const on = pushState();
    const start = (on && on.zone) || S.area || zones[0].id;
    const startTown = on ? on.town : (S.area && mineTown && zones.find(z => z.id === S.area).towns.split(', ').includes(mineTown) ? mineTown : '');
    const d = dialog(`<div class="xin">
      <h2>Get alerts</h2>
      <p>We'll let you know when a storm could close or delay schools in your area. Usually 2 or 3 alerts a storm, nothing in a quiet week.</p>
      <label for="xa-zone">Area</label>
      <select id="xa-zone">${Object.entries(counties).map(([f, c]) => `<optgroup label="${esc(c)} County">${zones.filter(z => z.county === f).map(z => `<option value="${z.id}"${z.id === start ? ' selected' : ''}>${esc(z.name)}</option>`).join('')}</optgroup>`).join('')}</select>
      <label for="xa-town">Your town <small>(so school posts are only from districts that serve it)</small></label>
      <select id="xa-town"></select>
      <ul style="margin-top:12px">
        <li>When the chance of a closing or delayed opening reaches 5, 7 or 9 out of 10</li>
        <li>An evening outlook the night before, if it's 3 or more</li>
        <li>When your school district posts a closing, delay, virtual day or early dismissal</li>
      </ul>
      <h3>On this ${/Mobi|Android|iPhone/.test(navigator.userAgent) ? 'phone' : 'device'}</h3>
      <div id="xa-push"></div>
      <h3>By email</h3>
      <div id="xa-email"></div>
      <p class="xmsg" id="xa-msg" role="status"></p>
      <p class="xsmall">We keep only your area and town, plus this device's notification address or your email. Nothing else, never shared. Turn off here, or use the unsubscribe link in any email.</p>
      <div class="xrow"><button type="button" class="xbtn xno" data-close>Done</button></div></div>`);
    const zSel = d.querySelector('#xa-zone'), tSel = d.querySelector('#xa-town'), msg = d.querySelector('#xa-msg');
    const say = (t, bad) => { msg.textContent = t; msg.classList.toggle('bad', !!bad); };
    const fillTowns = keep => {
      const z = zones.find(x => x.id === zSel.value), towns = z.towns.split(', ');
      tSel.innerHTML = `<option value="">Any town in this area</option>` + towns.map(t => `<option${t === keep ? ' selected' : ''}>${esc(t)}</option>`).join('');
    };
    fillTowns(startTown);
    zSel.onchange = () => { fillTowns(''); drawPush(); };
    tSel.onchange = drawPush;
    const pick = () => ({zone: zSel.value, town: tSel.value || null});

    function drawPush() {
      const box = d.querySelector('#xa-push'), now = pushState(), p = pick();
      if (ios && !standalone) {
        box.innerHTML = `<div class="xon">On iPhone and iPad, notifications work once the site is on your Home Screen:<ol class="xsteps"><li>Tap the Share button <b>⎋</b> in Safari</li><li>Choose <b>Add to Home Screen</b></li><li>Open the site from the new icon and tap <b>Get alerts</b> again</li></ol></div>`;
      } else if (!canPush) {
        box.innerHTML = '<div class="xon">This browser cannot show notifications. Try email below, or Chrome, Edge, Firefox or Safari.</div>';
      } else if (now && now.zone === p.zone && (now.town || null) === p.town) {
        box.innerHTML = `<div class="xon">✓ Notifications are on for this area.</div><div class="xrow" style="justify-content:flex-start;margin-top:8px"><button type="button" class="xbtn xno" id="xa-off">Turn off</button></div>`;
        box.querySelector('#xa-off').onclick = async () => { try { await pushOff(); say('Notifications are off on this device.'); } catch (e) { say(e.message, true); } drawPush(); };
      } else {
        box.innerHTML = `<button type="button" class="xbtn xgo" id="xa-on">${bell}${now ? 'Switch notifications to this area' : 'Turn on notifications'}</button>`;
        box.querySelector('#xa-on').onclick = async e => {
          e.target.disabled = true; say('Turning on…');
          try { await pushOn(p.zone, p.town); say('Notifications are on. You can close this.'); } catch (err) { say(err.message || 'Could not turn on notifications.', true); }
          drawPush();
        };
      }
    }
    function drawEmail() {
      const box = d.querySelector('#xa-email');
      if (emailReady === false) { box.innerHTML = '<div class="xon">Email alerts are coming soon.</div>'; return; }
      box.innerHTML = `<form class="xin2" style="padding:0" novalidate><input type="email" id="xa-mail" placeholder="you@example.com" autocomplete="email" aria-label="Email address" required><button class="xbtn xgo">Email me</button>
        <input class="xhp" tabindex="-1" autocomplete="off" name="hp" aria-hidden="true"></form>`;
      const f = box.querySelector('form');
      f.onsubmit = async e => {
        e.preventDefault();
        const email = f.querySelector('#xa-mail').value.trim(), p = pick();
        if (!/^\S+@\S+\.\S+$/.test(email)) return say('Enter your email address.', true);
        f.querySelector('button').disabled = true; say('Sending…');
        try {
          await post('/subscribe', {kind: 'email', email, zone: p.zone, town: p.town, zoneName: zones.find(z => z.id === p.zone).name, hp: f.hp.value});
          say(`Almost done: check ${email} for a confirmation link (look in spam if it's not there in a few minutes).`);
        } catch (err) { say(err.message, true); }
        f.querySelector('button').disabled = false;
      };
    }
    drawPush(); drawEmail();
    if (emailReady === null) setTimeout(drawEmail, 1200);
  }

  // ---------- buttons: nav, the "Your area" box, and after a search ----------
  const links = $('nav .links');
  if (links) links.insertAdjacentHTML('beforeend', `<button type="button" class="xbtn xshare" data-alerts>${bell}Alerts</button>`);
  function paint() {
    const n = $('nav [data-alerts]'); if (n) n.classList.toggle('on', !!pushState());
    const m = $('#mine .mine');
    if (m && !m.querySelector('[data-alerts]')) m.insertAdjacentHTML('beforeend', `<button type="button" class="xbtn xalb" data-alerts>${bell}${pushState() ? 'Alerts on' : 'Get alerts'}</button>`);
  }
  new MutationObserver(paint).observe($('#mine'), {childList: true});
  paint();
  document.addEventListener('click', e => { if (e.target.closest('[data-alerts]')) { e.preventDefault(); openAlerts(); } });
  if (location.hash === '#alerts') setTimeout(openAlerts, 800);
})();

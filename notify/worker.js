// NJ School Closing Index: alert sign-ups (Cloudflare Worker + D1).
//
// The site posts sign-ups here; the GitHub workflow (alerts.py) reads the list with the admin
// token and does the sending. Nothing personal is ever written to the public repo.
//
//   POST /subscribe     {kind: "push", sub: {endpoint, keys}, areas}        -> stored at once
//                       {kind: "email", email, areas, label}                -> confirmation email
//                       areas = [{zone, town}] (up to 5; replaces the list); old {zone, town} still works
//   POST /unsubscribe   {kind: "push", endpoint}
//   GET|POST /confirm?t=      email confirmation (GET shows a button, POST confirms: link scanners only GET)
//   GET|POST /unsubscribe?t=  email unsubscribe (same; POST also serves one-click List-Unsubscribe)
//   GET  /admin/list    Bearer ADMIN_TOKEN -> confirmed sign-ups
//   POST /admin/gone    Bearer ADMIN_TOKEN, {addrs: [...]} -> drop expired push endpoints
//
// Secrets (wrangler secret put): ADMIN_TOKEN, and for email BREVO_KEY + FROM_EMAIL.
// Vars (wrangler.toml): SITE_URL, ORIGINS.

const PUSH_HOSTS = [/\.googleapis\.com$/, /\.push\.services\.mozilla\.com$/, /^push\.services\.mozilla\.com$/, /\.push\.apple\.com$/, /\.notify\.windows\.com$/];
const ZONE = /^[a-z]{3}-[a-z]{2,20}$/;
const EMAIL = /^[^\s@<>()",;:]{1,64}@[A-Za-z0-9.-]{1,200}\.[A-Za-z]{2,24}$/;
const MAX_AREAS = 5;
const now = () => Math.floor(Date.now() / 1000);
const rand = () => [...crypto.getRandomValues(new Uint8Array(18))].map(b => b.toString(16).padStart(2, '0')).join('');
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));

export default {
  async fetch(req, env) {
    const url = new URL(req.url), origin = req.headers.get('origin') || '';
    const cors = (env.ORIGINS || '').split(',').includes(origin)
      ? {'access-control-allow-origin': origin, 'access-control-allow-methods': 'GET, POST, OPTIONS', 'access-control-allow-headers': 'content-type', 'vary': 'origin'} : {};
    const json = (o, status = 200) => new Response(JSON.stringify(o), {status, headers: {'content-type': 'application/json', ...cors}});
    if (req.method === 'OPTIONS') return new Response(null, {status: 204, headers: cors});
    try {
      const p = url.pathname;
      if (p === '/subscribe' && req.method === 'POST') return await subscribe(req, env, json);
      if (p === '/unsubscribe' && url.searchParams.get('t')) return await emailLink(req, env, url, 'unsubscribe');
      if (p === '/unsubscribe' && req.method === 'POST') return await unsubscribePush(req, env, json);
      if (p === '/confirm') return await emailLink(req, env, url, 'confirm');
      if (p.startsWith('/admin/')) {
        if (!env.ADMIN_TOKEN || req.headers.get('authorization') !== `Bearer ${env.ADMIN_TOKEN}`) return json({error: 'not allowed'}, 401);
        if (p === '/admin/list') return await adminList(env, json);
        if (p === '/admin/gone' && req.method === 'POST') return await adminGone(req, env, json);
      }
      if (p === '/') return json({ok: true, service: 'NJ School Closing Index alerts', email: !!(env.BREVO_KEY && env.FROM_EMAIL)});
      return json({error: 'not found'}, 404);
    } catch (e) {
      return json({error: 'Something went wrong. Please try again.'}, 500);
    }
  }
};

async function limited(env, key, max) {
  const t = now(), row = await env.DB.prepare('SELECT n, reset FROM limits WHERE k = ?').bind(key).first();
  if (!row || row.reset < t) { await env.DB.prepare('INSERT OR REPLACE INTO limits (k, n, reset) VALUES (?, 1, ?)').bind(key, t + 3600).run(); return false; }
  if (row.n >= max) return true;
  await env.DB.prepare('UPDATE limits SET n = n + 1 WHERE k = ?').bind(key).run();
  return false;
}
async function hash(s) {
  const d = await crypto.subtle.digest('SHA-256', new TextEncoder().encode('njsci:' + s));
  return [...new Uint8Array(d)].slice(0, 12).map(b => b.toString(16).padStart(2, '0')).join('');
}

// [{zone, town}] from a sign-up: valid ids, no repeats, at most MAX_AREAS
function readAreas(b) {
  const raw = Array.isArray(b.areas) ? b.areas : [{zone: b.zone, town: b.town}], out = [], seen = new Set();
  for (const a of raw.slice(0, 20)) {
    const zone = String((a && a.zone) || ''), town = a && a.town ? String(a.town).slice(0, 60) : null;
    if (!ZONE.test(zone) || seen.has(zone + '|' + town)) continue;
    seen.add(zone + '|' + town); out.push({zone, town});
  }
  return out.slice(0, MAX_AREAS);
}
const areasOf = r => { try { const a = JSON.parse(r.areas); if (Array.isArray(a) && a.length) return a; } catch (e) {} return [{zone: r.zone, town: r.town}]; };

async function subscribe(req, env, json) {
  const b = await req.json().catch(() => ({}));
  const areas = readAreas(b);
  if (!areas.length) return json({error: 'Pick an area first.'}, 400);
  const zone = areas[0].zone, town = areas[0].town, list = JSON.stringify(areas);   // zone/town = the first area
  const ip = await hash(req.headers.get('cf-connecting-ip') || 'x');
  if (await limited(env, 'ip:' + ip, 20)) return json({error: 'Too many sign-ups from here. Try again in an hour.'}, 429);
  const t = now();

  if (b.kind === 'push') {
    const s = b.sub || {}, ep = String(s.endpoint || ''), keys = s.keys || {};
    let host = '';
    try { const u = new URL(ep); host = u.protocol === 'https:' ? u.hostname : ''; } catch (e) {}
    if (!PUSH_HOSTS.some(r => r.test(host)) || typeof keys.p256dh !== 'string' || typeof keys.auth !== 'string' || ep.length > 1000)
      return json({error: 'This browser gave an address we do not recognize.'}, 400);
    await env.DB.prepare(`INSERT INTO subs (addr, kind, keys, zone, town, areas, token, confirmed, created, updated) VALUES (?, 'push', ?, ?, ?, ?, ?, 1, ?, ?)
      ON CONFLICT(addr) DO UPDATE SET keys = excluded.keys, zone = excluded.zone, town = excluded.town, areas = excluded.areas, updated = excluded.updated`)
      .bind(ep, JSON.stringify({p256dh: keys.p256dh, auth: keys.auth}), zone, town, list, rand(), t, t).run();
    return json({ok: true});
  }

  if (b.kind === 'email') {
    if (b.hp) return json({ok: true});                              // honeypot field filled: a bot
    if (!env.BREVO_KEY || !env.FROM_EMAIL) return json({error: 'Email alerts are not set up yet.'}, 503);
    const email = String(b.email || '').trim().toLowerCase();
    if (!EMAIL.test(email) || email.length > 254) return json({error: 'That email address does not look right.'}, 400);
    if (await limited(env, 'em:' + await hash(email), 3)) return json({error: 'We already sent a confirmation to that address. Check your inbox (and spam folder).'}, 429);
    const row = await env.DB.prepare('SELECT * FROM subs WHERE addr = ?').bind(email).first();
    const ctoken = rand();
    if (!row) {
      await env.DB.prepare(`INSERT INTO subs (addr, kind, zone, town, areas, token, confirmed, ctoken, created, updated) VALUES (?, 'email', ?, ?, ?, ?, 0, ?, ?, ?)`)
        .bind(email, zone, town, list, rand(), ctoken, t, t).run();
    } else {   // a change of areas waits for the new confirmation
      await env.DB.prepare('UPDATE subs SET pareas = ?, ctoken = ?, updated = ? WHERE addr = ?').bind(list, ctoken, t, email).run();
    }
    const link = new URL(req.url); link.pathname = '/confirm'; link.search = '?t=' + ctoken;
    const place = String(b.label || '').replace(/\s+/g, ' ').slice(0, 300) || areas.map(a => a.town || a.zone).join(', ');
    await sendEmail(env, email, 'Confirm your school closing alerts',
      `<p>Someone (hopefully you) asked for NJ School Closing Index alerts for <b>${esc(place)}</b>.</p>
       <p><a href="${link}" style="display:inline-block;background:#0f4c8a;color:#fff;padding:10px 16px;border-radius:8px;text-decoration:none;font-weight:bold">Confirm my alerts</a></p>
       <p style="color:#566676;font-size:13px">If you did not ask for this, ignore this email and nothing will be sent.</p>`,
      `Someone (hopefully you) asked for NJ School Closing Index alerts for ${place}.\n\nConfirm: ${link}\n\nIf you did not ask for this, ignore this email and nothing will be sent.`);
    return json({ok: true, pending: true});
  }
  return json({error: 'Unknown sign-up.'}, 400);
}

async function unsubscribePush(req, env, json) {
  const b = await req.json().catch(() => ({}));
  if (b.kind !== 'push' || !b.endpoint) return json({error: 'Nothing to remove.'}, 400);
  await env.DB.prepare("DELETE FROM subs WHERE addr = ? AND kind = 'push'").bind(String(b.endpoint)).run();
  return json({ok: true});
}

// email links: GET shows a page with a button; the POST does it (mail scanners follow links with GET)
async function emailLink(req, env, url, what) {
  const t = url.searchParams.get('t') || '';
  const col = what === 'confirm' ? 'ctoken' : 'token';
  const row = /^[0-9a-f]{36}$/.test(t) ? await env.DB.prepare(`SELECT * FROM subs WHERE ${col} = ?`).bind(t).first() : null;
  if (!row) return page(env, what === 'confirm' ? 'This link has already been used or has expired.' : 'You are not subscribed.', '');
  if (req.method !== 'POST')
    return page(env, what === 'confirm' ? 'One more tap to turn on your alerts.' : 'Stop school closing alerts to this address?',
      `<form method="post"><button>${what === 'confirm' ? 'Confirm my alerts' : 'Unsubscribe'}</button></form>`);
  if (what === 'confirm') {
    let list = areasOf(row);
    if (row.pareas) try { list = JSON.parse(row.pareas); } catch (e) {}
    await env.DB.prepare('UPDATE subs SET confirmed = 1, zone = ?, town = ?, areas = ?, pareas = NULL, ctoken = NULL, updated = ? WHERE addr = ?')
      .bind(list[0].zone, list[0].town, JSON.stringify(list), now(), row.addr).run();
    return page(env, 'You are all set. We will email you when a storm could close schools in your areas.', '');
  }
  await env.DB.prepare('DELETE FROM subs WHERE addr = ?').bind(row.addr).run();
  return page(env, 'Unsubscribed. You will not get any more emails from us.', '');
}

function page(env, msg, extra) {
  return new Response(`<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>NJ School Closing Index</title>
<style>body{font:17px/1.5 system-ui,sans-serif;background:#0b1520;color:#e8f0f6;display:grid;place-items:center;min-height:100vh;margin:0;padding:20px;box-sizing:border-box}
main{max-width:440px;background:#112030;border:1px solid #22344a;border-radius:16px;padding:26px}h1{font-size:20px;margin:0 0 10px}
button{font:700 16px system-ui;background:#ffd43b;color:#1b1400;border:0;border-radius:10px;padding:12px 18px;cursor:pointer;margin:6px 0 10px}a{color:#9fd0ff}</style></head>
<body><main><h1>NJ School Closing Index</h1><p>${esc(msg)}</p>${extra}<p><a href="${esc(env.SITE_URL)}">Back to the forecast</a></p></main></body></html>`,
    {headers: {'content-type': 'text/html; charset=utf-8', 'cache-control': 'no-store'}});
}

async function sendEmail(env, to, subject, html, text) {
  const r = await fetch('https://api.brevo.com/v3/smtp/email', {
    method: 'POST', headers: {'api-key': env.BREVO_KEY, 'content-type': 'application/json', accept: 'application/json'},
    body: JSON.stringify({sender: {email: env.FROM_EMAIL, name: 'NJ School Closing Index'}, to: [{email: to}], subject, htmlContent: html, textContent: text})});
  if (!r.ok) throw new Error('email ' + r.status);
}

async function adminList(env, json) {
  await env.DB.prepare('DELETE FROM subs WHERE confirmed = 0 AND created < ?').bind(now() - 7 * 86400).run();
  await env.DB.prepare('DELETE FROM limits WHERE reset < ?').bind(now()).run();
  const {results} = await env.DB.prepare('SELECT kind, addr, keys, zone, town, areas, token FROM subs WHERE confirmed = 1').all();
  return json({subs: results.map(r => ({...r, keys: r.keys ? JSON.parse(r.keys) : null, areas: areasOf(r)})), email: !!(env.BREVO_KEY && env.FROM_EMAIL)});
}

async function adminGone(req, env, json) {
  const b = await req.json().catch(() => ({}));
  const addrs = (b.addrs || []).filter(a => typeof a === 'string').slice(0, 500);
  for (const a of addrs) await env.DB.prepare('DELETE FROM subs WHERE addr = ?').bind(a).run();
  return json({ok: true, removed: addrs.length});
}

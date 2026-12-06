// Shows alert notifications sent by alerts.py, and opens the site when one is tapped.
// No caching here: the site always loads fresh from the network.
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));

self.addEventListener('push', e => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch (x) { d = {body: e.data ? e.data.text() : ''}; }
  e.waitUntil(self.registration.showNotification(d.title || 'NJ School Closing Index', {
    body: d.body || '', tag: d.tag || 'njsci', renotify: true,
    icon: 'icons/icon-192.png', badge: 'icons/badge-72.png', data: {url: d.url || './'}
  }).then(badge));
});

// The red number on the Home Screen icon = alerts not yet looked at (the page clears it when opened).
async function badge() {
  try {
    if (!self.navigator.setAppBadge) return;
    const n = (await self.registration.getNotifications()).length;
    n ? await self.navigator.setAppBadge(n) : await self.navigator.clearAppBadge();
  } catch (x) {}
}
self.addEventListener('notificationclose', e => e.waitUntil(badge()));

self.addEventListener('notificationclick', e => {
  e.notification.close();
  badge();
  const url = new URL(e.notification.data && e.notification.data.url || './', self.registration.scope).href;
  e.waitUntil(self.clients.matchAll({type: 'window', includeUncontrolled: true}).then(list => {
    for (const w of list) if (w.url.startsWith(self.registration.scope) && 'focus' in w) { w.navigate(url); return w.focus(); }
    return self.clients.openWindow(url);
  }));
});

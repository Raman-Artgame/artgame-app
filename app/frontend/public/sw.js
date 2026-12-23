/* ARTGAME: работа без сети (HEAD 04.12 «планшет отдела продаж: КП и всё нужное — офлайн»).
   Сеть есть — всё берётся с сервера как раньше (сеть первой), ответ тихо кладётся в кэш планшета.
   Сети нет или она еле живая — отдаём последнюю сохранённую копию: приложение, Расчёт, конструктор КП, цены из «Значений»,
   каталоги, файлы «Клиентам». Записи (POST/PUT) сюда не попадают — их держат очереди страницы (queue.js, place_shim.js). */
const V = 'v1'
const SHELL = 'ag-shell-' + V      // страница приложения и сборка /assets
const DATA = 'ag-data-' + V        // ответы /api (последние), места ролей, каталоги PDF
const EXT = 'ag-ext-' + V          // шрифты и библиотеки с CDN (html2canvas, jsPDF, Onest)
const KEEP = [SHELL, DATA, EXT]
const SLOW = 5000                  // сеть отвечает дольше 5 с — показываем копию, свежий ответ всё равно кладём в кэш

self.addEventListener('install', e => {
  e.waitUntil((async () => {
    const c = await caches.open(SHELL)
    try {
      const r = await fetch('/', { cache: 'no-store' })
      if (r.ok) {
        const html = await r.clone().text()
        await c.put('/', r)
        const urls = [...html.matchAll(/(?:src|href)="(\/assets\/[^"]+)"/g)].map(m => m[1])
        await Promise.all(urls.map(u => c.add(u).catch(() => {})))
      }
    } catch { /* без сети установимся при следующем открытии */ }
    for (const u of ['/manifest.webmanifest', '/icon-192.png', '/icon-512.png', '/icon-maskable-192.png', '/icon-maskable-512.png', '/apple-touch-icon.png', '/favicon-32.png']) await c.add(u).catch(() => {})
    self.skipWaiting()
  })())
})

self.addEventListener('activate', e => {
  e.waitUntil((async () => {
    for (const k of await caches.keys()) if (k.startsWith('ag-') && !KEEP.includes(k)) await caches.delete(k)
    await self.clients.claim()
  })())
})

// Выход из приложения — чужие данные с планшета убираем (приложение и шрифты остаются).
self.addEventListener('message', e => {
  if (e.data?.type === 'artgame:clear') e.waitUntil(caches.delete(DATA))
})

// /api/p/<место>/<ссылка на 12 ч>/<файл> → ключ без ссылки: копия места открывается и тогда, когда ссылка уже сменилась.
function placeKey(u) {
  const m = u.pathname.match(/^\/api\/p\/([a-z]+)\/[^/]+\/(.*)$/)
  return m ? `${u.origin}/__place/${m[1]}/${m[2] || 'index.html'}` : null
}
const PLAIN = /^\/api\/p\/_[a-z]+\.js$/

function timeout(ms) { return new Promise(ok => setTimeout(() => ok(null), ms)) }

async function put(cache, key, res) {
  try { if (res && (res.ok || res.type === 'opaque')) await (await caches.open(cache)).put(key, res.clone()) } catch { /* место кончилось — не страшно */ }
}

// сеть первой; нет ответа за SLOW — копия из кэша (если есть), сеть дописывает кэш в фоне
async function netFirst(e, req, cache, key) {
  const net = fetch(req).then(async r => { await put(cache, key, r); return r })
  const hit = () => caches.open(cache).then(c => c.match(key))
  try {
    const first = await Promise.race([net, timeout(SLOW)])
    if (first) return first
    const old = await hit()
    if (old) { e.waitUntil(net.catch(() => {})); return old }
    return await net
  } catch {
    const old = await hit()
    if (old) return old
    throw new Error('offline')
  }
}

async function cacheFirst(req, cache, key) {
  const old = await caches.open(cache).then(c => c.match(key))
  if (old) return old
  const r = await fetch(req)
  await put(cache, key, r)
  return r
}

const OFF = () => new Response(JSON.stringify({ detail: 'Нет сети. Это действие заработает, когда планшет снова будет онлайн.', offline: true }),
  { status: 503, headers: { 'Content-Type': 'application/json; charset=utf-8' } })

self.addEventListener('fetch', e => {
  const req = e.request
  if (req.method !== 'GET') return
  const u = new URL(req.url)
  const fresh = req.headers.get('X-AG-Refresh') === '1'   // «Скачать для работы без сети» — обновить копию, а не взять старую

  if (u.origin !== location.origin) {
    // библиотеки КП и шрифты: адреса с версией не меняются — кэш первым
    if (/^(cdnjs\.cloudflare\.com|fonts\.googleapis\.com|fonts\.gstatic\.com|cdn\.jsdelivr\.net|unpkg\.com|telegram\.org)$/.test(u.hostname))
      e.respondWith(cacheFirst(req, EXT, req.url).catch(() => Response.error()))
    return
  }

  // окно приложения (не фреймы мест /api/p/…: они тоже «навигация», но кэшируются как место)
  if (req.mode === 'navigate' && !u.pathname.startsWith('/api/')) {
    e.respondWith(netFirst(e, req, SHELL, '/').catch(async () => (await caches.open(SHELL).then(c => c.match('/'))) || Response.error()))
    return
  }
  if (u.pathname.startsWith('/assets/')) { e.respondWith(cacheFirst(req, SHELL, u.pathname).catch(() => Response.error())); return }

  if (u.pathname.startsWith('/api/')) {
    if (req.headers.get('range')) return                       // видео кусками — мимо кэша
    if (/\/(content|_dl\/|stream|upload)/.test(u.pathname)) return
    if (u.pathname === '/api/shifts/open') return              // «идёт ли смена» — только живой ответ: копия открывала вчерашнюю смену (23.12)
    const pk = placeKey(u)
    if (pk) {
      const file = !/\/(index\.html|_db\/.*|_list)$/.test(pk)
      e.respondWith((file && !fresh ? cacheFirst(req, DATA, pk) : netFirst(e, req, DATA, pk)).catch(() => OFF()))
      return
    }
    const cat = u.pathname.match(/^\/api\/catalogs\/(\d+)\/pdf$/)
    if (cat) { e.respondWith((fresh ? netFirst(e, req, DATA, u.pathname) : cacheFirst(req, DATA, u.pathname)).catch(() => OFF())); return }
    const key = PLAIN.test(u.pathname) ? u.pathname : u.pathname + u.search
    e.respondWith(netFirst(e, req, DATA, key).catch(() => OFF()))
    return
  }
  // иконки, картинки брифа, kit — копия первой
  e.respondWith(cacheFirst(req, SHELL, u.pathname + u.search).catch(() => fetch(req)))
})

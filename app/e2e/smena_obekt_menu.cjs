// Маликов 23.12 (обращение №39): «Выбираю смену Косшы, отображается Якудза. Нижняя плашка вечно скачет, иногда пропадает».
// Проверка: 1) карточка объекта всегда от выбранного объекта, даже если ответ по прежнему пришёл позже или не пришёл;
// 2) пока не ясно, идёт ли смена, форму «Начать» не показываем — иначе экран перескакивал на другой объект;
// 3) копия ответа «идёт смена» из памяти телефона (sw.js) не открывает вчерашнюю смену на слабой сети;
// 4) лента меню стоит там, куда её пролистали, страница не дёргается; 5) в Telegram окно раскрыто, свайп его не тянет.
// Запуск как smena_svernul.cjs.
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const assert = require('assert')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const shots = process.env.SHOTS || '/var/tmp'
const sql = q => execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -tAc "${q}"`).toString().trim()
const ID = 2390, YAK = 1752, KOS = 1711
const wait = ms => new Promise(r => setTimeout(r, ms))
const bad = []
const check = async (name, f) => { try { await f(); console.log('ok  ', name) } catch (e) { bad.push(name); console.log('FAIL', name, '—', String(e.message).split('\n')[0]) } }

async function page(b, sw) {
  const ctx = await b.newContext({ viewport: { width: 390, height: 780 }, deviceScaleFactor: 2, hasTouch: true, serviceWorkers: sw ? 'allow' : 'block' })
  const p = await ctx.newPage()
  await p.addInitScript(d => { window.tgCalls = []; const f = n => () => window.tgCalls.push(n)
    window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Владимир' } }, ready() {}, isVersionAtLeast: () => true,
      expand: f('expand'), disableVerticalSwipes: f('disableVerticalSwipes') } } }, sign(ID))
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  return { p, ctx }
}
const URL_ = 'http://127.0.0.1:4173/'
const toShift = p => p.locator('nav').getByRole('button', { name: 'Смена', exact: true }).click()

;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'HEAD' })
  await call(ID, '/register', { full_name: 'Владимир Тестов' })
  const me = +sql(`SELECT id FROM people WHERE tg_id=${ID}`)
  await call(1000, `/people/${me}`, { role_code: 'artist_pro', zones: ['mural'] })
  sql(`UPDATE people SET profile_at=now() WHERE id=${me}`)
  for (const [id, t, c] of [[YAK, 'Якудза e2e', 'Астана'], [KOS, 'Школа Косшы e2e', 'Косшы']]) {
    sql(`INSERT INTO objects (id, title, city, bitrix_stage, level, area_m2, drive_folder) VALUES (${id}, '${t}', '${c}', 'UC_AV00QK', 'medium', 60, 'deal-${id}') ON CONFLICT (id) DO NOTHING`)
    sql(`INSERT INTO object_crew (object_id, person_id) VALUES (${id}, ${me}) ON CONFLICT DO NOTHING`)
  }
  sql(`UPDATE shifts SET status='cancelled' WHERE person_id=${me} AND status='open'`)

  const card = p => p.locator('.live-card h2').allInnerTexts()
  await check('карточка не от прежнего объекта, пока грузится новая', async () => {
    const { p, ctx } = await page(b)
    await p.route(`**/api/work/object/${KOS}?*`, async r => { await wait(3000); await r.continue() })
    await p.goto(URL_); await toShift(p)
    await p.locator('.live-card h2', { hasText: 'Якудза' }).waitFor()
    await p.locator('.objpick button', { hasText: 'Косшы' }).click(); await wait(500)
    await p.screenshot({ path: `${shots}/obekt-1-gruzitsya.png` })
    const now = await card(p); await p.locator('.live-card h2', { hasText: 'Косшы' }).waitFor()
    await ctx.close(); assert.ok(!now.some(t => t.includes('Якудза')), 'выбран Косшы, показано: ' + now)
  })
  await check('поздний ответ по прежнему объекту не подменяет выбранный', async () => {
    const { p, ctx } = await page(b)
    await p.route(`**/api/work/object/${YAK}?*`, async r => { await wait(2500); await r.continue() })
    await p.goto(URL_); await toShift(p)
    await p.locator('.objpick button', { hasText: 'Косшы' }).click()
    await p.locator('.live-card h2', { hasText: 'Косшы' }).waitFor(); await wait(3500)
    await p.screenshot({ path: `${shots}/obekt-2-pozdnii.png` })
    const now = await card(p); await ctx.close(); assert.deepEqual(now, ['Школа Косшы e2e'])
  })

  await check('форма «Начать» ждёт ответа, идёт ли смена', async () => {
    const { p, ctx } = await page(b)
    await p.route('**/api/shifts/open', async r => { await wait(2500); await r.continue() })
    await p.goto(URL_); await toShift(p); await wait(1200)
    const n = await p.locator('.objpick').count()
    await p.locator('.objpick').waitFor(); await ctx.close(); assert.equal(n, 0, 'выбор объекта показан до ответа')
  })
  await check('вчерашняя копия «смена идёт» не всплывает на слабой сети', async () => {
    const { p, ctx } = await page(b, true)
    await p.goto(URL_); await p.evaluate(() => navigator.serviceWorker.ready); await p.reload(); await toShift(p); await wait(1000)
    await p.evaluate(async id => (await caches.open('ag-data-v1')).put('/api/shifts/open', new Response(JSON.stringify({ shift: {
      client_uid: '11111111-1111-4111-8111-111111111111', object_id: id, object_title: 'Якудза e2e', zone_code: 'mural', role_code: 'artist_pro', started_at: new Date(Date.now() - 864e5).toISOString() } }),
      { headers: { 'Content-Type': 'application/json' } })), YAK)
    await ctx.route('**/api/shifts/open', async r => { await wait(7000); await r.continue().catch(() => {}) })
    await p.reload(); await toShift(p); await wait(6000)
    const n = await p.getByText('Смена идёт').count(); await ctx.close(); assert.equal(n, 0, 'показана вчерашняя смена')
  })

  await check('лента меню стоит там, куда пролистали', async () => {
    const { p, ctx } = await page(b)
    await p.goto(URL_); await toShift(p); await p.locator('.objpick').waitFor(); await wait(500)
    const nav = p.locator('nav.scroll'); await nav.waitFor()
    const got = []
    for (const x of [40, 90, 9999]) { await nav.evaluate((n, x) => { n.scrollLeft = x }, x); await wait(400); got.push(await nav.evaluate(n => [n.scrollLeft, n.scrollWidth - n.clientWidth])) }
    await p.screenshot({ path: `${shots}/menu-1-prolistano.png` })
    const [end, max] = got[2]; await ctx.close(); assert.ok(max > 60 && Math.abs(end - max) < 2, 'лента уехала назад: ' + JSON.stringify(got))
  })
  await check('меню не дёргает страницу (scrollIntoView не зовётся на перерисовках)', async () => {
    const { p, ctx } = await page(b)
    await p.addInitScript(() => { window.siv = 0; const f = Element.prototype.scrollIntoView; Element.prototype.scrollIntoView = function (...a) { if (this.closest('nav')) window.siv++; return f.apply(this, a) } })
    await p.goto(URL_); await toShift(p); await p.locator('.objpick').waitFor(); await wait(1500)
    const n = await p.evaluate(() => window.siv); await ctx.close(); assert.equal(n, 0, 'вызовов: ' + n)
  })
  await check('открытая вкладка сама встаёт в поле зрения, меню у нижнего края', async () => {
    const { p, ctx } = await page(b)
    await p.goto(URL_); await toShift(p); await p.locator('.objpick').waitFor()
    await p.locator('nav').getByRole('button', { name: 'Чат', exact: true }).click(); await wait(600)
    await p.reload(); await p.locator('nav button.on', { hasText: 'Чат' }).waitFor(); await wait(600)
    const r = await p.evaluate(() => { const n = document.querySelector('nav').getBoundingClientRect(), b = document.querySelector('nav button.on').getBoundingClientRect(); return { l: b.left, r: b.right, nb: n.bottom, h: innerHeight, w: innerWidth } })
    await ctx.close(); assert.ok(r.l >= 0 && r.r <= r.w + 1 && Math.abs(r.nb - r.h) < 1, JSON.stringify(r))
  })
  await check('Telegram: окно раскрыто, свайп вниз его не тянет', async () => {
    const { p, ctx } = await page(b)
    await p.goto(URL_); await p.locator('nav').waitFor()
    const c = await p.evaluate(() => window.tgCalls); await ctx.close(); assert.deepEqual([...new Set(c)].sort(), ['disableVerticalSwipes', 'expand'])
  })
  await b.close()
  if (bad.length) { console.error('не прошло:', bad.length); process.exit(1) }
  console.log('ok: объект смены и нижнее меню')
})().catch(e => { console.error(e); process.exit(1) })

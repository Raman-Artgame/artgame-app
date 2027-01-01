// «Правила игры» с условиями оплаты (HEAD 05.12: «зашёл к Глебу и не увидел эту историю»):
// HEAD — «Команда» → человек → «Правила игры и оплата»; сотрудник — «Кабинет» → «Правила игры» → «Как тебе платят».
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const fs = require('fs')
const assert = require('assert')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const shots = process.env.SHOTS || '/mnt/project-files/app-core/screens/2026-12-05-pravila-oplata'
fs.mkdirSync(shots, { recursive: true })
const psql = q => execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -q`, { input: q })
const fits = async (p, what) => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), `${what}: ничего не уезжает вбок`)
// ключи «Значений» как в таблице на 05.12 (с датой «Изменено»)
const V = { 'shift.hours': 10, 'pay.design.lead.month': 300000, 'pay.design.norm_units': 15, 'pay.design.unit_over': 10000, 'pay.design.catalog': 5000,
  'pay.design.ext_pct': 30, 'pay.design.ext_own_pct': 40, 'design.unit.xs': '0,5', 'design.unit.s': 1, 'design.unit.m': 2, 'design.unit.l': 4, 'design.unit.xl': 8,
  'pay.final_day': 5, 'pay.artist.shift': 15000, 'pay.artist.hour': 1500 }

async function open(b, id, width = 390) {
  const ctx = await b.newContext({ viewport: { width, height: width > 500 ? 900 : 844 }, deviceScaleFactor: 2 })
  const p = await ctx.newPage()
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
  await p.addInitScript(() => { try { sessionStorage.setItem('artgame.team.v', 'people') } catch { /* */ } })
  await p.goto('http://127.0.0.1:4173/')
  return p
}
async function tab(p, name) {
  const nav = p.locator('nav')
  const re = new RegExp(`^${name}\\s*\\d*$`)
  await nav.locator('button').first().waitFor()
  if (await nav.getByRole('button', { name: re }).waitFor({ timeout: 1500 }).then(() => true, () => false)) return nav.getByRole('button', { name: re }).click()
  await nav.locator('button').last().click()
  await p.locator('.sheetbox').getByRole('button', { name, exact: true }).click()
}

async function openDept(p, name) {   // плашка отдела: нижнее меню может закрыть её — сначала прокрутить к середине
  const d = p.locator('.dept', { hasText: name }).last()
  await d.evaluate(el => el.scrollIntoView({ block: 'center' }))
  await d.locator('.head').first().click()
  await d.locator('.person').first().waitFor()
}

;(async () => {
  const vals = Object.fromEntries(Object.entries(V).map(([k, v]) => [k, { value: String(v), status: 'Утверждено', who: 'head', changed: k.startsWith('pay.design') ? '' : '03.11.2026' }]))
  psql(`INSERT INTO constants_versions (checksum, values) VALUES (md5(random()::text), '${JSON.stringify(vals)}');`)
  await call(1000, '/register', { full_name: 'HEAD' })
  const g = await call(7301, '/register', { full_name: 'Глеб Фокин' })
  await call(1000, `/people/${g.id}`, { role_code: 'lead_designer', zones: ['design'] })
  const b = await chromium.launch()

  // HEAD: «Команда» → Дизайн → Глеб → «Правила игры и оплата»
  const h = await open(b, 1000)
  await tab(h, 'Команда')
  await openDept(h, 'Дизайн')
  await h.locator('.person', { hasText: 'Глеб Фокин' }).locator('.prow').click()
  await h.locator('.tmset .tmhead').click()   // HEAD 08.12: настройки — внизу карточки
  await h.getByRole('button', { name: 'Правила игры и оплата' }).click()
  const pay = h.locator('.person', { hasText: 'Глеб Фокин' }).locator('.card.duty.payrules')
  await pay.locator('.payex-total').waitFor()
  const t = (await pay.innerText()).replace(/ /g, ' ')
  assert.ok(t.includes('Как тебе платят') && t.includes('300 000 ₸') && t.includes('340 000 ₸') && /По константам от \d\d\.\d\d\.2026/.test(t), t)
  assert.ok((await h.locator('.person', { hasText: 'Глеб Фокин' }).innerText()).includes('Правила игры · Главный дизайнер'), 'правила роли видны HEAD')
  await fits(h, 'HEAD, карточка Глеба')
  await h.locator('.person', { hasText: 'Глеб Фокин' }).locator('.card.duty').first().screenshot({ path: `${shots}/1-head-gleb-pravila.png` })
  await pay.screenshot({ path: `${shots}/2-head-gleb-oplata.png` })

  // Глеб у себя: «Кабинет» → «Правила игры» → «Как тебе платят»
  const me = await open(b, 7301)
  await tab(me, 'Кабинет')
  await me.locator('.dutyfold .head').first().click()
  const mine = me.locator('.dutyfold .card.duty.payrules')
  await mine.locator('.payex-total').waitFor()
  assert.ok((await mine.innerText()).replace(/ /g, ' ').includes('340 000 ₸'))
  await fits(me, 'Глеб, Кабинет')
  await mine.screenshot({ path: `${shots}/3-gleb-kabinet-oplata.png` })
  // чужую роль сотрудник не видит
  const r = await fetch(API + '/payrules?role=mop', { headers: { 'X-Telegram-Init-Data': sign(7301) } })
  assert.strictEqual(r.status, 403)
  // компьютер
  const pc = await open(b, 1000, 1440)
  await tab(pc, 'Команда')
  await openDept(pc, 'Дизайн')
  await pc.locator('.person', { hasText: 'Глеб Фокин' }).locator('.prow').click()
  await pc.locator('.tmset .tmhead').click()
  await pc.getByRole('button', { name: 'Правила игры и оплата' }).click()
  await pc.locator('.card.duty.payrules .payex-total').waitFor()
  await fits(pc, 'HEAD на компьютере')
  await pc.locator('.person', { hasText: 'Глеб Фокин' }).screenshot({ path: `${shots}/4-pk-head-gleb.png` })
  await b.close()
  console.log('pravila_oplata ok')
})().catch(e => { console.error(e); process.exit(1) })

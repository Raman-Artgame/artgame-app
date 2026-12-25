// Куратор ГИП — не только Главный/Про/Мастер печати (HEAD 05.12: «меня, Диму и Анну Тарапату»): галочка в «Команде»,
// человек появляется в списке «ГИП проекта», у МОП-куратора — «Мои объекты» и «Проверка».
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
const psql = q => execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -qc "${q}"`)
const fits = async (p, what) => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), `${what}: ничего не уезжает вбок`)

async function open(b, id) {
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 })
  const p = await ctx.newPage()
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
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
const person = async (h, name) => {
  const r = h.locator('.person', { hasText: name }).first()
  // HEAD 08.12: карточка человека на весь экран — вернуться к списку, если открыт другой
  if (await h.locator('.tmcard').count() && !(await h.locator('.tmcard', { hasText: name }).count())) await h.locator('.tmback').click()
  if (!(await h.locator('.tmcard').count())) await h.locator('.dept').first().waitFor()
  if (!(await r.locator('.pedit').count())) {
    if (!(await h.locator('.tmcard').count())) {
      if (!(await r.count())) await h.locator('.dept', { hasText: name }).first().locator('.head').click()
      await h.locator('.prow', { hasText: name }).first().click()
      await h.locator('.tmcard').waitFor()
    }
    if (!(await r.locator('.pedit').count())) await h.locator('.tmset .tmhead').click()   // «Настройки HEAD» внизу карточки
  }
  await r.locator('.pedit').waitFor()
  return r
}

;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'HEAD' })
  await call(2001, '/register', { full_name: 'Ержан Главный' })
  psql("UPDATE people SET status='active', role_code='lead_artist' WHERE tg_id=2001")
  const a = await call(7100, '/register', { full_name: 'Анна Тарапата' })
  await call(1000, `/people/${a.id}`, { role_code: 'mop' })
  psql("INSERT INTO objects (id, title, city, bitrix_stage) VALUES (1700, 'Школа', 'Шымкент', 'UC_AV00QK') ON CONFLICT (id) DO NOTHING")

  const h = await open(b, 1000)
  await tab(h, 'Команда')
  const r = await person(h, 'Анна')
  const box = r.locator('label', { hasText: 'Может быть куратором ГИП' })
  await box.scrollIntoViewIfNeeded()
  await box.locator('input').click()
  await h.waitForFunction(id => fetch('/api/people', { headers: { 'X-Telegram-Init-Data': window.Telegram.WebApp.initData } })
    .then(r => r.json()).then(l => l.find(x => x.id === id)?.can_gip), a.id)
  await fits(h, 'Команда — галочка'); await box.screenshot({ path: `${shots}/gip-galochka.png` })

  await tab(h, 'Проекты')
  await h.locator('.pcard', { hasText: '1700' }).first().click()
  const sel = h.locator('.gippick select').first()
  await sel.scrollIntoViewIfNeeded()
  await h.locator('.gippick select:not([disabled])').first().waitFor()
  const opts = await sel.evaluate(e => [...e.options].map(o => o.textContent))
  assert.deepStrictEqual(opts, ['— не назначен —', 'Ержан Главный · Главный художник', 'Анна Тарапата · МОП'], opts.join(' | '))
  await sel.selectOption({ label: 'Анна Тарапата · МОП' })
  await h.getByText(/ГИП — Анна Тарапата/).waitFor()
  await fits(h, 'карточка проекта'); await h.locator('.gippick').screenshot({ path: `${shots}/gip-anna-vybrana.png` })

  const an = await open(b, 7100)
  await tab(an, 'Мои объекты')
  await an.getByText(/№ 1700 · Школа/).waitFor()
  await fits(an, 'Мои объекты МОП'); await an.screenshot({ path: `${shots}/gip-anna-moi-obekty.png` })
  await tab(an, 'Проверка')
  await an.locator('.card').first().waitFor()
  console.log('kurator_gip: ok')
  await b.close()
})().catch(e => { console.error(e); process.exit(1) })

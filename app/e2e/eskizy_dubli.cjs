// Малика 10.12: «Хотелось бы убрать лишние дублированные эскизы. Из-за долгой загрузки не было видно, загружает ли он файл —
// я один эскиз несколько раз добавила». Проверяем: пока эскиз грузится — видно ход и кнопка заблокирована; тот же файл второй раз
// не добавляется; лишний эскиз дизайнер убирает сам (✕ → «Убрать?»), эскиз «В работу» — только после «Снять».
// API — e2e/fake_api.py; экран — vite preview :4173.
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const assert = require('assert')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const raw = async (path, body) => (await fetch(API + path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })).json()
const shots = process.env.SHOTS || '/var/tmp'
let n = 0

async function open(b, id) {
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 })
  const p = await ctx.newPage()
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
  // Google отвечает медленно — как у Малики; id файла каждый раз новый
  await p.route('https://upload.example/**', async r => { await new Promise(ok => setTimeout(ok, 2500)); r.fulfill({ contentType: 'application/json', body: JSON.stringify({ id: 'drvBIG0000' + String(++n).padStart(4, '0') }) }) })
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

;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'HEAD' })
  const ids = {}
  for (const [tg, name, role, zones, bxu] of [[6000, 'Ануар', 'mop', ['sales'], 4565], [7100, 'Малика', 'designer_asst', ['design'], 4693]]) {
    ids[tg] = (await call(tg, '/register', { full_name: name })).id
    await call(1000, `/people/${ids[tg]}`, { role_code: role, zones, ...(bxu ? { bitrix_user_id: bxu } : {}) })
  }
  await raw('/_e2e/deal/1777', { STAGE_ID: 'FINAL_INVOICE', ASSIGNED_BY_ID: '4565', TITLE: 'Детский сад Балапан' })
  const t = await call(6000, '/bx/deals/1777/design-tasks', { title: 'Детская, стена у окна', deadline: '2027-01-20' })
  assert.ok(t.id, 'задача на дизайн поставлена: ' + JSON.stringify(t).slice(0, 200))

  const d = await open(b, 7100)
  await tab(d, 'Дизайн')
  await d.locator('.dtstage .dtrow', { hasText: 'Детская' }).click()
  await d.locator('.sheetbox').getByRole('button', { name: 'Беру в работу' }).click()
  await d.waitForFunction(() => document.querySelector('.sheetbox select')?.value === 'work')
  const file = { name: 'Детская вариант 1@100x.png', mimeType: 'image/png', buffer: Buffer.from('PNG-DATA-1') }
  const inp = d.locator('.sheetbox label.photo input[type=file]')

  // 1. Пока грузится — видно «Загружаю…», полоска, кнопка заблокирована
  await inp.setInputFiles(file)
  const lbl = d.locator('.sheetbox label.photo.upbusy')
  await lbl.waitFor()
  assert.match(await lbl.textContent(), /Загружаю: Детская вариант 1@100x\.png/)
  assert.ok(await inp.isDisabled(), 'повторно нажать нельзя, пока грузится')
  assert.ok(await d.locator('.sheetbox .upbar').count(), 'полоска загрузки')
  await d.locator('.sheetbox', { hasText: 'не нажимай ещё раз' }).waitFor()
  await lbl.scrollIntoViewIfNeeded()
  await d.screenshot({ path: `${shots}/dubli-1-gruzitsya.png` })
  await d.locator('.sheetbox .mitem', { hasText: 'Детская вариант 1' }).waitFor()
  await lbl.waitFor({ state: 'detached' })
  assert.ok(!(await inp.isDisabled()), 'после загрузки кнопка снова работает')
  await d.locator('.sheetbox', { hasText: '«Детская вариант 1@100x.png» загружен ✓' }).waitFor()

  // 2. Тот же файл ещё раз — второй не появляется
  await inp.setInputFiles(file)
  await d.locator('.sheetbox', { hasText: 'уже есть — второй раз не добавлен' }).waitFor()
  assert.strictEqual(await d.locator('.sheetbox .mitem').count(), 1, 'дубль не добавился')

  // 3. Старый дубль (до 10.12 сервер их пропускал) — убрать самой: ✕ → «Убрать?»
  await inp.setInputFiles({ ...file, name: 'Детская вариант 1 (2)@100x.png' })
  await d.locator('.sheetbox .mitem', { hasText: 'Детская вариант 1 (2)' }).waitFor()
  await d.locator('.sheetbox', { hasText: '✕ — убрать лишний эскиз' }).waitFor()
  const dup = d.locator('.sheetbox .mitem', { hasText: 'Детская вариант 1 (2)' })
  await dup.getByRole('button', { name: 'Убрать лишний эскиз' }).click()
  await dup.getByRole('button', { name: 'Убрать?' }).waitFor()
  await dup.scrollIntoViewIfNeeded()
  await d.screenshot({ path: `${shots}/dubli-2-ubrat.png` })
  await dup.getByRole('button', { name: 'Убрать?' }).click()
  await dup.waitFor({ state: 'detached' })
  await d.locator('.sheetbox', { hasText: 'убран. На Диске файл остался' }).waitFor()
  assert.strictEqual(await d.locator('.sheetbox .mitem').count(), 1)
  await d.screenshot({ path: `${shots}/dubli-3-ubran.png` })

  // 4. Эскиз «В работу» не убрать — у него ✕ нет, пока не «Снять»
  const one = d.locator('.sheetbox .mitem').first()
  await one.getByRole('button', { name: 'В работу' }).click()
  await one.getByRole('button', { name: 'Снять' }).waitFor()
  assert.strictEqual(await one.getByRole('button', { name: 'Убрать лишний эскиз' }).count(), 0, 'эскиз в работе не убрать')
  await one.getByRole('button', { name: 'Снять' }).click()
  await one.getByRole('button', { name: 'Убрать лишний эскиз' }).waitFor()

  // 5. МОП в карточке сделки видит один эскиз
  const files = await call(6000, '/objects/1777/files?kind=design')
  assert.strictEqual(files.length, 1, 'у всех остался один эскиз')
  assert.ok(await d.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), 'ничего не уезжает вбок')
  console.log('eskizy_dubli: ok')
  await b.close()
})().catch(e => { console.error(e); process.exit(1) })

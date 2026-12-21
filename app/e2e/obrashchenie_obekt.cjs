// Сквозной тест (HEAD 21.12): «Ошибка в смене» — не тот объект. Случай Кая: дорога записана на «ШКОЛА КОСШЫ», а была в Экибастуз.
// Сотрудник в «Мои» → «Ошибка? Обращение» → «не тот объект? выбрать верный»; HEAD видит «объект: было → стало», ✓ — смена переезжает.
// Неизменённые поля в обращении больше не показываются. API — e2e/fake_api.py. Ширина iPhone.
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
const psql = q => execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -tAc "${q}"`).toString().trim()

async function open(b, id) {
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 })
  const p = await ctx.newPage()
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
  await p.goto('http://127.0.0.1:4173/')
  await p.locator('nav').waitFor()
  return p
}
async function tab(p, name) {
  const nav = p.locator('nav')
  const btn = nav.locator('button', { hasText: new RegExp(`^${name}\\d*$`) })
  if (await btn.waitFor({ timeout: 2000 }).then(() => true, () => false)) return btn.click()
  await nav.locator('button').last().click()   // «Ещё»
  await p.locator('.sheetbox').getByRole('button', { name, exact: true }).click()
}

;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'Раман HEAD' })
  const k = (await call(6700, '/register', { full_name: 'Кай Шокур' })).id
  await call(1000, `/people/${k}`, { role_code: 'artist', zones: ['mural'] })
  psql("INSERT INTO objects (id, title, city, bitrix_stage, status) VALUES (1711, 'ШКОЛА КОСШЫ', 'Косшы', 'UC_AV00QK', 'active') ON CONFLICT (id) DO NOTHING")
  psql("INSERT INTO objects (id, title, city, bitrix_stage, status) VALUES (1720, 'ЭКИБАСТУЗ ШКОЛА', 'Экибастуз', 'UC_AV00QK', 'active') ON CONFLICT (id) DO NOTHING")
  // смена вчера, уже на проверке (окно «Прошлой смены» в e2e закрыто — кладём в базу)
  const s = { id: psql(`INSERT INTO shifts (client_uid, person_id, object_id, zone_code, started_at, ended_at, status, work_done, submitted_at)
    VALUES (gen_random_uuid(), ${k}, 1711, 'mural', now() - interval '1 day', now() - interval '14 hours', 'submitted', 'Грунт стены', now()) RETURNING id`).split('\n')[0] }

  const w = await open(b, 6700)
  await tab(w, 'Кабинет')
  let row = w.locator('.row', { hasText: 'ШКОЛА КОСШЫ' }).first(); await row.waitFor()
  await row.getByText('Ошибка? Обращение').click()
  await row.getByText('не тот объект? выбрать верный').click()
  await row.locator('.objsearch input').fill('экибастуз')
  await row.locator('.movelist button', { hasText: '№1720' }).click()
  await row.locator('.movepick', { hasText: 'ЭКИБАСТУЗ ШКОЛА' }).waitFor()
  await row.locator('textarea').last().fill('Не школа Косшы, а Экибастуз')
  await row.scrollIntoViewIfNeeded(); await w.screenshot({ path: `${shots}/obekt-1-sotrudnik.png` })
  await row.getByRole('button', { name: 'Отправить' }).click()
  await w.getByText('Обращение ушло').waitFor()
  assert.equal(psql(`SELECT object_id FROM shifts WHERE id=${s.id}`), '1711')   // до ✓ HEAD смена не меняется

  const h = await open(b, 1000)
  await tab(h, 'Проверка')
  await h.locator('.revsec button', { hasText: 'Правки' }).click()
  row = h.locator('.row', { hasText: 'Кай Шокур' }).first(); await row.waitFor()
  await row.getByText(/объект: №1711 · ШКОЛА КОСШЫ → №1720 · ЭКИБАСТУЗ ШКОЛА/).waitFor()
  const txt = await row.textContent()
  assert.ok(!/сделал:|начало:|часов:/.test(txt), 'неизменённые поля не показываем: ' + txt)
  assert.ok(txt.includes('Перенести на другой проект'), 'у «ошибки в смене» есть перенос HEAD')
  await row.scrollIntoViewIfNeeded(); await h.screenshot({ path: `${shots}/obekt-2-head.png` })
  await row.locator('.seg button', { hasText: '✓' }).click()
  await h.getByText('Кай Шокур').waitFor({ state: 'detached' })
  assert.equal(psql(`SELECT object_id||'/'||status FROM shifts WHERE id=${s.id}`), '1720/approved')
  assert.equal(psql("SELECT count(*) FROM audit_log WHERE action='shift_move'"), '1')
  const noSide = await h.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)
  assert.ok(noSide, 'нет прокрутки вбок')
  console.log('OK appeal object fix')
  await b.close()
})().catch(e => { console.error(e); process.exit(1) })

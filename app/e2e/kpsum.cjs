// Сумма из файла КП — только с «да» HEAD (HEAD 04.12: «по старым там могли быть другие суммы давай это утвердим»).
// На Пульте строка «Сумма из КП — записать в сделку?», раскрывается: стадия, сумма из КП, своя сумма, «Записать» / «Не записывать».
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
const DB = process.env.ARTGAME_DATABASE_URL || 'postgresql://t:t@localhost/e2e'

;(async () => {
  await call(1000, '/register', { full_name: 'HEAD' })
  execSync(`psql ${DB} -qc "INSERT INTO kp_sum_asks (deal_id,title,stage,total,source,note) VALUES
    (1223,'1223 · ОРЛОВСКИЕ БАНИ — АСТАНА','UC_VZFPUP',1310000,'file','файл КП № 1'),
    (1717,'1717 · JANYM SOUL — АСТАНА','UC_AV00QK',845000,'file','файл КП') ON CONFLICT DO NOTHING"`)
  const b = await chromium.launch()
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 })
  const p = await ctx.newPage()
  const d = sign(1000)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
  await p.goto('http://127.0.0.1:4173/')
  const row = p.locator('.qrow', { hasText: 'Сумма из КП — записать в сделку? 2' })
  await row.waitFor()
  await row.click()
  const box = p.locator('.crewask', { hasText: '№ 1717' })
  await box.getByText('уже в работе').waitFor()
  await box.scrollIntoViewIfNeeded()
  assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), 'нет прокрутки вбок')
  await p.screenshot({ path: `${shots}/kpsum-1-pult.png` })
  await box.locator('input').fill('800000')
  await box.getByRole('button', { name: 'Записать свою сумму' }).waitFor()
  await p.screenshot({ path: `${shots}/kpsum-2-svoya.png` })
  await p.locator('.crewask', { hasText: '№ 1223' }).getByRole('button', { name: 'Не записывать' }).click()
  await p.locator('.qrow', { hasText: 'Сумма из КП — записать в сделку? 1' }).waitFor()
  console.log('kpsum ok')
  await b.close()
})().catch(e => { console.error(e); process.exit(1) })

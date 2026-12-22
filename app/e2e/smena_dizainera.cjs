// HEAD 22.12: «почему у дизайнера смена выглядит как у художника?» — дизайнер без зоны «Дизайн» видит «Рабочий день», не стену и м².
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const assert = require('assert')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const call = async (id, path, body) => (await fetch('http://127.0.0.1:8100/api' + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()

;(async () => {
  await call(1000, '/register', { full_name: 'HEAD' })
  const g = await call(7320, '/register', { full_name: 'Дизайнер Тестов' })
  await call(1000, `/people/${g.id}`, { role_code: 'designer_asst', zones: ['mural'] })
  const b = await chromium.launch()
  const p = await (await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 })).newPage()
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, sign(7320))
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
  await p.goto('http://127.0.0.1:4173/')
  await p.locator('nav').getByRole('button', { name: 'Смена' }).click()
  if (process.env.SHOTS) { await p.waitForTimeout(1500); await p.screenshot({ path: `${process.env.SHOTS}/smena-dizainera.png` }) }
  await p.getByRole('button', { name: 'Начать рабочий день' }).waitFor({ timeout: 8000 })
  assert.strictEqual(await p.getByText('общим планом').count(), 0, 'дизайнеру — без съёмки стены')
  const cab = p.locator('nav').getByRole('button', { name: 'Кабинет' })
  if (await cab.count()) await cab.click()
  else { await p.locator('nav button').last().click(); await p.locator('.sheetbox').getByRole('button', { name: 'Кабинет', exact: true }).click() }
  await p.getByRole('button', { name: 'Не внёс вовремя' }).click()
  await p.getByText('Почему не внёс вовремя').waitFor()
  await p.getByRole('button', { name: 'Рабочий день', exact: true }).waitFor()
  assert.strictEqual(await p.getByText('Сделано, м²').count(), 0, 'дизайнеру — без м² и в «Не внёс вовремя»')
  assert.strictEqual(await p.getByRole('button', { name: 'На объекте' }).count(), 0)
  await b.close()
  console.log('smena_dizainera ok')
})().catch(e => { console.error(e); process.exit(1) })

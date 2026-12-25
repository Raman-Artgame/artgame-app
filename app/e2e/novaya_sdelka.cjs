// «+ Сделка» во вкладке «Сделки» (HEAD 30.11 «а мы не можем сразу сделку создать без лида?»): одна форма → сделка открыта.
// Лид в Битриксе заводится за кадром и сразу переводится в сделку. Номер уже есть — сначала показываем, чей.
// API — подменённый Битрикс (fake_api), экран — vite preview :4173, ширина iPhone и компьютер.
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const assert = require('assert')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const bxCalls = async () => (await fetch(API + '/_e2e/bx_calls')).json()
const shots = process.env.SHOTS || '/var/tmp'
const noScroll = async p => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), 'нет прокрутки вбок')

async function open(b, id, viewport = { width: 390, height: 844 }) {
  const ctx = await b.newContext({ viewport, deviceScaleFactor: 2 })
  const p = await ctx.newPage()
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
  await p.goto('http://127.0.0.1:4173/')
  return p
}
async function fill(sh, phone) {
  await sh.locator('.newdeal').waitFor()
  await sh.locator('label', { hasText: 'Имя клиента' }).locator('input').fill('Айгерим')
  await sh.locator('label', { hasText: 'Телефон' }).locator('input').fill(phone)
  await sh.locator('input[placeholder^="Что за место"]').fill('Кофейня Daily')
  await sh.locator('.citypick button', { hasText: 'Астана' }).click()
}

;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'HEAD' })
  const m = await call(6000, '/register', { full_name: 'Анна', phone: '+7 701 111 22 33' })
  await call(1000, `/people/${m.id}`, { role_code: 'mop', zones: ['sales'], bitrix_user_id: 4565 })

  // 1. Телефон: «Сделки» → «+ Сделка»; пока не всё заполнено — кнопка закрыта и сказано, чего не хватает
  const p = await open(b, 6000)
  await p.locator('nav').getByRole('button', { name: /^Сделки/ }).click()
  await p.getByRole('button', { name: '+ Сделка' }).click()
  const sh = p.locator('.sheetbox')
  await fill(sh, '8 701 555 44 33')
  const go = sh.getByRole('button', { name: 'Создать сделку' })
  assert.ok(await go.isDisabled(), 'без услуги — нельзя')
  assert.match(await sh.textContent(), /Заполните: услуга\./)
  await noScroll(p)
  await p.screenshot({ path: `${shots}/novaya-sdelka-1-forma.png` })
  await sh.locator('label', { hasText: 'Услуга' }).locator('select').selectOption({ index: 1 })
  await sh.locator('label', { hasText: 'Площадь' }).locator('input').fill('40')
  await go.scrollIntoViewIfNeeded()
  await p.screenshot({ path: `${shots}/novaya-sdelka-2-gotovo.png` })
  // номер уже есть (лид Даны) — показываем, ничего не пишем
  await go.click()
  await sh.getByText('Этот номер уже есть в Битриксе').waitFor()
  assert.match(await sh.textContent(), /Лид № 3001 · Дана/)
  assert.ok(!(await bxCalls()).some(x => x.method === 'crm.lead.add'), 'дубль — без записи')
  await p.screenshot({ path: `${shots}/novaya-sdelka-3-dubl.png` })
  await sh.getByRole('button', { name: 'Назад' }).click()
  // другой номер — сделка создана и открыта
  await sh.locator('label', { hasText: 'Телефон' }).locator('input').fill('+7 702 333 22 11')
  await go.click()
  await p.locator('.sheetbox').waitFor({ state: 'detached' })
  await p.locator('.hero .steps').waitFor()
  const calls = await bxCalls()
  const lead = calls.find(x => x.method === 'crm.lead.add'), deal = calls.find(x => x.method === 'crm.deal.add')
  assert.strictEqual(lead.params.fields.ASSIGNED_BY_ID, 4565)
  assert.strictEqual(deal.params.fields.TITLE, 'КОФЕЙНЯ DAILY — АСТАНА')
  assert.strictEqual(deal.params.fields.ASSIGNED_BY_ID, 4565)
  assert.strictEqual(deal.params.fields.SOURCE_ID, 'CALL')
  assert.ok(calls.some(x => x.method === 'crm.lead.update' && x.params.fields.STATUS_ID === 'CONVERTED'), 'лид за кадром переведён в сделку')
  await noScroll(p)
  await p.waitForTimeout(500)
  await p.screenshot({ path: `${shots}/novaya-sdelka-4-kartochka.png` })

  // 2. Компьютер: та же кнопка над канбаном
  const d = await open(b, 6000, { width: 1440, height: 900 })
  await d.getByRole('button', { name: /^Сделки/ }).first().click()
  await d.getByRole('button', { name: '+ Сделка' }).waitFor()
  await d.waitForTimeout(500)
  await d.screenshot({ path: `${shots}/novaya-sdelka-5-pk.png` })
  await d.getByRole('button', { name: '+ Сделка' }).click()
  await fill(d.locator('.sheetbox'), '+7 705 000 11 22')
  await d.screenshot({ path: `${shots}/novaya-sdelka-6-pk-forma.png` })
  console.log('novaya_sdelka ok')
  await b.close()
})().catch(e => { console.error(e); process.exit(1) })

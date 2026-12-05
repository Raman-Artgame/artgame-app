const { chromium } = require('playwright')
const { execSync } = require('child_process')
const assert = require('assert')
// «Что ответить» по смыслу (HEAD 30.11 «топорно… чтобы не писало хрень»): клиент отказался → метка «Клиент отказывается»,
// вежливый ответ и «Закрыть неуспешно» с уже выбранной причиной и словами клиента в комментарии; кнопка отказа — в шапке карточки.
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const bxCalls = async () => (await fetch(API + '/_e2e/bx_calls')).json()
const shots = process.env.SHOTS || '/var/tmp'

async function open(b, id, vp) {
  const ctx = await b.newContext({ viewport: vp, deviceScaleFactor: 2 })
  const p = await ctx.newPage()
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
  await p.goto('http://127.0.0.1:4173/')
  return p
}

const LOST = { intent: 'lost', label: 'Клиент отказывается', lose: true, reason: 'postponed', said: 'Здравствуйте, заказчик отменил проект',
  text: 'Понял, жаль. Спасибо, что сообщили! Если проект вернётся или появится новый — будем рады помочь, пишите в любое время.',
  next: 'Клиент отказался и назвал причину — закройте сделку неуспешно, причина уже выбрана.', source: 'context', handover: false,
  channel: 'whatsapp', chat: true, waiting_min: 12, can_send: false,
  last: [{ who: 'mop', text: 'Добрый день! Есть новости для нас?', at: new Date(Date.now() - 3 * 3600e3).toISOString() },
         { who: 'client', text: 'Здравствуйте, заказчик отменил проект', at: new Date(Date.now() - 12 * 60e3).toISOString() }] }

;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'HEAD' })
  const m = await call(6000, '/register', { full_name: 'Ануар Минкеев' })
  await call(1000, `/people/${m.id}`, { role_code: 'mop', zones: ['sales'], bitrix_user_id: 4565 })
  const p = await open(b, 6000, { width: 390, height: 844 })
  await p.route('**/api/bx/reply/deal/1601*', r => r.fulfill({ contentType: 'application/json', body: JSON.stringify(LOST) }))
  await p.locator('.bucket').first().waitFor()
  await p.locator('.bucket .qrow', { hasText: '№ 1601' }).first().locator('.qbtns button').first().click()
  await p.locator('.hero .steps').waitFor()
  // кнопка отказа — в шапке, на первом экране телефона (HEAD 30.11 «как тут закрыть сделку?»)
  const top = p.locator('.hero .dealtags').getByRole('button', { name: 'Закрыть неуспешно' })
  await top.waitFor()
  const bb = await top.boundingBox()
  assert.ok(bb.y < 400, '«Закрыть неуспешно» видна сразу: y=' + bb.y)
  assert.strictEqual(await p.locator('.hero .dealbtns').getByRole('button', { name: 'Закрыть неуспешно', exact: true }).count(), 0, 'без дубля внизу')
  const box = p.locator('.replybox')
  await box.locator('textarea').waitFor()
  assert.match(await box.textContent(), /Клиент отказывается/)
  assert.match(await box.locator('textarea').inputValue(), /^Понял, жаль/)
  assert.match(await box.textContent(), /Черновик по смыслу переписки/)
  await box.scrollIntoViewIfNeeded()
  await p.screenshot({ path: `${shots}/otvet-smysl-otkaz.png` })
  await box.locator('.losehint').getByRole('button', { name: 'Закрыть неуспешно' }).click()
  await p.locator('.sheetbox .chips button').first().waitFor()
  assert.match(await p.locator('.sheetbox .chips button.on').textContent(), /Передумал или отложил/, 'причина выбрана по словам клиента')
  assert.match(await p.locator('.sheetbox input[placeholder^="Комментарий"]').inputValue(), /заказчик отменил проект/)
  assert.ok(await p.locator('.sheetbox').getByRole('button', { name: 'Закрыть неуспешно', exact: true }).isEnabled())
  await p.screenshot({ path: `${shots}/otvet-smysl-prichina.png` })
  assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), 'не шире экрана')
  await b.close()
  console.log('otvet_smysl ok')
})().catch(e => { console.error(e); process.exit(1) })

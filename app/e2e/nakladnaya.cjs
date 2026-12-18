// Разбор накладной по фото (HEAD 03.12 «автоматически список составлять, что именно пришло»).
// Ключа Claude в тесте нет — сервер подменён на уровне браузера: каталог говорит ai=true, /stock/parse отдаёт строки.
// Запись покупки — настоящая. Без ключа кнопки нет (проверяется первым).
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
async function open(b, id, ai) {
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 })
  const p = await ctx.newPage()
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
  if (ai) {
    await p.route('**/api/stock/catalog', async r => { try { const res = await r.fetch(); const j = await res.json(); await r.fulfill({ response: res, json: { ...j, ai: true } }) } catch (e) { /* страница уже закрыта */ } })
    await p.route('**/api/stock/parse', r => r.fulfill({ json: { supplier: 'YANS', doc_no: '000512', total: 51886, note: '', lines: [
      { item_code: 'ХОЗ-003', name: 'x', unit: 'уп', qty: 4, amount: 1600 },
      { item_code: null, name: 'Краска акриловая белая 10 л', unit: 'шт', qty: 6, amount: 42000 },
      { item_code: null, name: 'Доставка', unit: '', qty: 1, amount: 8286 }] } }))
  }
  await p.goto('http://127.0.0.1:4173/'); await p.locator('nav button').first().waitFor()
  await p.locator('nav button', { hasText: 'Финансы' }).click()
  await p.getByRole('button', { name: 'Закупки', exact: true }).click()
  await p.getByRole('button', { name: '+ Покупка' }).click()
  await p.locator('.dealedit input[type=file]').first().setInputFiles(__dirname + '/chek.png')
  await p.locator('.receipt.has').waitFor()
  return p
}
;(async () => {
  await call(1000, '/register', { full_name: 'HEAD' })
  const b = await chromium.launch()
  const n = await open(b, 1000, false)
  assert.strictEqual(await n.getByRole('button', { name: /Разобрать накладную/ }).count(), 0, 'без ключа кнопки нет')
  const h = await open(b, 1000, true)
  await h.getByRole('button', { name: /Разобрать накладную/ }).click()
  await h.getByText('Разобрано строк: 3').waitFor()
  assert.strictEqual(await h.locator('.cartline').count(), 3)
  assert.strictEqual(await h.getByPlaceholder('Комментарий (магазин, зачем срочно)').inputValue(), 'YANS, накладная 000512')
  const t = await h.locator('.cart').innerText(); assert.ok(/51\s886/.test(t), t)
  await h.locator('.dealedit').screenshot({ path: `${shots}/nakladnaya-razobrana.png` })
  await h.getByRole('button', { name: 'Записать покупку' }).click()
  await h.getByText(/Покупка записана|ушла на одобрение/).waitFor()
  await h.unrouteAll({ behavior: 'ignoreErrors' }); await n.close(); await h.close()
  await b.close()
  console.log('OK: накладная по фото → строки → покупка записана')
})().catch(e => { console.error(e); process.exit(1) })

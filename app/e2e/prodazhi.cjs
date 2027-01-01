// Сквозной тест «Отдел продаж» на Пульте (HEAD 28.11): рубрика свёрнута после «Ждёт вашего решения», раскрывается,
// подрубрики — своими списками; причина потери от бота и смена причины HEAD. API — e2e/fake_api.py.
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

;(async () => {
  await call(1000, '/register', { full_name: 'Раман HEAD' })
  await call(1000, '/_e2e/lost', [{ deal_id: 1663, cause: 'mop', quote: 'Уже нет, нашли уже', note: 'Ответ через 5 дней' }])
  const b = await chromium.launch()
  const ctx = await b.newContext({ viewport: { width: 390, height: 780 }, deviceScaleFactor: 2 })
  const p = await ctx.newPage()
  const d = sign(1000)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Раман' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.goto('http://127.0.0.1:4173/')
  const sd = p.locator('.salesdesk')
  await sd.waitFor()
  // после «Ждёт вашего решения» (HEAD 28.11), если тот блок есть
  const order = await p.evaluate(() => { const c = [...document.querySelectorAll('.card')]; const a = c.findIndex(x => /Ждёт вашего решения/.test(x.textContent))
    return { a, s: c.findIndex(x => x.classList.contains('salesdesk')) } })
  if (order.a >= 0) assert.strictEqual(order.s, order.a + 1, 'рубрика сразу после «Ждёт вашего решения»')
  assert.match(await sd.locator('.sdpills').textContent(), /провал.*ждут ответа.*не заполнено.*1 потеряно по вине МОП/)
  assert.strictEqual(await sd.locator('.sdsub').count(), 0, 'по умолчанию свёрнута')
  await p.screenshot({ path: shots + '/prodazhi-1-svernuto.png', fullPage: false })
  await sd.locator('.sdhead').click()
  assert.strictEqual(await sd.locator('.sdsub').count(), 5)
  await sd.locator('.sdsubh', { hasText: 'Ждут ответа' }).click()
  await sd.locator('.sdbody').waitFor()
  await sd.locator('.sdsubh', { hasText: 'Потерянные' }).click()
  const lost = sd.locator('.sdlost', { hasText: '1663' })
  await lost.waitFor()
  assert.match(await lost.textContent(), /Уже нет, нашли уже.*Предложено: разбор с МОП/)
  assert.match(await lost.locator('.sdcause').textContent(), /предложил разбор переписки/)
  await sd.screenshot({ path: shots + '/prodazhi-2-poteryannye.png' })
  await lost.locator('.sdcause button', { hasText: 'клиент' }).click()
  await sd.locator('.sdlost', { hasText: 'вы подтвердили' }).waitFor()
  assert.ok(!(await sd.locator('.sdlost', { hasText: '1663' }).textContent()).includes('Предложено'), 'не МОП — без действия')
  await sd.locator('.sdsubh', { hasText: 'По менеджерам' }).click()
  await sd.locator('.sdgrid').first().waitFor()
  await sd.screenshot({ path: shots + '/prodazhi-3-menedzhery.png' })
  await b.close()
  console.log('OK: «Отдел продаж» — свёрнута после решений, подрубрики, причина потери и смена причины HEAD')
})().catch(e => { console.error(e); process.exit(1) })

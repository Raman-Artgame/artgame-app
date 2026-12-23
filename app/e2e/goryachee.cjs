const { chromium } = require('playwright')
const { execSync } = require('child_process')
const assert = require('assert')
// «Клиент ждёт» (HEAD 03.12 «горящие вещи, где реально ждут люди, — прям интерактивные, и чтобы не пропадали»):
// красная полоса вверху «Сегодня» у МОП и на Пульте HEAD; «Беру» — ответственный в Битриксе, у HEAD кнопки «Беру» нет.
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const raw = async (path, body) => (await fetch(API + path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })).json()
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

;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'HEAD' })
  const m = await call(6000, '/register', { full_name: 'Ануар Минкеев' })
  await call(1000, `/people/${m.id}`, { role_code: 'mop', zones: ['sales'], bitrix_user_id: 4565 })
  await raw('/_e2e/hot', { sid: 8321, id: 3001, name: 'Ерлан', text: 'Хочу рассчитать стоимость', mins: 39, bx_user: 15,
    url: 'https://artgame.bitrix24.kz/online/?IM_DIALOG=chat6553' })
  await raw('/_e2e/hot', { sid: 8283, id: 3001, name: 'Abdrakhman D', text: 'Какой материал используются?', mins: 31, reason: 'bot', bx_user: 15 })
  const p = await open(b, 6000, { width: 390, height: 844 })
  const strip = p.locator('.hotstrip')
  await strip.waitFor()
  // до 15.12 сверху баннер праздника (party.jsx) — полоса сразу под ним
  const top = await p.locator('.party').first().evaluate(n => n.getBoundingClientRect().bottom).catch(() => 0)
  assert.ok((await strip.boundingBox()).y < top + 200, 'полоса — в самом верху «Сегодня»')
  assert.match(await strip.textContent(), /Клиент ждёт.*Ерлан.*ждёт 39 мин.*Хочу рассчитать стоимость/s)
  assert.match(await strip.textContent(), /Последним писал бот/)
  assert.strictEqual(await strip.locator('a', { hasText: 'Открыть диалог' }).first().getAttribute('href'), 'https://artgame.bitrix24.kz/online/?IM_DIALOG=chat6553')
  await p.screenshot({ path: `${shots}/goryachee-1-segodnya.png` })
  const before = (await bxCalls()).length
  await strip.locator('.hotrow', { hasText: 'Ерлан' }).getByRole('button', { name: '✋ Беру' }).click()
  await strip.getByText('Вы взяли — ответьте клиенту').waitFor()   // список перечитывается после «Беру»
  assert.match(await strip.textContent(), /Вы взяли — ответьте клиенту/)
  const up = (await bxCalls()).slice(before).filter(c => c.method === 'crm.lead.update')
  assert.deepStrictEqual(up.map(c => c.params), [{ id: 3001, fields: { ASSIGNED_BY_ID: 4565 } }], '«Беру» — ответственный в Битриксе')
  assert.strictEqual(await strip.locator('.hotrow', { hasText: 'Ерлан' }).getByRole('button', { name: '✋ Беру' }).count(), 0)
  await p.screenshot({ path: `${shots}/goryachee-2-vzyal.png` })
  await strip.locator('.hotrow', { hasText: 'Abdrakhman' }).getByRole('button', { name: '⏰ 15 мин' }).click()
  await strip.locator('.hotrow', { hasText: 'Abdrakhman' }).getByText('Напомню позже').waitFor()
  // HEAD видит, кто ждёт, но «Беру» у него нет (HEAD 02.12 «только мопам»)
  // HEAD 08.12 «это больше мопам нужно»: у HEAD — одна свёрнутая строка в самом низу Пульта, раскрывается нажатием
  const h = await open(b, 1000, { width: 390, height: 844 })
  const fold = h.locator('.hotfold')
  await fold.waitFor()
  assert.match(await fold.textContent(), /Клиент ждёт: 2.*дольше всех — 39 мин/s)
  assert.strictEqual(await h.locator('.hotstrip').count(), 0, 'у HEAD список свёрнут')
  const cards = await h.locator('.wrap > .card').evaluateAll(n => n.map(x => x.className))
  assert.ok(cards[cards.length - 1].includes('hotfold'), 'строка — последней на Пульте: ' + cards.slice(-3).join(' | '))
  await fold.scrollIntoViewIfNeeded()
  await h.screenshot({ path: `${shots}/goryachee-3-head-svernuto.png` })
  await fold.click()
  const hs = h.locator('.hotstrip')
  await hs.waitFor()
  assert.strictEqual(await hs.getByRole('button', { name: '✋ Беру' }).count(), 0)
  assert.match(await hs.textContent(), /Вы взяли|Взял\(а\) Ануар Минкеев/)
  await h.screenshot({ path: `${shots}/goryachee-3-head-pult.png` })
  const pc = await open(b, 6000, { width: 1440, height: 900 })
  await pc.locator('.hotstrip').waitFor()
  await pc.screenshot({ path: `${shots}/goryachee-4-pk.png` })
  await raw('/_e2e/hot', { clear: true })
  await b.close()
  console.log('goryachee ok')
})().catch(e => { console.error(e); process.exit(1) })

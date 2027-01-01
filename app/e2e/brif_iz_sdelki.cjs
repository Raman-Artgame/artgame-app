// Сквозной тест «Бриф клиенту из сделки без задания» (HEAD 01.12 «давай»): МОП в блоке «Дизайн» отправляет ссылку,
// у дизайнера пусто, у МОП строка «Бриф у клиента» → клиент отвечает → задание дизайнеру заводится само.
// API — e2e/fake_api.py (Битрикс подменён); экран — vite preview :4173.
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
const bxCalls = async () => (await fetch(API + '/_e2e/bx_calls')).json()
const shots = process.env.SHOTS || '/var/tmp'

async function open(b, id) {
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, timezoneId: 'Asia/Almaty' })
  const p = await ctx.newPage()
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
  await p.route('https://upload.example/**', r => r.fulfill({ contentType: 'application/json', body: JSON.stringify({ id: 'drvBIG00000301' }) }))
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
const fits = async (p, what) => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), `${what}: ничего не уезжает вбок`)

const PNG = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==', 'base64')
;(async () => {
  const b = await chromium.launch()
  try {
    await call(1000, '/register', { full_name: 'HEAD' })
    const ids = {}
    for (const [tg, name, role, zones, bxu] of [[6000, 'Ануар', 'mop', ['sales'], 4565], [7100, 'Малика', 'designer_asst', ['design'], 4693]]) {
      ids[tg] = (await call(tg, '/register', { full_name: name })).id
      await call(1000, `/people/${ids[tg]}`, { role_code: role, zones, bitrix_user_id: bxu })
    }
    const m = await open(b, 6000)
    await tab(m, 'Сделки')
    await m.locator('.card input[placeholder^="Номер"]').fill('1601')
    await m.locator('.kc', { hasText: '№ 1601' }).first().click()
    const dd = m.locator('.dtdeal')
    await dd.getByRole('button', { name: '🔗 Бриф клиенту ссылкой' }).click()
    await m.locator('.sheetbox .dtlink').waitFor()
    assert.match(await m.locator('.sheetbox').textContent(), /заведётся само/)
    const url = (await m.locator('.sheetbox .dtlink').textContent()).match(/https?:\S+brief=\S+/)[0]
    await fits(m, 'ссылка на бриф из сделки')
    await m.screenshot({ path: `${shots}/bs-1-mop-ssylka.png` })
    await m.locator('.sheetbox .x').click()
    await dd.locator('.dtrow', { hasText: 'Бриф у клиента' }).waitFor()
    assert.strictEqual(await dd.getByRole('button', { name: '🔗 Бриф клиенту ссылкой' }).count(), 0, 'вторую ссылку не предлагаем')
    await m.screenshot({ path: `${shots}/bs-2-mop-zhdyom.png` })
    assert.deepStrictEqual((await call(7100, '/design/tasks')).items, [], 'дизайнер черновик не видит')
    const token = url.split('brief=')[1]
    const ok = await raw(`/brief/${token}`, { answers: { cat: 'Кафе и рестораны', sub: 'Кофейня, пекарня', when: 'За неделю', likes: ['Линия с одним акцентом'] } })
    assert.ok(ok.ok)
    const items = (await call(7100, '/design/tasks')).items
    assert.ok(items.length === 1 && items[0].title === 'Кофейня, пекарня' && items[0].stage === 'new' && items[0].deadline, 'задание завелось')
    await m.reload(); await tab(m, 'Сделки')
    await m.locator('.card input[placeholder^="Номер"]').fill('1601')
    await m.locator('.kc', { hasText: '№ 1601' }).first().click()
    await m.locator('.dtdeal .dtrow', { hasText: 'Кофейня, пекарня' }).waitFor()
    await m.locator('.dtdeal summary', { hasText: 'Ответы клиента' }).click()
    assert.match(await m.locator('.dtdeal .dtcb').textContent(), /Кафе и рестораны → Кофейня, пекарня.*Линия с одним акцентом/)
    await m.screenshot({ path: `${shots}/bs-3-mop-otvety.png` })
    console.log('OK: бриф из сделки без задания → «Бриф у клиента» → ответ клиента → задание дизайнеру')
  } catch (e) { console.error('FAIL', e.message); process.exitCode = 1 } finally { await b.close() }
})()

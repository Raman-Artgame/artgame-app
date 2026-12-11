// Карточка из звонков и переписки («да» HEAD 03.12): блок «Из разговоров с клиентом» в сделке — бюджет, срок, что хочет;
// что Claude записал сам; расхождение с тем, что ввёл МОП, решает МОП: «Заменить» пишет в Битрикс, «Оставить» — нет.
const { chromium } = require('playwright')
const { execSync, execFileSync } = require('child_process')
const assert = require('assert')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const DB = process.env.ARTGAME_DATABASE_URL || 'postgresql://artgame@localhost/artgame'
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const bxCalls = async () => (await fetch(API + '/_e2e/bx_calls')).json()
const shots = process.env.SHOTS || '/var/tmp'
const sql = q => execFileSync('psql', [DB, '-qtAc', q]).toString()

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
async function deal(p, id) {
  const nav = p.locator('nav')
  await nav.locator('button').first().waitFor()
  await nav.getByRole('button', { name: /^Сделки\s*\d*$/ }).click()
  await p.locator('.card input[placeholder^="Номер"]').fill(`${id}`)
  await p.locator('.kc', { hasText: `№ ${id}` }).first().click()
  await p.locator('.steps > div').first().waitFor()
}

;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'HEAD' })
  const mop = (await call(6000, '/register', { full_name: 'Анна' })).id
  await call(1000, `/people/${mop}`, { role_code: 'mop', zones: ['sales'], bitrix_user_id: 4565 })
  sql(`INSERT INTO autofill (entity, eid, found, written, conflicts, client, sources) VALUES ('deal', 1601,
    '{"budget":"1 500 000 ₸","wish_date":"к 20.12","wishes":"космос в холле, высота 4 м, свой эскиз есть","city":"Астана","area":"40 м²"}',
    '{"budget":"1 500 000 ₸","wish_date":"к 20.12","wishes":"космос в холле","city":"Астана"}',
    '{"area":{"new":"40 м²","value":40.0,"now":"25"},"address":{"new":"ул. Абая 5","value":"ул. Абая 5","now":"Абая"}}',
    '{"company":"КГУ Школа 12"}', '["звонок 03.12 12:44","переписка"]')
    ON CONFLICT (entity, eid) DO UPDATE SET found=EXCLUDED.found, written=EXCLUDED.written, conflicts=EXCLUDED.conflicts`)

  const m = await open(b, 6000, { width: 390, height: 844 })
  await deal(m, 1601)
  const box = m.locator('.fromtalks')
  await box.waitFor()
  const t = await box.textContent()
  assert.match(t, /Бюджет1 500 000 ₸/); assert.match(t, /Срокк 20\.12/); assert.match(t, /Claude заполнил сам: город — Астана/)
  assert.match(t, /Площадь:.*в карточке «25», клиент сказал «40 м²»/)
  await box.scrollIntoViewIfNeeded()
  assert.ok(await m.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), 'ничего не уезжает вбок')
  await m.screenshot({ path: `${shots}/iz-razgovorov-1-telefon.png` })

  const before = (await bxCalls()).length
  await box.locator('.hint', { hasText: 'Площадь' }).getByRole('button', { name: 'Заменить' }).click()
  await box.locator('.hint', { hasText: 'Площадь' }).waitFor({ state: 'detached' })
  const after = (await bxCalls()).slice(before)
  assert.ok(after.some(c => JSON.stringify(c).includes('crm.deal.update') && JSON.stringify(c).includes('UF_CRM_ARTGAME_AREA_M2')), 'площадь ушла в Битрикс')
  const n = (await bxCalls()).length
  await box.locator('.hint', { hasText: 'Адрес' }).getByRole('button', { name: 'Оставить' }).click()
  await box.locator('.hint').first().waitFor({ state: 'detached' })
  assert.ok(!(await bxCalls()).slice(n).some(c => JSON.stringify(c).includes('UF_CRM_1755520919823')), '«Оставить» адрес в Битрикс не пишет')
  await m.screenshot({ path: `${shots}/iz-razgovorov-2-resheno.png` })

  const h = await open(b, 1000, { width: 1440, height: 900 })
  await deal(h, 1601)
  await h.locator('.fromtalks').scrollIntoViewIfNeeded()
  await h.screenshot({ path: `${shots}/iz-razgovorov-3-pk.png` })
  await b.close()
  console.log('kartochka_iz_razgovorov: ok')
})().catch(e => { console.error(e); process.exit(1) })

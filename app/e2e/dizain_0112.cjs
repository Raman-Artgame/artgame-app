// Глеб 01.12: второй дизайнер и доли ползунком прямо в задании; «Убрать замечание» в каталогах (в архив). API — e2e/fake_api.py, экран — vite preview :4173.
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
const sql = q => execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -qc "${q}"`)

async function open(b, id, width = 390) {
  const ctx = await b.newContext({ viewport: { width, height: width > 1000 ? 900 : 844 }, deviceScaleFactor: 2 })
  const p = await ctx.newPage(); p.setDefaultTimeout(20000)
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
  await p.goto('http://127.0.0.1:4173/')
  await p.locator('nav button').first().waitFor()
  return p
}
async function tab(p, name) {
  const nav = p.locator('nav')
  const re = new RegExp(`^${name}\\s*\\d*$`)
  if (await nav.getByRole('button', { name: re }).waitFor({ timeout: 1500 }).then(() => true, () => false)) return nav.getByRole('button', { name: re }).click()
  await nav.locator('button').last().click()
  await p.locator('.sheetbox').getByRole('button', { name, exact: true }).click()
}
const noScroll = async p => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), 'горизонтальная прокрутка')

;(async () => {
  await call(1000, '/register', { full_name: 'Раман Холопов' })
  const ids = {}
  for (const [tg, name, role, zones, bxu] of [[6000, 'Ануар', 'mop', ['sales'], 4565], [7100, 'Малика', 'designer_asst', [], 4693],
    [7000, 'Глеб', 'lead_designer', [], 4694]]) {
    ids[tg] = (await call(tg, '/register', { full_name: name })).id
    await call(1000, `/people/${ids[tg]}`, { role_code: role, zones, bitrix_user_id: bxu })
  }
  await fetch(API + '/_e2e/consts', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ 'design.unit.xs': 0.5, 'design.unit.s': 1, 'design.unit.m': 2, 'design.unit.l': 4, 'design.unit.xl': 8 }) })
  const a = await call(6000, '/bx/deals/1601/design-tasks', { title: 'Спортзал, 3 зоны', deadline: '2027-01-20' })
  await call(7000, `/design/tasks/${a.id}`, { stage: 'work', size: 'm', designer_id: ids[7000] })
  const b = await chromium.launch()

  // 1. Глеб (телефон, без зоны «design» — как на сервере): в задании второй дизайнер и доли ползунком до «Утверждено»
  const g = await open(b, 7000)
  await tab(g, 'Дизайн')
  await g.locator('.dtrow', { hasText: 'Спортзал' }).first().click()
  const dz = g.locator('.sheetbox .dzdes')
  await dz.waitFor()
  await dz.getByRole('button', { name: /Назначить|Изменить/ }).click()
  assert.strictEqual(await dz.locator('select').first().inputValue(), String(ids[7000]))
  await dz.locator('select').nth(1).selectOption({ label: 'Малика' })
  await dz.locator('input[type=range]').fill('0.75')
  assert.match(await dz.locator('.dzsplit').textContent(), /Глеб 75% · Малика 25%/)
  await dz.scrollIntoViewIfNeeded(); await g.waitForTimeout(300)
  await noScroll(g)
  await g.screenshot({ path: `${shots}/dz01-1-zadanie-dva.png` })
  await dz.getByRole('button', { name: 'Сохранить' }).click()
  await dz.getByText('Второй дизайнер:').waitFor()
  const o = await call(7000, '/design/object/1601')
  assert.deepStrictEqual(o.designers.map(x => [x.full_name, x.share]), [['Глеб', 0.75], ['Малика', 0.25]])
  await g.context().close()

  // 2. Каталог: HEAD вернул, Малика переделала и отправила — «Убрать замечание» уносит его в архив
  const c = await call(7100, '/design/catalogs', { title: 'Спорт', style: 'графика', url: 'https://pin.it/x', works: 70, authors: [ids[7100]] })
  await call(7100, `/design/catalogs/${c.id}/send`, {})
  await call(1000, `/design/catalogs/${c.id}/decide`, { approve: false, comment: 'стр. 4 размыто' })
  await call(7100, `/design/catalogs/${c.id}/send`, {})
  const m = await open(b, 7100)
  await tab(m, 'Дизайн')
  await m.getByRole('button', { name: 'Каталоги' }).first().click()
  const row = m.locator('.row', { hasText: 'стр. 4 размыто' })
  await row.waitFor()
  await row.scrollIntoViewIfNeeded(); await m.waitForTimeout(300)
  await m.screenshot({ path: `${shots}/dz01-2-katalog-zamechanie.png` })
  await row.getByRole('button', { name: 'Убрать замечание' }).click()
  await m.getByText('Архив замечаний · 1').waitFor()
  await noScroll(m)
  await m.screenshot({ path: `${shots}/dz01-3-katalog-arhiv.png` })
  await b.close()
  console.log('OK: второй дизайнер ползунком в задании; замечание каталога — в архив')
})().catch(e => { console.error('FAIL', e.message); process.exit(1) })

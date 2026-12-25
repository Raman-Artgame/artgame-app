// HEAD 03.12: в задании есть «Загрузить эскиз» у дизайнера без зоны; верхнего выбора «Дизайнер» нет — только «Дизайнер проекта»;
// второй дизайнер проекта видит задание у себя. API — e2e/fake_api.py, экран — vite preview :4173.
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
const topPick = p => p.locator('.sheetbox label').filter({ hasText: /^Дизайнер$/ }).count()

;(async () => {
  await call(1000, '/register', { full_name: 'Раман Холопов' })
  const ids = {}
  for (const [tg, name, role, zones, bxu] of [[6000, 'Ануар', 'mop', ['sales'], 4565], [7100, 'Малика', 'designer_asst', [], 4693],
    [7000, 'Глеб', 'lead_designer', [], 4694], [7200, 'Аида', 'designer_asst', [], 4695]]) {
    ids[tg] = (await call(tg, '/register', { full_name: name })).id
    await call(1000, `/people/${ids[tg]}`, { role_code: role, zones, bitrix_user_id: bxu })
  }
  const a = await call(6000, '/bx/deals/1601/design-tasks', { title: 'Школа, коридоры', deadline: '2027-01-20' })
  await call(7000, `/design/tasks/${a.id}`, { stage: 'work', size: 'm', designer_id: ids[7100] })
  const b = await chromium.launch()

  // 1. Малика (без зоны «design»): в задании кнопка загрузки эскиза, верхнего выбора дизайнера нет
  const m = await open(b, 7100)
  await tab(m, 'Дизайн')
  await m.locator('.dtrow', { hasText: 'Школа' }).first().click()
  const up = m.locator('.sheetbox label.photo', { hasText: 'Загрузить эскизы' })
  await up.waitFor()
  assert.strictEqual(await topPick(m), 0, 'верхний выбор «Дизайнер» остался')
  await up.scrollIntoViewIfNeeded(); await m.waitForTimeout(300)
  await noScroll(m)
  await m.screenshot({ path: `${shots}/dz03-1-zagruzit-eskiz.png` })
  // ставит Аиду вторым дизайнером в блоке «Дизайнер проекта»
  const dz = m.locator('.sheetbox .dzdes')
  await dz.getByRole('button', { name: /Назначить|Изменить/ }).click()
  await dz.locator('select').nth(1).selectOption({ label: 'Аида' })
  await dz.getByRole('button', { name: 'Сохранить' }).click()
  await dz.getByText('Второй дизайнер:').waitFor()
  await m.context().close()

  // 2. Глеб (Главный): тоже без верхнего выбора, исполнителя меняет в «Дизайнер проекта»
  const g = await open(b, 7000)
  await tab(g, 'Дизайн')
  await g.locator('.dtrow', { hasText: 'Школа' }).first().click()
  await g.locator('.sheetbox .dzdes').waitFor()
  assert.strictEqual(await topPick(g), 0, 'у Главного верхний выбор остался')
  await g.locator('.sheetbox .dzdes').scrollIntoViewIfNeeded(); await g.waitForTimeout(300)
  await noScroll(g)
  await g.screenshot({ path: `${shots}/dz03-2-glavnyj-bez-vybora.png` })
  await g.context().close()

  // 3. Аида — второй дизайнер: задание у неё на доске, можно работать
  const ai = await open(b, 7200)
  await tab(ai, 'Дизайн')
  const row = ai.locator('.dtrow', { hasText: 'Школа' }).first()
  await row.waitFor()
  assert.match(await row.textContent(), /второй дизайнер, ведёт Малика/)
  await noScroll(ai)
  await ai.screenshot({ path: `${shots}/dz03-3-vtoroj-vidit.png` })
  await row.click()
  await ai.locator('.sheetbox label.photo', { hasText: 'Загрузить эскизы' }).waitFor()
  await ai.locator('.sheetbox').getByRole('button', { name: 'Утверждено' }).waitFor()
  await ai.screenshot({ path: `${shots}/dz03-4-vtoroj-zadanie.png` })
  await b.close()
  console.log('OK: загрузка эскиза у дизайнера, без верхнего выбора, второй дизайнер видит задание')
})().catch(e => { console.error('FAIL', e.message); process.exit(1) })

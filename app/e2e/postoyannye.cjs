// Сквозной тест «Постоянные оплаты» (HEAD 12.11): в день оплаты — «Оплатить сегодня» на Пульте, переход в «Финансы → Деньги»,
// «Оплачено» переводом без чека не нажимается, с чеком — оплачено; подписка — автосписание записано само. API — e2e/fake_api.py.
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const assert = require('assert')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const DB = process.env.ARTGAME_DATABASE_URL
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const sql = q => execSync(`psql "${DB}" -qAtc "${q}"`).toString().trim()
const shots = process.env.SHOTS || '/var/tmp'

;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'Раман HEAD' })
  await call(1000, '/_e2e/consts', { 'fin.fixed.rent_studio_ast': 300000, 'fin.fixed.rent_office_sales': 100000, 'fin.fixed.rent_shop': 150000,
    'fin.fixed.rent_workshop_ast': 200000, 'fin.fixed.rent_workshop_shym': 120000, 'fin.fixed.internet_ast': 17000, 'fin.fixed.telephony': 15000,
    'fin.fixed.hosting': 10000, 'fin.fixed.sub.gigapixel': 10000, 'fin.fixed.sub.freepik': 10000, 'fin.fixed.sub.chatgpt': 10000,
    'fin.fixed.sub.claude': 50000, 'fin.fixed.bitrix_year': 350000, 'fin.fixed.tenders_year': 100000, 'fin.fixed.wazzup': 24000 })
  const day = +sql("SELECT extract(day FROM (now() AT TIME ZONE 'Asia/Almaty'))::int")
  sql(`UPDATE fin_recurring SET start_date = (now() AT TIME ZONE 'Asia/Almaty')::date - 3`)
  sql(`UPDATE fin_recurring SET day = ${day} WHERE title IN ('Аренда студии, Астана', 'Баланс телефонии', 'Claude')`)
  sql(`UPDATE fin_recurring SET day = ${day > 1 ? day - 1 : 1} WHERE title = 'Интернет, Астана'`)   // вчера — просрочено (если не 1-е)

  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 })
  const p = await ctx.newPage()
  const d = sign(1000)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.goto('http://127.0.0.1:4173/')
  // HEAD 08.12: на Пульте — одна строка «Оплатить сегодня: N на X ₸», внутри список с «Оплачено» у каждого
  const ask = p.locator('.qrow', { hasText: 'Оплатить сегодня' })
  await ask.waitFor()
  assert.match(await ask.innerText(), /Оплатить сегодня: \d+ на [\d\s]+₸/, 'строка с суммой, без простыни названий')
  assert(!(await ask.innerText()).includes('Аренда студии'), 'названия — внутри, не в строке')
  await ask.screenshot({ path: `${shots}/pult-oplatit.png` })
  await ask.click()
  const card = p.locator('.billsdue')
  await card.locator('.row', { hasText: 'Аренда студии' }).waitFor()
  assert(!(await card.innerText()).includes('Claude'), 'автосписание — не к оплате')
  await p.screenshot({ path: `${shots}/pult-oplatit-spisok.png` })
  const rent = card.locator('.row.bill', { hasText: 'Аренда студии' })
  await rent.getByRole('button', { name: 'Оплачено' }).click()
  const ok = rent.getByRole('button', { name: /^Оплачено 300/ })
  assert(await ok.isDisabled(), 'переводом без чека — нельзя')
  await rent.locator('.receipt input').first().setInputFiles(__dirname + '/chek.png')
  await p.waitForTimeout(400)
  await rent.screenshot({ path: `${shots}/oplatit-chek.png` })
  assert(!(await ok.isDisabled()), 'с чеком — можно')
  await ok.click()
  await card.locator('.row.bill', { hasText: 'Аренда студии' }).waitFor({ state: 'detached' })   // оплачено — ушло со списка Пульта
  await p.getByRole('button', { name: 'Все постоянные оплаты ›' }).click()
  const all = p.locator('.card', { hasText: 'Постоянные оплаты' }).first()
  await all.locator('.row.bill', { hasText: 'Аренда студии' }).locator('.ok').waitFor()
  await all.screenshot({ path: `${shots}/postoyannye.png` })
  const led = p.locator('.card', { hasText: 'Движение денег' })
  await led.locator('.row', { hasText: 'Автосписание: Claude' }).waitFor()
  await led.locator('.row', { hasText: 'Постоянная оплата: Аренда студии' }).waitFor()
  await all.screenshot({ path: `${shots}/postoyannye-oplacheno.png` })
  await p.screenshot({ path: `${shots}/dengi-full.png`, fullPage: true })
  // переносы: ни одна строка не шире экрана
  const wide = await p.evaluate(() => [...document.querySelectorAll('.row.bill')].filter(e => e.scrollWidth > e.clientWidth + 1).length)
  assert.strictEqual(wide, 0, 'строки не вылезают за экран')
  // «+ Расход» на Пульте (HEAD 12.11): одна форма, сразу в «Деньги»
  await p.locator('nav').getByRole('button', { name: 'Пульт', exact: true }).click()
  await p.getByRole('button', { name: '+ Расход' }).click()   // телефон: «Расходы» — по кнопке в шапке Пульта (HEAD 08.12)
  await p.getByRole('button', { name: '+ Общий' }).click()
  const f = p.locator('.spendcard')
  await f.locator('select').first().waitFor()
  const opts = await f.locator('select').first().innerText()
  assert(!opts.includes('Оплата клиента'), 'только расходные статьи')
  assert(!opts.includes('Claude') && !opts.includes('Ваззап') && opts.includes('Аренда'), 'автосписаний в «+ Расход» нет (HEAD 12.11)')
  await f.getByPlaceholder('Сумма, ₸').fill('8500')
  await f.getByPlaceholder('Комментарий').fill('Коммуналка мастерской')
  await f.screenshot({ path: `${shots}/pult-rashod.png` })
  await f.getByRole('button', { name: 'Записать' }).click()
  await f.getByText('Записано в «Деньги».').waitFor()
  const led2 = await call(1000, '/fin/ledger')
  assert(led2.some(x => +x.amount === 8500 && x.article_code === 'other_expense' && x.direction === 'out'), 'расход записан')
  await p.screenshot({ path: `${shots}/pult.png` })
  console.log('postoyannye ok')
  await b.close()
})().catch(e => { console.error(e); process.exit(1) })

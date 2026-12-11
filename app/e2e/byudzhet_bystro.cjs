// Сквозной тест «Бюджет: план и факт» (HEAD 30.11 23:00: «как добавить сюда то»; «по ноябрю это всё уже оплатили давно»):
// крупная «+ Добавить расход» над списком, «Отметить оплату» прямо в строке (можно «Чека нет»),
// «Уже оплачено — отметить всё» одним действием по плану, с пометкой «без чека».
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const assert = require('assert')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const sql = q => execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -Atc "${q}"`).toString().trim()
const shots = process.env.SHOTS || '/var/tmp'

;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'Раман HEAD' })
  await call(1000, '/_e2e/consts', { 'fin.fixed.rent_studio_ast': 300000, 'fin.fixed.rent_office_sales': 100000, 'fin.fixed.rent_shop': 150000,
    'fin.fixed.rent_workshop_ast': 200000, 'fin.fixed.rent_workshop_shym': 120000, 'fin.fixed.internet_ast': 17000, 'fin.fixed.telephony': 15000,
    'fin.fixed.hosting': 10000, 'fin.fixed.sub.claude': 50000, 'fin.fixed.sub.gigapixel': 10000, 'fin.fixed.sub.freepik': 10000,
    'fin.fixed.sub.chatgpt': 10000, 'fin.fixed.sub.gworkspace': 13600, 'fin.fixed.bitrix_year': 350000 })
  sql(`UPDATE fin_recurring SET start_date = date_trunc('month', now() AT TIME ZONE 'Asia/Almaty')::date`)
  sql(`UPDATE fin_recurring SET day = 1 WHERE NOT auto AND every = 'month'`)

  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 })
  const p = await ctx.newPage()
  const d = sign(1000)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
  await p.goto('http://127.0.0.1:4173/')
  const nav = p.locator('nav')
  await nav.locator('button').first().waitFor()
  await nav.getByRole('button', { name: /^Финансы/ }).click()
  await p.locator('.segf').getByRole('button', { name: 'Месяц' }).click()
  const card = p.locator('.card', { hasText: 'Бюджет: план и факт' })
  await card.waitFor()
  await card.locator('.bigadd', { hasText: '+ Добавить расход' }).waitFor()
  const studio = card.locator('.brow', { hasText: 'Аренда студии' })
  await studio.getByRole('button', { name: 'Отметить оплату' }).waitFor()
  assert.strictEqual(await card.locator('.brow', { hasText: 'Битрикс' }).getByRole('button', { name: 'Отметить оплату' }).count(), 0, 'Битрикс — раз в год, не отмечаем')
  assert.strictEqual(await card.locator('.brow', { hasText: 'Gigapixel' }).getByRole('button', { name: 'Отметить оплату' }).count(), 0, 'автосписание — само')
  await card.evaluate(x => x.scrollIntoView())
  await p.waitForTimeout(500); await p.screenshot({ path: `${shots}/post-1-spisok.png` })

  // одна строка: переводом без чека — «Чека нет»
  await studio.getByRole('button', { name: 'Отметить оплату' }).click()
  const sh = p.locator('.sheetbox')
  assert.strictEqual(await sh.getByPlaceholder('Сумма, ₸').inputValue(), '300000')
  const ok = sh.getByRole('button', { name: /^Оплачено/ })
  assert.ok(await ok.isDisabled(), 'переводом без чека — сначала нельзя')
  await sh.getByText('Чека нет — отметить без чека').click()
  await p.waitForTimeout(500); await p.screenshot({ path: `${shots}/post-2-stroka.png` })
  await ok.click()
  await sh.waitFor({ state: 'detached' })
  await studio.locator('.ok', { hasText: 'оплачено' }).waitFor()
  assert.match(sql(`SELECT note FROM fin_ledger WHERE note LIKE '%Аренда студии%'`), /без чека/)

  // всё остальное — одним действием
  const n = await card.locator('.markpay').count()
  assert.ok(n >= 4, 'неоплаченных строк ' + n)
  await card.getByRole('button', { name: /Уже оплачено — отметить всё/ }).click()
  await sh.waitFor()
  assert.strictEqual(await sh.locator('.bulkrow').count(), n)
  await p.waitForTimeout(500); await p.screenshot({ path: `${shots}/post-3-vse.png` })
  await sh.locator('.bulkrow', { hasText: 'телефонии' }).locator('input').uncheck()   // лишнее можно снять
  await sh.getByRole('button', { name: new RegExp(`^Оплачено: ${n - 1} на`) }).click()
  await sh.waitFor({ state: 'detached' })
  await card.locator('.brow', { hasText: 'для магазина' }).locator('.ok').waitFor()
  assert.strictEqual(await card.locator('.markpay').count(), 1, 'осталась только телефония')
  await card.locator('.brow', { hasText: 'телефонии' }).locator('.markpay').waitFor()
  assert.strictEqual(+sql(`SELECT count(*) FROM fin_ledger WHERE status='active' AND note LIKE '%без чека%'`), n)
  const r = await call(1000, '/fin/recurring')
  assert.ok(r.items.filter(x => x.title.startsWith('Аренда магазина'))[0].status !== 'overdue', 'платёж графика закрыт')

  // новый расход
  await card.locator('.bigadd').click()
  await sh.getByPlaceholder('Сумма, ₸').waitFor()
  await p.waitForTimeout(500); await p.screenshot({ path: `${shots}/post-4-novyj.png` })
  await sh.getByPlaceholder('Сумма, ₸').fill('5000')
  await sh.getByPlaceholder('Комментарий').fill('Вода в офис')
  await sh.getByRole('button', { name: 'Записать' }).click()
  await sh.waitFor({ state: 'detached' })
  assert.strictEqual(sql(`SELECT amount::int FROM fin_ledger WHERE note='Вода в офис'`), '5000')
  await card.evaluate(x => x.scrollIntoView())
  await p.waitForTimeout(500); await p.screenshot({ path: `${shots}/post-5-itog.png` })
  await b.close()
  console.log('OK byudzhet_bystro')
})().catch(e => { console.error(e); process.exit(1) })

// Кабинет HEAD 08.12 (HEAD «Да, все 6»): цифра на «Ещё» — только то, что ждёт HEAD (без Лидов); «Ещё» — группы «Работа» и
// «Справочники»; Пульт на телефоне — строка-итог, «+ Расход» и «Написать команде» кнопками, обращения и «Оплатить сегодня» —
// строками с раскрытием; баннер праздника помнит «Свернуть» после перезапуска. API — e2e/fake_api.py.
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const assert = require('assert')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const sql = q => execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -qAtc "${q}"`).toString().trim()
const shots = process.env.SHOTS || '/var/tmp'
const fits = async (p, what) => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), `${what}: ничего не уезжает вбок`)

;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'Раман Холопов' })
  await call(1000, '/_e2e/consts', { 'fin.fixed.rent_studio_ast': 300000, 'fin.fixed.internet_ast': 17000, 'fin.fixed.telephony': 15000 })
  const day = +sql("SELECT extract(day FROM (now() AT TIME ZONE 'Asia/Almaty'))::int")
  sql(`UPDATE fin_recurring SET start_date = (now() AT TIME ZONE 'Asia/Almaty')::date - 3`)
  sql(`UPDATE fin_recurring SET day = ${day} WHERE title IN ('Аренда студии, Астана', 'Баланс телефонии', 'Интернет, Астана')`)
  const m = await call(2001, '/register', { full_name: 'Ануар Минкеев' })
  await call(1000, `/people/${m.id}`, { role_code: 'mop', zones: ['sales'], bitrix_user_id: 4565 })
  await call(2002, '/register', { full_name: 'Новый Саппорт' })   // ждёт роли
  await call(2001, '/feedback', { kind: 'bug', text: 'Не открывается карточка сделки 1757 на телефоне' })

  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 })
  const d = sign(1000)
  await ctx.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await ctx.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await ctx.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
  let p = await ctx.newPage()
  await p.goto('http://127.0.0.1:4173/')
  await p.locator('.pulse-hero').waitFor()

  // 5) баннер праздника: «Свернуть» помнится после закрытия приложения (новая вкладка = новая сессия)
  if (await p.locator('.party').count()) {
    await p.locator('.party').getByRole('button', { name: 'Свернуть' }).click()
    await p.close(); p = await ctx.newPage(); await p.goto('http://127.0.0.1:4173/')
    await p.locator('.pulse-hero').waitFor()
    await p.locator('.partymini').waitFor()
    assert.strictEqual(await p.locator('.party:not(.partymini)').count(), 0, 'после перезапуска баннер свёрнут')
  }

  // 6) шапка — одна строка-итог, плиток нет; 3) «+ Расход» и «Написать команде» — кнопками, блоков на Пульте нет
  const line = p.locator('.pulse-line')
  assert.match(await line.textContent(), /на проверке 0.*новых людей 1.*смен сегодня 0/s)
  assert.strictEqual(await p.locator('.pulse-kpi').count(), 0, 'плиток на телефоне нет')
  assert.strictEqual(await p.locator('.spendcard').count(), 0, '«Расходы» скрыты до нажатия')
  assert.strictEqual(await p.locator('.dmpulse').count(), 0, '«Написать команде» — кнопкой в шапке')
  assert.strictEqual(await p.locator('.card.fb').count(), 0, 'обращения — не отдельным блоком')
  await p.waitForTimeout(1500)
  await p.screenshot({ path: `${shots}/head-1-pult.png` })
  await p.screenshot({ path: `${shots}/head-1-pult-full.png`, fullPage: true })
  await fits(p, 'Пульт')

  // 4) «Оплатить сегодня: 3 на 332 000 ₸» — без простыни; внутри «Оплачено» у каждого
  const bills = p.locator('.qrow', { hasText: 'Оплатить сегодня' })
  const bn = +(await bills.innerText()).match(/Оплатить сегодня: (\d+) на 332\s000\s₸/)[1]   // аренда+интернет+телефония; остальное — без суммы
  await bills.click()
  await p.locator('.billsdue .row.bill', { hasText: 'Аренда студии' }).waitFor()
  assert.strictEqual(await p.locator('.billsdue .row.bill').count(), bn)
  assert.strictEqual(await p.locator('.billsdue').getByRole('button', { name: 'Оплачено' }).count(), bn)
  await p.locator('.billsdue').scrollIntoViewIfNeeded()
  await p.screenshot({ path: `${shots}/head-2-oplatit.png` })
  await bills.click()

  // 3) обращения — строкой, ответ внутри
  const fbq = p.locator('.qrow', { hasText: 'Обращения команды: 1' })
  assert.match(await fbq.innerText(), /новых 1 · «Не открывается карточка сделки 1757/)
  await fbq.click()
  await p.locator('.fbbare .fbrow', { hasText: 'карточка сделки 1757' }).waitFor()
  await p.locator('.fbbare').scrollIntoViewIfNeeded()
  await p.screenshot({ path: `${shots}/head-3-obrashcheniya.png` })
  await fbq.click()

  // «+ Расход» — открывает блок расходов
  await p.getByRole('button', { name: '+ Расход' }).click()
  await p.locator('.spendcard').getByRole('button', { name: '+ На проект' }).waitFor()
  await p.evaluate(() => window.scrollTo(0, 0))
  await p.screenshot({ path: `${shots}/head-4-rashod.png` })

  // 1) цифра на «Ещё» — без Лидов (у HEAD это очередь МОП); 2) группы «Работа» и «Справочники»
  const more = p.locator('nav button').last()
  const n = +((await more.locator('.cnt').textContent().catch(() => '0')) || 0)
  await more.click()
  const sheet = p.locator('.sheetbox')
  assert.deepStrictEqual((await sheet.locator('.sheetgrp').allInnerTexts()).map(x => x.toLowerCase()), ['работа', 'справочники'])
  assert.match(await sheet.innerText(), /Работа.*Чат.*Команда.*Закрытие.*Маркетинг.*Справочники.*Расчёт и КП.*Лиды.*Журнал/si)
  assert.strictEqual(await sheet.getByRole('button', { name: /^Лиды/ }).locator('.cnt').count(), 0, 'у «Лидов» цифры нет')
  const sum = (await sheet.locator('.cnt').allInnerTexts()).reduce((a, x) => a + +x, 0)
  assert.strictEqual(n, sum, '«Ещё» = сумма цифр внутри')
  assert.strictEqual(n, 1, 'ждёт только новый человек без роли')
  await p.waitForTimeout(600)
  await p.screenshot({ path: `${shots}/head-5-eshche.png` })
  await b.close()
  console.log('kabinet_head_0812 ok')
})().catch(e => { console.error(e); process.exit(1) })

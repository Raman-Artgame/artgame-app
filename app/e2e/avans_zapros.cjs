// Запрос аванса (HEAD 13.12: «чтобы ребята могли запрашивать аванс через приложение, в любое время, но не более того,
// что они уже наработали»). Сотрудник: «Кабинет» → «Мои выплаты» → «Запросить аванс» (больше «можно» — нельзя).
// HEAD: Пульт «Просят аванс» → «Одобрить» → ФОТ «Просят аванс» → «Выплатить» → у сотрудника «выплачен».
// API — e2e/fake_api.py на пустой базе.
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

async function open(b, id) {
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 })
  const p = await ctx.newPage()
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  p.on('dialog', dl => dl.accept())
  await p.goto('http://127.0.0.1:4173/')
  return p
}
async function tab(p, name) {
  const nav = p.locator('nav')
  await nav.locator('button').first().waitFor()
  if (await nav.getByRole('button', { name, exact: true }).count()) return nav.getByRole('button', { name, exact: true }).click()
  await nav.locator('button').last().click()
  await p.locator('.sheetbox').getByRole('button', { name, exact: true }).click()
}
const wide = p => p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)

;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'HEAD' })
  const a = await call(7300, '/register', { full_name: 'Аванс Ерлан' })
  await call(1000, `/people/${a.id}`, { role_code: 'carpenter', zones: [] })
  const now = new Date(), ym = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`
  const me = ((x => x.rows || x)(await call(1000, '/fin/payees'))).find(x => x.name === 'Аванс Ерлан')
  await call(1000, `/fin/payroll/${ym}/accrual`, { payee_id: me.id, amount: 80000, detail: 'работа за месяц' })
  // HEAD 24.12: платит авансы Дмитрий Яковлев — галочка «Оплачивает авансы» (ставит лично HEAD)
  const dm = await call(7400, '/register', { full_name: 'Дмитрий Яковлев' })
  await call(1000, `/people/${dm.id}`, { role_code: 'carpenter', zones: [] })
  await call(1000, `/people/${dm.id}`, { pays_advances: true })

  // 1. Сотрудник: «можно до 80 000», больше — кнопка не нажимается, 30 000 — уходит HEAD
  const w = await open(b, 7300)
  await tab(w, 'Кабинет')
  const ask = w.locator('.advask')
  await ask.getByText(/Можно запросить до/).waitFor()
  await ask.getByText(/80\s000/).first().waitFor()
  await ask.scrollIntoViewIfNeeded(); await w.screenshot({ path: `${shots}/avans-1-mozhno.png` })
  await ask.getByRole('button', { name: 'Запросить аванс' }).click()
  await ask.getByPlaceholder(/Сумма, ₸/).fill('90000')
  await ask.getByText(/Больше, чем наработано/).waitFor()
  assert.ok(await ask.getByRole('button', { name: 'Отправить HEAD' }).isDisabled(), 'больше наработанного не отправить')
  await ask.getByPlaceholder(/Сумма, ₸/).fill('30000')
  await ask.getByPlaceholder(/Комментарий/).fill('за квартиру')
  await w.screenshot({ path: `${shots}/avans-2-forma.png` })
  assert.ok(await wide(w), 'форма шире экрана')
  await ask.getByRole('button', { name: 'Отправить HEAD' }).click()
  await ask.getByText('ждёт решения HEAD').waitFor()
  await ask.getByText(/до 50\s000/).waitFor()                                  // «можно» уменьшилось на запрос
  assert.strictEqual(await ask.getByRole('button', { name: 'Запросить аванс' }).count(), 0, 'второй запрос, пока открыт первый, — нельзя')
  await w.screenshot({ path: `${shots}/avans-3-otpravlen.png` })

  // 2. HEAD: Пульт → «Просят аванс: 1» → «Одобрить»
  const h = await open(b, 1000)
  const row = h.locator('.qrow', { hasText: 'Просят аванс: 1' })
  await row.waitFor()
  await row.click()
  const box = h.locator('.crewask', { hasText: 'Аванс Ерлан' })
  await box.getByText('«за квартиру»').waitFor()
  await box.scrollIntoViewIfNeeded(); await h.screenshot({ path: `${shots}/avans-4-pult.png` })
  await box.getByRole('button', { name: 'Одобрить' }).click()
  await box.getByText('✓ одобрен').waitFor()
  assert.ok(await wide(h), 'Пульт шире экрана')

  // 3. HEAD: «Выплатить в ФОТ» → блок «Просят аванс» первым, видно «ушло на оплату» (Дмитрию — в бот)
  await box.getByText(/ушло на оплату/).waitFor()
  await box.getByRole('button', { name: 'Выплатить в ФОТ ›' }).click()
  const adv = h.locator('.card.advasks')
  await adv.waitFor()
  await adv.getByText(/ушло на оплату/).waitFor()
  assert.ok(await h.evaluate(() => { const c = [...document.querySelectorAll('.card')]; return c.findIndex(x => x.classList.contains('advasks')) < c.findIndex(x => x.textContent.includes('К выплате в понедельник')) }), 'запросы — выше понедельника')

  // 3б. Дмитрий: бот «Отметить оплату» (/?go=advpay) → «Кабинет», «Авансы к оплате» сверху → наличными → «Выплачено»
  const dp = await open(b, 7400)
  await dp.goto('http://127.0.0.1:4173/?go=advpay')
  const ap = dp.locator('#advpay')
  await ap.getByText('Авансы к оплате').waitFor()
  await ap.getByRole('button', { name: /Выплатить 30\s000/ }).click()
  await ap.getByRole('button', { name: 'Наличными' }).click()
  await dp.screenshot({ path: `${shots}/avans-5-dmitriy.png` })
  assert.ok(await wide(dp), '«Авансы к оплате» шире экрана')
  await ap.getByRole('button', { name: /Выплачено 30\s000/ }).click()
  await ap.getByText('✓ Всё одобренное оплачено.').waitFor()
  // у HEAD запрос ушёл из ФОТ; ручной блок «Аванс» — в любой день, у Ерлана «можно» 50 000
  await h.goto('http://127.0.0.1:4173/?go=fin:pay'); await h.locator('.card.advance').first().waitFor()
  assert.strictEqual(await h.locator('.card.advasks').count(), 0, 'оплаченный не висит у HEAD')
  const manual = h.locator('.card.advance').last()
  await manual.locator('select option', { hasText: 'Аванс Ерлан' }).first().waitFor({ state: 'attached' })
  const opt = await manual.locator('select option', { hasText: 'Аванс Ерлан' }).getAttribute('value')
  assert.match(await manual.locator(`select option[value="${opt}"]`).textContent(), /можно 50\s000/)

  // 4. Сотрудник: «выплачен», в «Выплаты» — аванс 30 000, «Получил»
  await w.reload(); await tab(w, 'Кабинет')
  await w.locator('.advask').getByText(/Последний запрос 30\s000.*выплачен/).waitFor()
  const pay = w.locator('.row', { hasText: /30\s000.*аванс/ })
  await pay.waitFor()
  await pay.scrollIntoViewIfNeeded(); await w.screenshot({ path: `${shots}/avans-6-vyplachen.png` })
  await b.close()
  console.log('avans_zapros: ok')
})().catch(e => { console.error(e); process.exit(1) })

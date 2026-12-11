// Сквозной тест «Зарплата за прошлый месяц» (HEAD 04.12: «с 1–5 числа полноценный отдел выплаты зарплат за предыдущий месяц»;
// «наличка — подтверждение сотрудником, переводы — с чеком»). HEAD открывает «Финансы → ФОТ»: сверху «Зарплата за <прошлый месяц>»
// со сроком из «Значений», у человека сумма к выплате уже вписана; перевод без чека не отмечается; после «Выплачено» — бот сотруднику.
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
  const ctx = await b.newContext({ viewport: { width, height: 900 } })
  const p = await ctx.newPage()
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  p.on('dialog', dl => dl.accept())
  await p.goto('http://127.0.0.1:4173/?go=fin:pay')
  return p
}

;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'HEAD' })
  await call(1000, '/_e2e/consts', { 'pay.final_day': 5 })
  const a = await call(7100, '/register', { full_name: 'Зарплата Айгерим' })
  await call(1000, `/people/${a.id}`, { role_code: 'carpenter', zones: [] })
  const now = new Date(); const pr = new Date(now.getFullYear(), now.getMonth() - 1, 1)
  const ym = `${pr.getFullYear()}-${String(pr.getMonth() + 1).padStart(2, '0')}`
  const payees = await call(1000, '/fin/payees')
  const me = (payees.rows || payees).find(x => x.name === 'Зарплата Айгерим')
  await call(1000, `/fin/payroll/${ym}/accrual`, { payee_id: me.id, amount: 150000, detail: 'премия за прошлый месяц' })

  const h = await open(b, 1000)
  const card = h.locator('.card.payday')
  await card.getByText(/Зарплата за/).waitFor()
  await card.getByText('до 5 ').waitFor().catch(() => card.getByText(/до 5/).waitFor())
  await card.locator('.fotbig').getByText(/150\s000/).waitFor()
  assert.ok(await h.evaluate(() => { const c = [...document.querySelectorAll('.card')]; return c.findIndex(x => x.classList.contains('payday')) < c.findIndex(x => x.textContent.includes('К выплате в понедельник')) }), 'зарплата — первой')
  await h.screenshot({ path: `${shots}/zarplata-1.png`, fullPage: true })
  const row = card.locator('.payrow', { hasText: 'Зарплата Айгерим' })
  await row.locator('.head').click()
  assert.strictEqual(await row.getByPlaceholder(/Выплата, ₸/).inputValue(), '150000')       // сумма к выплате уже вписана
  await row.getByPlaceholder(/Выплата, ₸/).fill('100000')
  await row.locator('.segf.accs').getByRole('button', { name: /Kaspi/ }).click()
  assert.ok(await row.getByRole('button', { name: /^Выплачено/ }).isDisabled(), 'перевод без чека не отмечается')
  await row.getByText('Перевод — только с чеком').waitFor()
  await row.locator('.receipt input').first().setInputFiles(__dirname + '/chek.png')
  await row.locator('.receipt img').waitFor()
  await row.locator('.segf.payoff').getByRole('button', { name: 'Официально', exact: true }).click()   // HEAD 04.12: часть официально
  await h.screenshot({ path: `${shots}/zarplata-2.png`, fullPage: true })
  await row.getByRole('button', { name: /^Выплачено/ }).click()
  await card.locator('.fotbig').getByText(/50\s000/).waitFor()
  // остаток — наличными: без чека, сотрудник жмёт «Получил»
  const row2 = card.locator('.payrow', { hasText: 'Зарплата Айгерим' })
  await row2.locator('.paysub').click()
  await row2.getByPlaceholder(/Выплата, ₸/).waitFor()
  await row2.locator('.offtag.on', { hasText: /^официально/ }).waitFor()                     // первая выплата — официально
  await row2.locator('a.undo').first().waitFor()                                                  // отменить ошибочную выплату можно прямо здесь
  // HEAD 04.12: развёрнутая сводка человека — проекты, смены, месяцы, выплаты
  await row2.getByRole('button', { name: /Подробно: проекты/ }).click()
  const sh = h.locator('.sheetbox .pslip')
  await sh.locator('.pmonths button.on').waitFor()
  await sh.getByText('Выплаты').waitFor()
  await sh.getByText(/официально/).first().waitFor()
  await h.waitForTimeout(400)
  await h.screenshot({ path: `${shots}/zarplata-svodka.png` })
  await h.locator('.sheetbox .x').click()
  await row2.getByPlaceholder(/Выплата, ₸/).fill('50000')
  await row2.locator('.segf.accs').getByRole('button', { name: 'Наличные' }).click()
  await row2.getByRole('button', { name: /^Выплачено/ }).click()
  await card.getByText(/всем всё выплачено/).waitFor()
  await card.getByText(/Наличные ждут «Получил»: Зарплата Айгерим/).waitFor()
  assert.ok(await h.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), 'шире экрана')
  await h.screenshot({ path: `${shots}/zarplata-3.png`, fullPage: true })
  const fot = await call(1000, '/fin/payday')
  const fr = await call(1000, '/fin/payroll/' + fot.month)
  assert.strictEqual(fr.paid_official, 100000, 'официально 100 000, наличными — неофициально')
  const sent = (await call(1000, '/_e2e/sent')).filter(x => x.tg === 7100 && /Зарплата за/.test(x.text || ''))
  assert.strictEqual(sent.length, 2, 'два сообщения сотруднику')
  assert.ok(/Осталось получить/.test(sent[0].text) && /наличными/.test(sent[1].text) && /выплачено всё/.test(sent[1].text))
  // HEAD 04.12: сводка человека со сменами по проектам — саппорт с тремя сменами на двух объектах прошлого месяца
  await call(1000, '/_e2e/consts', { 'pay.final_day': 5, 'pay.support.shift': 10000, 'shift.hours': 10 })
  const s2 = await call(7101, '/register', { full_name: 'Сводка Ерлан' })
  await call(1000, `/people/${s2.id}`, { role_code: 'support', zones: ['mural'] })
  const d0 = `${ym}-1`
  execSync(`psql ${process.env.ARTGAME_DATABASE_URL} -qc "INSERT INTO objects (id, title, city) VALUES (9701, 'Школа № 12, холл', 'Астана'), (9702, 'Кофейня Bloom', 'Алматы') ON CONFLICT DO NOTHING;
    INSERT INTO shifts (client_uid, person_id, object_id, zone_code, started_at, ended_at, status, kind, trip, role_code) VALUES
    (gen_random_uuid(), ${s2.id}, 9701, 'mural', '${d0}0 09:00+05', '${d0}0 19:00+05', 'approved', 'work', false, 'support'),
    (gen_random_uuid(), ${s2.id}, 9701, 'mural', '${d0}1 09:00+05', '${d0}1 19:00+05', 'approved', 'work', false, 'support'),
    (gen_random_uuid(), ${s2.id}, 9702, 'mural', '${d0}4 08:00+05', '${d0}4 18:00+05', 'approved', 'road', true, 'support')"`)
  await call(1000, `/fin/payroll/${ym}/compute`, {})
  const fr2 = await call(1000, '/fin/payroll/' + ym)
  const er = fr2.rows.find(x => x.name === 'Сводка Ерлан')
  const kc = await call(1000, `/fin/payee/${er.id}/card?ym=${ym}`)
  assert.strictEqual(kc.shifts, 3, 'три смены в сводке')
  assert.strictEqual(kc.projects.length, 2, 'два проекта')
  assert.strictEqual(kc.hours, 30, '30 часов')
  const h2 = await open(b, 1000)
  const row3 = h2.locator('.card.payday .payrow', { hasText: 'Сводка Ерлан' })
  await row3.locator('.head').click()
  // HEAD 04.12: «премия от HEAD» — своя кнопка, сразу в начисления и сообщение сотруднику
  await row3.getByRole('button', { name: /Премия от HEAD/ }).click()
  await row3.getByPlaceholder('Премия, ₸').fill('20000')
  await row3.getByPlaceholder(/увидит сотрудник/).fill('лучший объект месяца')
  await h2.waitForTimeout(200)
  await h2.screenshot({ path: `${shots}/zarplata-premiya.png` })
  await row3.getByRole('button', { name: /^Начислить премию/ }).click()
  await row3.getByText('Премия от HEAD: лучший объект месяца').waitFor()
  assert.ok((await call(1000, '/_e2e/sent')).some(x => x.tg === 7101 && /Премия от HEAD/.test(x.text || '')), 'сотруднику — сообщение о премии')
  await row3.getByRole('button', { name: /Подробно: проекты/ }).click()
  const sh2 = h2.locator('.sheetbox .pslip')
  await sh2.locator('.pproj').first().locator('summary').click()
  await sh2.getByText(/командировка/).count()
  await sh2.locator('.pproj', { hasText: 'Школа № 12' }).getByText(/Саппорт|support/).first().waitFor()
  await sh2.getByText('Отработано').waitFor()
  await h2.waitForTimeout(500)
  assert.ok(await h2.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), 'шире экрана')
  await h2.screenshot({ path: `${shots}/zarplata-svodka-proekty.png` })
  const pc = await open(b, 1000, 1440)
  await pc.locator('.card.payday').getByText(/Зарплата за/).waitFor()
  await pc.screenshot({ path: `${shots}/zarplata-pk.png` })
  await b.close()
  console.log('zarplata ok')
})().catch(e => { console.error(e); process.exit(1) })

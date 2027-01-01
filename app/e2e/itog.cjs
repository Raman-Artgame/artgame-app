const { chromium } = require('playwright')
const { execSync } = require('child_process')
const assert = require('assert')
// «Команда» по отделам (HEAD 11.11): раскрыть отдел и человека
const person = async (h, name) => {
  const r = h.locator('.person', { hasText: name }).first()
  // HEAD 08.12: карточка человека на весь экран — вернуться к списку, если открыт другой
  if (await h.locator('.tmcard').count() && !(await h.locator('.tmcard', { hasText: name }).count())) await h.locator('.tmback').click()
  if (!(await h.locator('.tmcard').count())) await h.locator('.dept').first().waitFor()
  if (!(await r.locator('.pedit').count())) {
    if (!(await h.locator('.tmcard').count())) {
      if (!(await r.count())) await h.locator('.dept', { hasText: name }).first().locator('.head').click()
      await h.locator('.prow', { hasText: name }).first().click()
      await h.locator('.tmcard').waitFor()
    }
    if (!(await r.locator('.pedit').count())) await h.locator('.tmset .tmhead').click()   // «Настройки HEAD» внизу карточки
  }
  await r.locator('.pedit').waitFor()
  return r
}
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const act = async (p, name) => { const b = p.locator('.hero').getByRole('button', { name, exact: true }); if (!(await b.count())) await p.locator('.hero .morebtn').click(); await b.first().click() }   // редкие действия — под «Ещё действия» (HEAD 14.11)
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const bxCalls = async () => (await fetch(API + '/_e2e/bx_calls')).json()
const shots = process.env.SHOTS || '/var/tmp'

async function open(b, id, vp) {
  const ctx = await b.newContext({ viewport: vp || { width: 390, height: 800 } })
  const p = await ctx.newPage()
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
  await p.goto('http://127.0.0.1:4173/')
  return p
}
const mopFrame = p => p.frames().find(f => f.url().includes('/api/p/mop/'))
// Меню: до шести кнопок, остальное в листе «Ещё»
async function tab(p, name) {
  const nav = p.locator('nav')
  const re = new RegExp(`^${name}\\s*\\d*$`)   // у кнопки может быть счётчик: «Лиды1»
  await nav.locator('button').first().waitFor()   // меню успело появиться (у HEAD «Команда» теперь в нижней строке)
  if (await nav.getByRole('button', { name: re }).waitFor({ timeout: 1500 }).then(() => true, () => false)) return nav.getByRole('button', { name: re }).click()
  await nav.locator('button').last().click()   // «Ещё» (или имя открытой оттуда вкладки)
  await p.locator('.sheetbox').getByRole('button', { name, exact: true }).click()
}
async function dealsOpen(p) {
  await tab(p, 'Сделки')
  await p.locator('.kb .kcol, .kphone, .kstages').first().waitFor({ state: 'attached' })   // компьютер — канбан, телефон — стадии кнопками
}
async function card(p, id) {
  await dealsOpen(p)
  await p.locator('.card input[placeholder^="Номер"]').fill(String(id))
  await p.locator('.kc', { hasText: `№ ${id}` }).first().click()
  await p.locator('.hero .steps').waitFor()
}
// окно «Расчёт и КП» из сделки (HEAD 26.11): рабочее место МОП в режиме tools поверх карточки
async function toolsFrame(p) {
  await p.locator('.toolsov iframe').waitFor()
  for (let i = 0; i < 80; i++) { const f = p.frames().find(x => x.url().includes('/api/p/mop/') && x.url().includes('mode=tools')); if (f) return f; await p.waitForTimeout(250) }
  throw new Error('нет окна «Расчёт и КП»')
}
const step = (p, name) => p.locator('.hero .steps > div', { hasText: name }).click()


;(async () => {
  // HEAD 30.11 (ФОК Атырау): «расчёт в калькуляторе ориентировочный, итог почти всегда другой — зачем так жёстко связывать».
  // Сумма сделки = «Итог с клиентом»: МОП вписывает сам; другой, чем калькулятор, — с причиной; HEAD видит это в паспорте.
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'HEAD' })
  await fetch(API + '/_e2e/consts', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ vat: '16' }) })
  const m = await call(6000, '/register', { full_name: 'Ануар', phone: '+7 701 111 22 33' })
  await call(1000, `/people/${m.id}`, { role_code: 'mop', zones: ['sales'], bitrix_user_id: 4565 })
  const r = await call(6000, '/bx/deals/1601/price/save', { service: 'mural', area: 60, level: 'medium', extras: ['height'] })
  assert.strictEqual(r.bx, 'ok')
  const p = await open(b, 6000, { width: 390, height: 844 })
  await card(p, 1601)
  await step(p, 'Расчёт')
  const box = p.locator('.card.calcsum .kpagree')
  await box.getByRole('button', { name: 'Итог с клиентом' }).click()
  const inp = box.locator('input[inputmode=numeric]')
  assert.strictEqual(await inp.inputValue(), '1 310 000', 'подставлен расчёт калькулятора')
  assert.strictEqual(await box.locator('label', { hasText: 'Почему другая сумма' }).count(), 0, 'совпал с расчётом — причина не нужна')
  await inp.fill('1450000')
  await box.locator('label', { hasText: 'Почему другая сумма' }).waitFor()
  assert.ok(await box.getByRole('button', { name: /^Записать/ }).isDisabled(), 'без причины не записать')
  await box.locator('input[placeholder^="Напишите причину"]').fill('сумма по договору, согласована до калькулятора')
  await box.locator('p', { hasText: 'разница' }).waitFor()
  await p.waitForTimeout(300); await p.screenshot({ path: `${shots}/itog-1-forma.png`, fullPage: true })
  const n0 = (await bxCalls()).length
  await box.getByRole('button', { name: /^Записать/ }).click()
  await p.locator('.kpagree.on', { hasText: 'Итог с клиентом: 1 450 000' }).first().waitFor()
  const up = (await bxCalls()).slice(n0).find(c => c.method === 'crm.deal.update')
  assert.strictEqual(up.params.fields.OPPORTUNITY, 1450000)
  await p.waitForTimeout(300); await p.screenshot({ path: `${shots}/itog-2-zapisan.png`, fullPage: true })
  // калькулятор после итога сумму не трогает
  const n1 = (await bxCalls()).length
  await call(6000, '/bx/deals/1601/price/save', { service: 'mural', area: 70, level: 'medium', extras: ['height'] })
  const up2 = (await bxCalls()).slice(n1).find(c => c.method === 'crm.deal.update')
  assert.ok(up2 && !('OPPORTUNITY' in up2.params.fields), 'пересчёт пишет нормы, не сумму')
  await step(p, 'КП')
  await p.locator('.kpagree.on', { hasText: 'калькулятор давал' }).first().waitFor()
  await p.waitForTimeout(300); await p.screenshot({ path: `${shots}/itog-3-kp.png`, fullPage: true })
  // Анна 30.11: «у других завершённых объектов нет этой функции» — итог вписывается и в шагах «Оплата» и «Закрытие»
  await call(1000, '/bx/deals/1601/stage', { stage: 'UC_BMKDS4' })
  await p.reload(); await card(p, 1601)
  await step(p, 'Закрытие')
  const cl = p.locator('.card', { hasText: 'Сумма сделки' }).last()
  await cl.locator('.kpagree.on', { hasText: 'Итог с клиентом: 1 450 000' }).waitFor()
  await cl.getByRole('button', { name: 'Поменять итог' }).click()
  await cl.locator('input[inputmode=numeric]').waitFor()
  await p.waitForTimeout(300); await p.screenshot({ path: `${shots}/itog-4-zakrytie.png`, fullPage: true })
  await cl.getByRole('button', { name: 'Отмена' }).click()
  await step(p, 'Оплата')
  await p.locator('.card', { hasText: 'Поступило' }).locator('.kpagree.on').waitFor()
  await b.close()
  console.log('itog: ok')
})().catch(e => { console.error(e); process.exit(1) })

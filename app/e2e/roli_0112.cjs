// Прогон ролей (HEAD 01.12 «каждый день вопросы, сырое приложение» → «делаем все»): МОП — шаг карточки по стадии Битрикса,
// одна полоска, выбор ИП в «Договоре» и «Без ИП» без документов, «Закрыть неуспешно» после аванса — в «Ещё действия»,
// «Сделки» открываются на доске со сделками; куратор ГИП — «Мои объекты» первой вкладкой; художник — на любой объект,
// саппорт — только куда поставили; HEAD — «Ждёт вашего решения» наверху Пульта. Скриншоты на ширине iPhone.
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
const shots = process.env.SHOTS || '/var/tmp'
const PNG = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='

async function open(b, id) {
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 })
  const p = await ctx.newPage()
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
  await p.goto('http://127.0.0.1:4173/')
  await p.locator('nav button').first().waitFor()
  return p
}
async function tab(p, name) {
  const b = p.locator('nav button').filter({ hasText: new RegExp(`^${name}\\s*\\d*$`) })
  if (await b.count()) return b.first().click()
  await p.locator('nav button').last().click()
  await p.locator('.sheetbox').getByRole('button', { name, exact: true }).click()
}
const fits = async (p, what) => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), `${what}: ничего не уезжает вбок`)

;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'HEAD' })
  const ids = {}
  for (const [tg, name, role, zones, bxu] of [[6000, 'Ануар', 'mop', ['sales'], 4565], [6100, 'Айдана', 'lead_artist', ['mural'], null],
    [6300, 'Ерлан', 'artist', ['mural'], null]]) {
    ids[tg] = (await call(tg, '/register', { full_name: name })).id
    await call(1000, `/people/${ids[tg]}`, { role_code: role, zones, ...(bxu ? { bitrix_user_id: bxu } : {}) })
  }
  // сделка 1601: аванс пришёл, HEAD передал в производство (куратор — Айдана); расчёт в приложении не делали — как у старых сделок
  await raw('/_e2e/deal/1601', { STAGE_ID: 'FINAL_INVOICE' })
  const pay = await call(6000, '/bx/deals/1601/payment', { client_uid: '7c1d2e3f-4a5b-4c6d-8e7f-901234567801', amount: 300000,
    op_date: new Date().toISOString().slice(0, 10), account: 'cash', receipt: PNG })
  assert.ok(pay.ok || pay.row, 'аванс внесён: ' + JSON.stringify(pay).slice(0, 200))
  const day = n => new Date(Date.now() + n * 864e5).toISOString().slice(0, 10)
  const pr = await call(1000, '/bx/deals/1601/production', { gip_id: ids[6100], gip2_id: 0, start: day(1), end: day(9), no_advance: false })
  assert.ok(!pr.detail, 'в производство: ' + JSON.stringify(pr).slice(0, 200))
  await raw('/_e2e/deal/1601', { STAGE_ID: 'UC_AV00QK' })

  // 1. МОП: «Сделки» открываются на «В работе» — в «Продажах» пусто
  const m = await open(b, 6000)
  await tab(m, 'Сделки')
  await m.locator('.kbseg button.on', { hasText: 'В работе' }).waitFor()
  await m.locator('.card input[placeholder^="Номер"]').fill('1601')
  await m.locator('.kc', { hasText: '№ 1601' }).first().click()
  await m.locator('.hero .steps').waitFor()
  await m.waitForTimeout(800)
  // шаг — по стадии: до «В работе» всё пройдено, «Расчёт» — «пропущен» (в приложении не считали), следующий — «Закрытие»
  const st = await m.locator('.hero .steps > div').evaluateAll(a => a.map(x => x.innerText.trim() + ':' + x.className))
  assert.ok(st.find(x => x.startsWith('Расчёт')).includes('skip'), 'расчёт пропущен: ' + st)
  assert.ok(st.find(x => x.startsWith('Закрытие')).includes('next'), 'следующий — закрытие: ' + st)
  assert.match(await m.locator('.hero .nextstep').innerText(), /Закрытие/)
  // одна полоска: путь эстафеты в карточке — только строка «Дальше»
  assert.strictEqual(await m.locator('.hero .dpbar').count(), 0, 'вторая полоска убрана')
  // «Закрыть неуспешно» — не в шапке, а в «Ещё действия»
  assert.strictEqual(await m.locator('.hero .losebtn').count(), 0, 'в шапке кнопки нет')
  await m.locator('.hero .morebtn').click()
  await m.locator('.hero .moreacts').getByRole('button', { name: 'Закрыть неуспешно' }).waitFor()
  await m.locator('.hero .morebtn').click()
  await m.evaluate(() => window.scrollTo(0, 0))
  await fits(m, 'карточка сделки')
  await m.screenshot({ path: `${shots}/roli-1-mop-sdelka-v-rabote.png` })

  // 2. «Договор»: через что проходит сделка — здесь, до документов; «Без ИП» — без договора, счёта и реквизитов
  await m.locator('.hero .steps > div', { hasText: 'Договор' }).click()
  const via = m.locator('.viapick')
  await via.waitFor()
  assert.match(await via.innerText(), /договор, счёт, АВР и налог/)
  assert.ok(await m.locator('h3', { hasText: /^Документы$/ }).count(), 'с ИП документы на месте')
  await m.screenshot({ path: `${shots}/roli-2-mop-dogovor-ip.png`, fullPage: true })
  await via.getByRole('button', { name: /Без ИП/ }).click()
  await m.getByText('Без ИП и документов: договор, счёт, АВР и реквизиты не нужны').waitFor()
  assert.strictEqual(await m.locator('h3', { hasText: /^Документы$/ }).count(), 0, 'без ИП блока документов нет')
  assert.strictEqual(await m.getByRole('button', { name: /реквизиты клиента/ }).count(), 0)
  await m.screenshot({ path: `${shots}/roli-3-mop-dogovor-bez-ip.png`, fullPage: true })

  // 3. Куратор ГИП: открывается на «Мои объекты», по объекту — «поставь людей»
  const g = await open(b, 6100)
  assert.match(await g.locator('nav button').first().innerText(), /Мои объекты/)
  await g.locator('.gipobj', { hasText: '№ 1601' }).waitFor()
  await g.locator('.gipobj .gtodo', { hasText: 'Поставь людей' }).waitFor()
  await fits(g, 'Мои объекты')
  await g.screenshot({ path: `${shots}/roli-4-gip-moi-obekty.png` })
  await g.locator('.gipobj .gtodo').getByRole('button', { name: 'Поставить людей' }).click()
  await g.locator('h3', { hasText: 'Команда' }).waitFor()
  // в «Проектах» свой объект первым, с пометкой
  await g.getByRole('button', { name: '← Проекты' }).click()
  assert.match(await g.locator('.pcard').first().innerText(), /ты куратор/)

  // 4. Художник (HEAD 01.12 «только саппортов касается»): не поставили — объект всё равно виден, смену начать можно
  const a = await open(b, 6300)
  await a.locator('nav').waitFor(); await a.waitForTimeout(500)
  assert.strictEqual(await a.getByText('Тебя пока не поставили ни на один объект').count(), 0, 'художника не держим')
  const dict = await call(6300, '/work/dict')
  assert.ok(!dict.crew_only && dict.objects.some(o => o.id), 'художник видит объект без команды')

  // 5. HEAD: «Ждёт вашего решения» выше кнопок расходов
  const h = await open(b, 1000)
  await h.locator('h3', { hasText: 'Ждёт вашего решения' }).waitFor()
  const order = await h.locator('.wrap h3').evaluateAll(a => a.map(x => x.innerText.trim()))
  assert.ok(order.indexOf('Ждёт вашего решения') < order.indexOf('Расходы'), 'решения выше расходов: ' + order.slice(0, 5))
  await h.screenshot({ path: `${shots}/roli-6-head-pult.png` })
  // 6. вышла новая сборка, пока приложение открыто — при возврате в него полоса «Обновить» (HEAD 01.12)
  assert.strictEqual(await h.locator('.newver').count(), 0)
  await h.route('http://127.0.0.1:4173/', r => r.fulfill({ contentType: 'text/html', body: '<script type="module" src="/assets/index-NEWBUILD.js"></script>' }))
  await h.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
  await h.locator('.newver', { hasText: 'Вышло обновление' }).waitFor()
  await h.screenshot({ path: `${shots}/roli-7-novaya-versiya.png` })
  await b.close()
  console.log('OK: шаг сделки по стадии, ИП в «Договоре», «Без ИП» без документов, «Мои объекты» куратора, художник выходит на любой объект, решения наверху Пульта, полоса «Обновить»')
})().catch(e => { console.error(e); process.exit(1) })

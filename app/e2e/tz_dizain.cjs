// Сквозной тест «ТЗ дизайнеру» (HEAD 26.11 «все окей, давай начинаем работу»): МОП на одном экране ставит задачу со сроком,
// материалами и лёгким брифом → клиент по ссылке без входа проходит бриф-игру из 5 уровней (RU/ҚАЗ) и прикладывает фото → у дизайнера «Сегодня»,
// доска со сроками и карточка с ТЗ → «Вопрос МОП» → строка у МОП в «Сегодня» → ответ возвращает задачу в работу.
// API — e2e/fake_api.py (Битрикс подменён); экран — vite preview :4173.
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const assert = require('assert')
// новый вход: забыть раздел и открытую карточку (после обновления приложение их восстанавливает — HEAD 04.12)
const fresh = async p => { await p.evaluate(() => Object.keys(sessionStorage).filter(k => /^artgame\.(where|open)\./.test(k)).forEach(k => sessionStorage.removeItem(k))); await p.reload() }
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const raw = async (path, body) => (await fetch(API + path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })).json()
const bxCalls = async () => (await fetch(API + '/_e2e/bx_calls')).json()
const shots = process.env.SHOTS || '/var/tmp'

async function open(b, id) {
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, timezoneId: 'Asia/Almaty' })
  const p = await ctx.newPage()
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
  await p.route('https://upload.example/**', r => r.fulfill({ contentType: 'application/json', body: JSON.stringify({ id: 'drvBIG00000301' }) }))
  await p.goto('http://127.0.0.1:4173/')
  return p
}
async function tab(p, name) {
  const nav = p.locator('nav')
  const re = new RegExp(`^${name}\\s*\\d*$`)
  await nav.locator('button').first().waitFor()
  if (await nav.getByRole('button', { name: re }).waitFor({ timeout: 1500 }).then(() => true, () => false)) return nav.getByRole('button', { name: re }).click()
  await nav.locator('button').last().click()
  await p.locator('.sheetbox').getByRole('button', { name, exact: true }).click()
}
const fits = async (p, what) => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), `${what}: ничего не уезжает вбок`)

const PNG = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==', 'base64')
;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'HEAD' })
  const ids = {}
  for (const [tg, name, role, zones, bxu] of [[6000, 'Ануар', 'mop', ['sales'], 4565], [7100, 'Малика', 'designer_asst', ['design'], 4693]]) {
    ids[tg] = (await call(tg, '/register', { full_name: name })).id
    await call(1000, `/people/${ids[tg]}`, { role_code: role, zones, bitrix_user_id: bxu })
  }
  const soon = new Date(Date.now() + 5 * 864e5).toLocaleDateString('sv-SE', { timeZone: 'Asia/Almaty' })   // через 5 дней по Алматы

  // 1. МОП: «Нужен дизайн» — один экран. Без срока кнопка не нажимается.
  const m = await open(b, 6000)
  let up = 400
  await m.unroute('https://upload.example/**')
  await m.route('https://upload.example/**', r => r.fulfill({ contentType: 'application/json', body: JSON.stringify({ id: 'drvBIG00000' + (++up) }) }))
  await tab(m, 'Сделки')
  await m.locator('.card input[placeholder^="Номер"]').fill('1601')
  await m.locator('.kc', { hasText: '№ 1601' }).first().click()
  await m.locator('.dtdeal').getByRole('button', { name: '+ Нужен дизайн' }).click()
  const sh = m.locator('.sheetbox')
  await sh.locator('input').first().fill('Школа: коридоры и столовая')
  assert.ok(await sh.getByRole('button', { name: 'Отправить дизайнеру' }).isDisabled(), 'без срока эскиза не отправить')
  await sh.locator('input[type=date]').first().fill(soon)
  await sh.locator('.dtmat input[type=file]').last().setInputFiles([
    { name: 'Стена 1.png', mimeType: 'image/png', buffer: PNG }, { name: 'Стена 2.png', mimeType: 'image/png', buffer: PNG },
    { name: 'Развёртка 2 этаж.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4') }])
  await sh.locator('.dtstrip .dtthumb').nth(2).waitFor()
  for (const x of ['Дети', 'Графика', 'Энергия']) await sh.locator('.dtq button', { hasText: x }).click()
  await sh.locator('textarea').fill('Каждый этаж своя тема. Без чёрного. Логотип школы.')
  // HEAD 04.12 «нечаянно вылетел — чтобы данные не терялись»: окно закрылось — при новом открытии всё на месте
  await sh.locator('.x').click()
  await m.locator('.dtdeal').getByRole('button', { name: '+ Нужен дизайн' }).click()
  await sh.getByText('Вернул черновик').waitFor()
  assert.strictEqual(await sh.locator('input').first().inputValue(), 'Школа: коридоры и столовая')
  assert.strictEqual(await sh.locator('textarea').inputValue(), 'Каждый этаж своя тема. Без чёрного. Логотип школы.')
  assert.strictEqual(await sh.locator('input[type=date]').first().inputValue(), soon)
  await m.waitForTimeout(400)
  await fits(m, 'окно «Нужен дизайн»')
  await m.screenshot({ path: `${shots}/tz-1-mop-nuzhen-dizain.png` })
  await sh.locator('.mbody').evaluate(e => e.scrollTo(0, e.scrollHeight)); await m.waitForTimeout(300)
  await m.screenshot({ path: `${shots}/tz-1b-mop-nuzhen-dizain-niz.png` })
  const before = (await bxCalls()).length
  await sh.getByRole('button', { name: /клиенту бриф ссылкой/ }).click()
  await m.locator('.sheetbox .dtlink').waitFor()
  const url = (await m.locator('.sheetbox .dtlink').textContent()).match(/https?:\S+brief=\S+/)[0]
  await m.screenshot({ path: `${shots}/tz-2-mop-ssylka.png` })
  assert.strictEqual(await m.evaluate(() => Object.keys(localStorage).filter(k => k.startsWith('artgame.needdesign.')).length), 0, 'черновик стёрт после отправки')
  await m.locator('.sheetbox .x').click()
  await m.locator('.dtdeal .dtrow', { hasText: 'Школа' }).waitFor()
  assert.strictEqual((await bxCalls()).length, before, 'постановка задачи в Битрикс не пишет')

  // 2. Клиент: ссылка без входа и без Telegram — бриф-игра из 5 уровней (01.12): отрасль, стены, свайп стилей, цвет и сюжет, фото
  const cctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, timezoneId: 'Asia/Almaty' })
  const c = await cctx.newPage()
  await c.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
  await c.goto('http://127.0.0.1:4173/?' + url.split('?')[1])
  await c.locator('.cbq', { hasText: 'Где будем рисовать?' }).waitFor()
  assert.match(await c.locator('.cbtask').textContent(), /Школа: коридоры и столовая/)
  assert.match(await c.locator('.cblvl').textContent(), /Уровень 1 из 5/)
  assert.strictEqual(await c.locator('nav').count(), 0, 'клиенту приложение не показываем')
  assert.ok(await c.getByRole('button', { name: 'Дальше' }).isDisabled(), 'без отрасли дальше нельзя')
  await c.locator('.cbtiles button', { hasText: 'Дети и школы' }).click()
  await c.locator('.cbchips button', { hasText: 'Школа, вуз' }).click()
  await c.getByRole('button', { name: 'Дальше' }).click()
  // уровень 2: две стены
  await c.locator('.cbchips button', { hasText: '2–3' }).click()
  await c.locator('.cbwall').nth(0).locator('button', { hasText: 'Коридор' }).click()
  await c.locator('.cbwall').nth(0).locator('button', { hasText: '30–100 м²' }).click()
  await c.locator('.cbwall').nth(1).locator('button', { hasText: 'Главная стена' }).click()
  await c.locator('.cbwall').nth(1).locator('button', { hasText: '10–30 м²' }).click()
  await c.locator('.cbchips button', { hasText: 'Все в одном стиле' }).click()
  await fits(c, 'бриф клиента')
  await c.screenshot({ path: `${shots}/tz-3-klient-brif.png` })
  await c.locator('.cblang button', { hasText: 'ҚАЗ' }).click()
  await c.locator('.cbq', { hasText: 'Қандай қабырғалар?' }).waitFor()
  await c.screenshot({ path: `${shots}/tz-3b-klient-brif-kaz.png` })
  await c.locator('.cblang button', { hasText: 'RU' }).click()
  await c.getByRole('button', { name: 'Дальше' }).click()
  // уровень 3: колода стилей — первый ♥, остальные ✕
  const n = +(await c.locator('.cbswipe .cbmuted').textContent()).split('/')[1]
  assert.ok(n >= 7, 'в колоде отрасли не меньше 7 картинок')
  await c.locator('.cbswipe .yes').click()
  for (let k = 1; k < n; k++) await c.locator('.cbswipe .no').click()
  await c.locator('.cbend', { hasText: 'Стиль понятен!' }).waitFor()
  await c.getByRole('button', { name: 'Дальше' }).click()
  // уровень 4: палитра и сюжет
  await c.locator('.cbpals button', { hasText: 'Тёплые сливки' }).click()
  await c.locator('.cbchips button', { hasText: 'Звери' }).click()
  await c.locator('.cbchips button', { hasText: 'Энергия' }).click()
  await c.getByRole('button', { name: 'Дальше' }).click()
  // уровень 5: фото стены, бюджет, контакт
  await c.locator('.cbupload input').setInputFiles({ name: 'stena.png', mimeType: 'image/png', buffer: PNG })
  await c.locator('.cbpic.ok').waitFor()
  await c.locator('.cbchips button', { hasText: '1–3 млн ₸' }).click()
  await c.locator('.cbfield input').nth(0).fill('Космос и планеты')
  await c.locator('.cbfield input').nth(1).fill('завуч Айгерим')
  await fits(c, 'бриф клиента, последний шаг')
  await c.screenshot({ path: `${shots}/tz-4-klient-foto.png` })
  await c.getByRole('button', { name: 'Отправить' }).click()
  await c.locator('.cbdone').waitFor()
  await c.screenshot({ path: `${shots}/tz-5-klient-spasibo.png` })

  // 3. Дизайнер: «Сегодня», доска со сроком, карточка — ТЗ МОП, бриф клиента, материалы
  const d = await open(b, 7100)
  await tab(d, 'Дизайн')
  await d.locator('.dttoday').waitFor()
  await d.locator('.dtback .dtrow', { hasText: 'Школа' }).waitFor()      // клиент заполнил бриф — «Ответили»
  assert.match(await d.locator('.dtstage.new .dtrow').first().textContent(), /Школа.*эскиз к.*бриф клиента ✓.*материалы 4.*5 дней/)
  await fits(d, 'место дизайнера')
  await d.screenshot({ path: `${shots}/tz-6-dizainer-segodnya.png`, fullPage: true })
  await d.locator('.dtstage.new .dtrow', { hasText: 'Школа' }).click()
  const ds = d.locator('.sheetbox')
  await ds.locator('.dtstrip .dtthumb').nth(3).waitFor()
  assert.match(await ds.locator('.dtbox').first().textContent(), /ТЗ от МОП · Ануар.*Дети.*Графика.*Энергия.*Без чёрного/)
  assert.match(await ds.locator('.dtbox').nth(1).textContent(), /Бриф клиента.*Дети и школы → Школа, вуз.*1\) Коридор, 30–100 м²; 2\) Главная стена, 10–30 м².*Нравится ♥.*Тёплые сливки.*Звери.*1–3 млн ₸.*Космос и планеты.*завуч Айгерим/)
  await d.waitForTimeout(400)
  await fits(d, 'карточка задачи')
  await d.screenshot({ path: `${shots}/tz-7-dizainer-kartochka.png` })
  // «Вопрос МОП» — задача уходит в «Сбор информации»
  await ds.getByRole('button', { name: 'Вопрос МОП' }).click()
  await ds.locator('.dtbox textarea').fill('Логотип есть в векторе? Пришлите файлом.')
  await ds.getByRole('button', { name: 'Спросить' }).click()
  await ds.locator('.dtmsg.ask', { hasText: 'Логотип есть в векторе' }).waitFor()
  await d.waitForFunction(() => document.querySelector('.sheetbox select')?.value === 'info')
  await ds.locator('.mbody').evaluate(e => e.scrollTo(0, e.scrollHeight)); await d.waitForTimeout(300)
  await d.screenshot({ path: `${shots}/tz-7b-dizainer-kartochka-niz.png` })
  await ds.locator('.x').click()

  // 4. МОП: строка в «Сегодня», ответ из карточки сделки возвращает задачу в работу
  await fresh(m)   // как при новом входе: раздел и карточка не восстанавливаются (HEAD 04.12)
  const q = m.locator('.qrow', { hasText: 'спрашивает' })
  await q.waitFor()
  assert.match(await q.textContent(), /№ 1601.*дизайнер Малика спрашивает: Логотип есть в векторе/)
  await m.screenshot({ path: `${shots}/tz-8-mop-segodnya.png` })
  await q.locator('.qmain').click()
  const ask = m.locator('.dtdeal .dtask')
  await ask.waitFor()
  assert.match(await m.locator('.dtdeal .dtsub').textContent(), /клиент заполнил бриф/)
  await ask.locator('textarea').fill('Да, отправил в материалы.')
  await ask.scrollIntoViewIfNeeded(); await m.waitForTimeout(300)
  await m.screenshot({ path: `${shots}/tz-9-mop-vopros.png` })
  await ask.getByRole('button', { name: 'Ответить' }).click()
  await ask.waitFor({ state: 'detached' })
  assert.match(await m.locator('.dtdeal .dtrow', { hasText: 'Школа' }).textContent(), /Малика.*Взято в работу/)
  // у дизайнера — «Ответили»
  await d.getByRole('button', { name: 'Обновить' }).click()
  await d.locator('.dtback .dtrow', { hasText: 'Школа' }).waitFor()
  assert.match(await d.locator('.dtstage.work .dtrow').first().textContent(), /Школа/)
  // 5. HEAD 28.11: срок прошёл — у дизайнера карточка горит, на Пульте строка «Дизайн просрочен» со списком
  execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -qAtc "UPDATE design_tasks SET deadline = (now() AT TIME ZONE 'Asia/Almaty')::date - 2 WHERE deal_id = 1601"`)
  await d.getByRole('button', { name: 'Обновить' }).click()
  await d.locator('.dtrow', { hasText: 'просрочено' }).first().waitFor()
  await d.screenshot({ path: `${shots}/sroki-dizainer.png` })
  const hp = await open(b, 1000)
  const late = hp.locator('.qrow', { hasText: 'Дизайн просрочен: 1' })
  await late.click()
  await hp.locator('.asklist button', { hasText: /№ 1601 · Малика, 2 дн\. · .*Школа/ }).waitFor()
  await late.scrollIntoViewIfNeeded()
  await hp.screenshot({ path: `${shots}/sroki-pult.png` })
  // 6. HEAD 28.11: единицы — в задаче и в «Кабинете», вкладки «Единицы» нет; на компьютере доска — канбаном
  const task = (await call(7100, '/design/tasks')).items.find(t => t.deal_id === 1601)
  await call(1000, '/_e2e/consts', { 'design.unit.xs': '0,5', 'design.unit.s': '1', 'design.unit.m': '2', 'design.unit.l': '4', 'design.unit.xl': '8', 'pay.design.norm_units': '6' })
  await call(7100, `/design/tasks/${task.id}`, { size: 's' })
  await d.getByRole('button', { name: 'Обновить' }).click()
  await d.locator('.dtrow', { hasText: /S · 1 ед\./ }).first().waitFor()
  assert.strictEqual(await d.locator('.segf button', { hasText: 'Единицы' }).count(), 0, 'вкладку «Единицы» убрали')
  assert.match(await d.locator('.dtunits').textContent(), /Мои единицы за месяц: 0 из 6.*в работе ещё 1/)
  await fits(d, 'место дизайнера с единицами')
  await d.screenshot({ path: `${shots}/ed-1-zadachi.png`, fullPage: true })
  await d.locator('.dtrow', { hasText: 'Школа' }).first().click()
  await d.locator('.sheetbox .dtmeta .tag', { hasText: 'за проект 1 ед.' }).waitFor()
  await d.waitForTimeout(400)
  await d.screenshot({ path: `${shots}/ed-2-kartochka.png` })
  await d.locator('.sheetbox .x').click()
  await tab(d, 'Кабинет')
  await d.getByRole('heading', { name: 'Единицы' }).waitFor()
  await d.getByRole('heading', { name: 'Единицы' }).scrollIntoViewIfNeeded()
  await d.screenshot({ path: `${shots}/ed-3-kabinet.png` })
  const wctx = await b.newContext({ viewport: { width: 1440, height: 900 }, timezoneId: 'Asia/Almaty' })
  const w = await wctx.newPage()
  await w.addInitScript(x => { window.Telegram = { WebApp: { initData: x, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, sign(7100))
  await w.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await w.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
  await w.goto('http://127.0.0.1:4173/')
  await w.locator('.dtkb .dtcol').nth(4).waitFor()
  assert.deepStrictEqual(await w.locator('.dtkb .khead span').allTextContents(), ['Новые', 'В работе', 'Жду клиента', 'Правки', 'Утверждено', 'Неактуально'])
  const kcard = w.locator('.dtcol.work .kc', { hasText: 'Школа' })
  assert.match(await kcard.textContent(), /S · 1 ед\./)
  await w.screenshot({ path: `${shots}/ed-4-kanban.png`, fullPage: true })
  await kcard.dragTo(w.locator('.dtcol.fix'))
  await w.locator('.dtcol.fix .kc', { hasText: 'Школа' }).waitFor()
  assert.strictEqual((await call(7100, '/design/tasks')).items.find(t => t.deal_id === 1601).stage, 'fix')
  await b.close()
  console.log('OK: «Нужен дизайн» одним экраном → бриф клиента по ссылке → «Сегодня» и карточка дизайнера → вопрос МОП и ответ')
})().catch(e => { console.error('FAIL', e.message); process.exit(1) })

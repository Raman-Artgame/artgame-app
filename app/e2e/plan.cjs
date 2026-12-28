// «План» в «Табеле» (HEAD 22.12): HEAD — «Люди», «Проекты», день по нажатию, месяц, карточка объекта; МОП — то же, что HEAD; куратор ГИП — план в «Моих объектах»
// с телефона, «Как на прошлой неделе»; художник — «Где я на неделе». Данные заводит сам (API + psql). Запуск: как tabel.cjs, SHOTS=папка.
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const assert = require('assert')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const shots = process.env.SHOTS || '/var/tmp', scale = +(process.env.SCALE || 1)
const API = 'http://127.0.0.1:8100/api'
const sig = {}
const call = async (id, path, body) => { sig[id] ||= sign(id)
  const r = await fetch(API + path, { method: body ? 'POST' : 'GET', headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sig[id] }, body: body && JSON.stringify(body) })
  const j = await r.json(); if (r.status >= 300) throw new Error(path + ' ' + r.status + ' ' + JSON.stringify(j)); return j }
const sql = q => execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -q -v ON_ERROR_STOP=1`, { input: q })
const iso = d => new Date(d.getTime() + 5 * 36e5).toISOString().slice(0, 10)
const now = new Date(), T = iso(now), wd = (new Date(T + 'T12:00Z').getUTCDay() + 6) % 7
const day = k => iso(new Date(now.getTime() + k * 864e5))      // k — дней от сегодня
const OBJ = [[1767, 'ДЕТСКИЙ САД ГАЛАМАТ', 'Астана'], [1711, 'ШКОЛА КОСШЫ', 'Астана'], [1759, 'ШКОЛА BI', 'Астана'], [1791, 'КОЛЛЕДЖ САРАНЬ', 'Сарань'], [1099, 'АЙНАГУЛЬ, МУРАЛЫ', 'Павлодар']]
const PEOPLE = [[8401, 'Ангелина Вдовина', 'lead_artist'], [8402, 'Елизавета Звягина', 'lead_artist'], [8403, 'Владимир Грузков', 'artist_pro'], [8404, 'Аля Буторина', 'artist'],
  [8405, 'Амина Авсагитова', 'artist'], [8406, 'Индира Урынгалиева', 'artist'], [8407, 'Нур Алпысбаев', 'support'], [8408, 'Анель Вахитова', 'support'], [8409, 'Кай Шокур', 'support'],
  [8410, 'Владимир Маликов', 'print_master'], [8411, 'Арслан Бектемир', 'print_operator'], [8412, 'Анна Тарапата', 'mop']]
const ids = {}
async function seed() {
  await call(1000, '/register', { full_name: 'HEAD' })
  for (const [id, t, c] of OBJ) sql(`INSERT INTO objects (id, title, city, bitrix_stage) VALUES (${id}, '${t}', '${c}', 'UC_AV00QK') ON CONFLICT (id) DO NOTHING`)
  for (const [tg, name, role] of PEOPLE) {
    const p = await call(tg, '/register', { full_name: name }); ids[tg] = p.id
    await call(1000, `/people/${p.id}`, { role_code: role, zones: [role === 'mop' ? 'sales' : role.startsWith('print') ? 'print' : 'mural'] })
  }
  sql(`DELETE FROM plan_days; DELETE FROM plan_objects; DELETE FROM days_off; DELETE FROM shifts WHERE object_id IN (${OBJ.map(o => o[0])});
       UPDATE objects SET gip_person_id=${ids[8401]} WHERE id=1767; UPDATE objects SET gip_person_id=${ids[8402]} WHERE id=1711;
       UPDATE objects SET gip_person_id=${ids[8403]} WHERE id=1759; UPDATE objects SET gip_person_id=${ids[8410]} WHERE id=1791`)
  const shift = (tg, k, o) => sql(`INSERT INTO shifts (client_uid, person_id, object_id, zone_code, started_at, ended_at, status)
    VALUES (gen_random_uuid(), ${ids[tg]}, ${o}, 'mural', '${day(k)}T09:00:00+05:00', '${day(k)}T19:00:00+05:00', 'submitted')`)
  for (const tg of [8401, 8404, 8405, 8407, 8408]) for (let k = -7; k < 0; k++) if ((tg + k) % 3) shift(tg, k, 1767)
  for (let k = -6; k < 0; k++) shift(8402, k, 1711)      // Звягина: 6 дней подряд, дальше стоит в плане → перегруз
  for (const [tg, k] of [[8405, 1], [8405, 2], [8406, 2], [8407, 3], [8409, 9], [8404, 10]]) sql(`INSERT INTO days_off (person_id, day) VALUES (${ids[tg]}, '${day(k)}')`)
  const put = (tg, ks, o) => ks.reduce((q, k) => q.then(() => call(1000, '/plan/cell', { object_id: o, person_id: ids[tg], day: day(k) })), Promise.resolve())
  await call(1000, '/plan/object/1767', { on: true, start: day(-20), due: day(15), need: 4 })
  await call(1000, '/plan/object/1711', { start: day(-30), due: day(24), need: 3 })
  await call(1000, '/plan/object/1759', { start: day(-10), due: day(18), need: 2 })
  await call(1000, '/plan/object/1791', { start: day(5), due: day(8), need: 1 })
  await put(8401, [1, 2, 3, 6], 1767); await put(8404, [0, 1, 2, 3], 1767); await put(8407, [1, 2, 6], 1767); await put(8408, [0, 1, 3, 4], 1767)
  await put(8402, [0, 1, 2], 1711); await put(8406, [0, 1, 3], 1711); await put(8403, [1, 2, 3, 4], 1759); await put(8410, [1, 2], 1759); await put(8410, [2], 1711)
}
async function page(b, id, vp) {
  const ctx = await b.newContext({ viewport: vp, deviceScaleFactor: scale, timezoneId: 'Asia/Almaty', locale: 'ru-RU' })
  const p = await ctx.newPage(), d = sign(id)
  p.on('pageerror', e => { console.error('PAGEERROR', e.message); process.exitCode = 1 })
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'T' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.goto('http://127.0.0.1:4173/')
  return { p, ctx }
}
async function tab(p, name) {
  const nav = p.locator('nav'), btn = nav.getByRole('button', { name, exact: true })
  if (await btn.waitFor({ timeout: 3000 }).then(() => true, () => false)) return btn.click()
  await nav.locator('button').last().click()
  await p.locator('.sheetbox').getByRole('button', { name, exact: true }).click()
}
const noScroll = async p => assert(await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), 'страница шире экрана')

;(async () => {
  await seed()
  const b = await chromium.launch()
  sql(`UPDATE plan_objects SET on_at = now() - interval '10 days'`)
  // HEAD, компьютер
  let { p, ctx } = await page(b, 1000, { width: 1480, height: 900 })
  await tab(p, 'Табель')
  await p.locator('.plsw').getByRole('button', { name: 'План' }).click()
  const row = n => p.locator('.plg tr', { hasText: n })
  await row('Елизавета Звягина').waitFor()
  assert(await row('Елизавета Звягина').locator('.plc.bad').count() >= 1, 'перегруз по дням подряд')
  assert.equal(await row('Владимир Маликов').locator('.plc.dbl').count(), 1)
  await p.locator('.plal button', { hasText: 'в один день на объектах' }).waitFor()
  await p.mouse.move(0, 0); await p.waitForTimeout(400)
  await p.screenshot({ path: shots + '/plan-lyudi.png', fullPage: true })
  await p.getByRole('button', { name: /Только проблемы/ }).click()
  assert.equal(await row('Анель Вахитова').count(), 0)
  await p.getByRole('button', { name: /Только проблемы/ }).click()
  // человек → снять со второго объекта
  await row('Владимир Маликов').locator('.plc.dbl').click()
  await p.locator('.sheetbox .plck', { hasText: 'ШКОЛА КОСШЫ' }).locator('input').click()
  await p.waitForFunction(() => !document.querySelector('.plc.dbl'))
  await p.mouse.move(0, 0); await p.waitForTimeout(400)
  await p.screenshot({ path: shots + '/plan-chelovek.png' })
  await p.keyboard.press('Escape')
  await p.locator('.plcard').getByRole('button', { name: 'Проекты', exact: true }).click()
  await row('ДЕТСКИЙ САД ГАЛАМАТ').locator('.plq').first().waitFor()
  assert(await row('ДЕТСКИЙ САД ГАЛАМАТ').locator('.plq.low').count() >= 1)
  await p.mouse.move(0, 0); await p.waitForTimeout(400)
  await p.screenshot({ path: shots + '/plan-proekty.png', fullPage: true })
  // день по нажатию и обратно
  await p.locator('.plg th.now button').click()
  await p.locator('.pld .plo', { hasText: 'Свободны' }).waitFor()
  await p.locator('.plds button.on').waitFor()
  await p.mouse.move(0, 0); await p.waitForTimeout(400)
  await p.screenshot({ path: shots + '/plan-den.png', fullPage: true })
  await p.locator('.plds button.on').click()
  await p.locator('.plg').waitFor()
  await p.getByRole('button', { name: 'Месяц', exact: true }).click()
  await p.locator('.plgt .gb').first().waitFor()
  await p.locator('.gno', { hasText: 'Нет дат' }).waitFor()
  await p.mouse.move(0, 0); await p.waitForTimeout(400)
  await p.screenshot({ path: shots + '/plan-mesyac.png', fullPage: true })
  await ctx.close()
  // HEAD, телефон
  ;({ p, ctx } = await page(b, 1000, { width: 390, height: 844 }))
  await tab(p, 'Табель')
  await p.locator('.plsw').getByRole('button', { name: 'План' }).click()
  await p.locator('.plg').waitFor(); await noScroll(p)
  await p.mouse.move(0, 0); await p.waitForTimeout(400)
  await p.screenshot({ path: shots + '/plan-telefon-head.png' })
  await ctx.close()
  // куратор ГИП, телефон: сразу день, свой объект, «Как на прошлой неделе»
  ;({ p, ctx } = await page(b, 8401, { width: 390, height: 844 }))
  await tab(p, 'Мои объекты')
  await p.locator('.plcard .plo', { hasText: 'ДЕТСКИЙ САД ГАЛАМАТ' }).waitFor(); await noScroll(p)
  assert.equal(await p.locator('.plcard .plo', { hasText: 'ШКОЛА КОСШЫ' }).count(), 0)
  await p.locator('.plcard').screenshot({ path: shots + '/plan-telefon-den.png' })
  await p.locator('.plcard .plo', { hasText: 'ГАЛАМАТ' }).getByRole('button', { name: '+ поставить' }).click()
  await p.locator('.plm').waitFor()
  await p.locator('.plwk .tzmonth button').last().click()       // следующая неделя
  await p.locator('.plm button.y').first().waitFor({ timeout: 3000 }).catch(() => {})
  await p.getByRole('button', { name: 'Как на прошлой неделе' }).click()
  await p.getByText(/Поставлено: \d+/).waitFor()
  assert(await p.locator('.plm button.y').count() >= 3)
  await noScroll(p); await p.waitForTimeout(400)
  await p.mouse.move(0, 0); await p.waitForTimeout(400)
  await p.screenshot({ path: shots + '/plan-telefon-kurator.png' })
  await ctx.close()
  // МОП (HEAD 28.12 «открыть МОП этот кабинет полноценно»): «Табель» сразу на «Плане», все объекты, ставит людей; в «Факте» нет лидерборда
  for (const [vp, k] of [[{ width: 390, height: 844 }, 'telefon'], [{ width: 1480, height: 900 }, 'pk']]) {
    ({ p, ctx } = await page(b, 8412, vp))
    await tab(p, 'Табель')
    await p.locator('.plg tr', { hasText: 'Кай Шокур' }).waitFor(); await noScroll(p)
    await p.mouse.move(0, 0); await p.waitForTimeout(400)
    await p.screenshot({ path: `${shots}/plan-mop-${k}.png` })
    await p.locator('.plg th.now button').click()
    const co = p.locator('.pld .plo', { hasText: 'ШКОЛА КОСШЫ' })
    await co.getByRole('button', { name: '+ поставить' }).click()
    await p.locator('.sheetbox .plm').waitFor()
    const add = p.locator('.sheetbox select[aria-label="Добавить человека"]')
    if (k === 'telefon') {
      await add.selectOption({ label: (await add.locator('option').allTextContents()).find(x => x.startsWith('Кай Шокур')) })
      await p.locator('.plm button[aria-label^="Кай Шокур"]:not([disabled])').first().click()
      await p.locator('.plm button.y[aria-label^="Кай Шокур"]').waitFor()
    }
    await noScroll(p); await p.waitForTimeout(400)
    await p.screenshot({ path: `${shots}/plan-mop-obekt-${k}.png` })
    await p.keyboard.press('Escape')
    await p.locator('.plsw').getByRole('button', { name: 'Факт' }).click()
    await p.locator('.tzgrid').waitFor(); await noScroll(p)
    assert.equal(await p.getByText('В лидерборд игры').count(), 0)
    await ctx.close()
  }
  // художник: только «Где я на неделе»; план закрыт
  ;({ p, ctx } = await page(b, 8404, { width: 390, height: 844 }))
  await tab(p, 'Кабинет')
  const my = p.locator('.card', { hasText: 'Где я на неделе' })
  await my.waitFor(); await my.getByText('Завтра').waitFor()
  await my.screenshot({ path: shots + '/plan-hudozhnik.png' })
  await assert.rejects(call(8404, '/plan'), /403/)
  await ctx.close(); await b.close()
  console.log('plan OK')
})().catch(e => { console.error(e); process.exit(1) })

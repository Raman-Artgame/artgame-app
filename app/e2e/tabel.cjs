// Табель и выходные (HEAD 01.12): HEAD открывает «Табель» за ноябрь (компьютер и телефон), клетку дня; сотрудник — «Выходные» и «Мой месяц».
// Данные заводит сам: люди через API, смены прошлого месяца, выходные и объекты — psql (ARTGAME_DATABASE_URL). Запуск: как smeny.cjs, SHOTS=папка для скриншотов.
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const assert = require('assert')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const shots = process.env.SHOTS || '/var/tmp'

async function page(b, id, vp, scale = 1) {
  const ctx = await b.newContext({ viewport: vp, deviceScaleFactor: scale, timezoneId: 'Asia/Almaty', locale: 'ru-RU' })
  const p = await ctx.newPage()
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'T' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.goto('http://127.0.0.1:4173/')
  return { p, ctx }
}
async function tab(p, name) {
  const nav = p.locator('nav')
  const btn = nav.getByRole('button', { name, exact: true })
  if (await btn.waitFor({ timeout: 3000 }).then(() => true, () => false)) return btn.click()
  await nav.locator('button').last().click()
  await p.locator('.sheetbox').getByRole('button', { name, exact: true }).click()
}

const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => { const r = await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })
  const j = await r.json(); if (r.status >= 300) throw new Error(path + ' ' + r.status + ' ' + JSON.stringify(j)); return j }
const sql = q => execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -q -v ON_ERROR_STOP=1`, { input: q })
// прошлый месяц — от сегодняшней даты, чтобы тест не зависел от календаря
const now = new Date(), PY_ = now.getMonth() === 0 ? now.getFullYear() - 1 : now.getFullYear(), PM = now.getMonth() === 0 ? 12 : now.getMonth()
const DAYS = new Date(PY_, PM, 0).getDate(), MLABEL = new Date(PY_, PM - 1, 15).toLocaleDateString('ru-RU', { month: 'long', year: 'numeric' })
const iso = (d, h) => `${PY_}-${String(PM).padStart(2, '0')}-${String(d).padStart(2, '0')}T${String(h).padStart(2, '0')}:00:00+05:00`
let rnd = 11; const rand = () => (rnd = (rnd * 16807) % 2147483647) / 2147483647
const PEOPLE = [[8301, 'Ангелина Кимова', 'lead_artist', .85], [8302, 'Маликов Ерасыл', 'artist', .5], [8303, 'Дана Сейткали', 'artist_pro', .8],
  [8306, 'Аружан Бекова', 'artist', .7], [8304, 'Ерлан Мусин', 'print_master', .75], [8305, 'Нур Алпысбаев', 'support', .6]]
async function seed() {
  await call(1000, '/register', { full_name: 'HEAD' })
  for (const [id, t] of [[1587, 'ТЦ Мега'], [1591, 'Школа ЗУМ'], [1702, 'Кофейня Coffee Lab']])
    sql(`INSERT INTO objects (id, title, city, bitrix_stage) VALUES (${id}, '${t}', 'Алматы', 'UC_AV00QK') ON CONFLICT (id) DO NOTHING`)
  sql(`INSERT INTO constants_versions (checksum, values) SELECT 'tabel', coalesce((SELECT values FROM constants_versions ORDER BY id DESC LIMIT 1), '{}'::jsonb)
       || '{\"shift.hours\": {\"value\": \"10\", \"status\": \"Утверждено\"}, \"pay.night.from\": {\"value\": \"22:00\", \"status\": \"Утверждено\"}, \"pay.night.to\": {\"value\": \"06:00\", \"status\": \"Утверждено\"}}'::jsonb`)
  // повторный прогон на той же базе: убираем свои смены и выходные
  sql(`DELETE FROM days_off WHERE person_id IN (SELECT id FROM people WHERE tg_id BETWEEN 8301 AND 8306);
       DELETE FROM days_off_weeks WHERE person_id IN (SELECT id FROM people WHERE tg_id BETWEEN 8301 AND 8306);
       DELETE FROM shifts WHERE person_id IN (SELECT id FROM people WHERE tg_id BETWEEN 8301 AND 8306)`)
  const ids = {}
  for (const [tg, name, role, pr] of PEOPLE) {
    const p = await call(tg, '/register', { full_name: name }); ids[tg] = p.id
    await call(1000, `/people/${p.id}`, { role_code: role, zones: [role === 'print_master' ? 'print' : 'mural'] })
    for (const o of [1587, 1591, 1702]) sql(`INSERT INTO object_crew (object_id, person_id, added_by) VALUES (${o}, ${p.id}, ${p.id}) ON CONFLICT DO NOTHING`)
    for (let d = 1; d <= DAYS; d++) {
      const work = tg === 8302 ? [3, 4, 5, 6, 10, 11, 12, 13, 17, 18, 19, 20, 24, 25, 26].includes(d) : rand() < pr
      if (!work) { if (rand() < .3) sql(`INSERT INTO days_off (person_id, day, by_id) VALUES (${p.id}, '${iso(d, 0).slice(0, 10)}', ${p.id}) ON CONFLICT DO NOTHING`); continue }
      const night = rand() < .1, hrs = [8, 10, 10, 10, 11, 12, 6][Math.floor(rand() * 7)], st = night ? 18 : 9
      const obj = [1587, 1587, 1591, 1702][Math.floor(rand() * 4)]
      const end = new Date(new Date(iso(d, st)).getTime() + hrs * 36e5).toISOString()
      const s = await call(tg, '/shifts', { client_uid: require('crypto').randomUUID(), object_id: obj, zone_code: role === 'print_master' ? 'print' : 'mural', started_at: iso(d, st), ended_at: end })
      const area = role === 'support' ? 'NULL' : Math.round(hrs * (1.6 + rand() * 1.2))
      sql(`UPDATE shifts SET area_m2=${area}, plan_m2=${role === 'support' ? 'NULL' : (hrs * 2.2).toFixed(1)}, stage='paint', complexity='Средний' WHERE id=${s.id}`)
      if (d <= DAYS - 3) await call(1000, `/shift/${s.id}/review`, { approve: true, stars: [3, 4, 4, 5, 5][Math.floor(rand() * 5)], note: 'норм' })
    }
  }
  const lead = ids[8301]
  sql(`UPDATE objects SET gip_person_id=${lead} WHERE id=1587`)
  return ids
}

;(async () => {
  await seed()
  const b = await chromium.launch()
  const scale = +(process.env.SCALE || 1)
  // HEAD, компьютер
  let { p, ctx } = await page(b, 1000, { width: 1600, height: 900 }, scale)
  await tab(p, 'Табель')
  await p.locator('.tzgrid').waitFor()
  await p.locator('.tzmonth button').first().click()   // прошлый месяц
  await p.getByText(MLABEL).waitFor()
  await p.locator('.tzgrid td.tc').first().waitFor()
  await p.locator('.tzgrid tbody tr:not(.grp)', { hasText: 'Нур Алпысбаев' }).waitFor()
  assert(await p.locator('.tzgrid tbody tr:not(.grp)').count() >= 6)
  await p.screenshot({ path: shots + '/tabel-pk.png', fullPage: true })
  const row = p.locator('.tzgrid tr', { hasText: 'Маликов' })
  await row.locator('td.tc').nth(11).click()
  await p.locator('.sheetbox .tzday').first().waitFor()
  await p.screenshot({ path: shots + '/tabel-pk-den.png' })
  await p.keyboard.press('Escape')
  await p.locator('.tzbar .chips').last().getByRole('button', { name: 'КПД' }).click()
  await p.screenshot({ path: shots + '/tabel-pk-kpd.png', fullPage: true })
  await ctx.close()
  // HEAD, телефон
  ;({ p, ctx } = await page(b, 1000, { width: 390, height: 844 }, scale))
  await tab(p, 'Табель')
  await p.locator('.tzgrid').waitFor()
  await p.locator('.tzmonth button').first().click()
  await p.getByText(MLABEL).waitFor()
  await p.locator('.tzgrid td.tc').first().waitFor()
  await p.screenshot({ path: shots + '/tabel-phone.png' })
  await ctx.close()
  // Маликов, телефон: «Выходные» и «Мой месяц» в «Кабинете»
  ;({ p, ctx } = await page(b, 8302, { width: 390, height: 844 }, scale))
  await tab(p, 'Кабинет')
  await p.locator('#daysoff').waitFor()
  const next = p.locator('.tzoffw').nth(1)
  await next.locator('.tzoffd button').nth(2).click()
  await next.locator('.tzoffd button').nth(6).click()
  await next.getByRole('button', { name: /Сохранить/ }).click()
  await p.getByText('Сохранено.').waitFor()
  await p.locator('.tzmonth button').first().click()
  await p.getByText(MLABEL).waitFor()
  await p.locator('.tzcal .tcal').first().waitFor()
  await p.locator('#daysoff').scrollIntoViewIfNeeded()
  await p.locator('#daysoff').evaluate(e => window.scrollTo(0, e.getBoundingClientRect().top + window.scrollY - 70)); await p.screenshot({ path: shots + '/tabel-sotrudnik.png', clip: { x: 0, y: 0, width: 390, height: 844 } })
  await ctx.close()
  // Ползунки в конце смены (HEAD 01.12): Маликов на объекте 1587, куратор ГИП — Ангелина
  const JPG = 'data:image/jpeg;base64,' + require('fs').readFileSync(__dirname + '/chek.png').toString('base64')
  const uid = require('crypto').randomUUID()
  const api = call
  await api(8302, '/shifts/start', { client_uid: uid, object_id: 1587, zone_code: 'mural', started_at: new Date(Date.now() - 8 * 36e5).toISOString(), photo_before: JPG })
  ;({ p, ctx } = await page(b, 8302, { width: 390, height: 844 }, scale))
  await tab(p, 'Смена')
  await p.getByText('Готовность рисунка', { exact: true }).first().waitFor()
  const rs = p.locator('.tzsliders input[type=range]')   // перенос, заливка, контур, детализация, готовность
  await rs.nth(1).fill('60'); await rs.nth(3).fill('25'); await rs.nth(4).fill('40')
  const m2 = p.locator('.tzsliders .tzm2 input')
  await m2.nth(0).fill('12'); await m2.nth(1).fill('1,5')
  await p.getByText('≈ 13,5 м²').waitFor()
  await p.locator('.tzsliders .chips').getByRole('button', { name: 'Проклейка' }).click()
  await p.locator('.tzsliders .chips').getByRole('button', { name: 'Исправление' }).click()
  assert.equal(await p.locator('.tzsliders .chips button.on').count(), 2)
  await p.locator('textarea').first().fill('Фон на левой стене, проклеил под детали')
  await p.locator('.tzsliders').evaluate(e => window.scrollTo(0, e.getBoundingClientRect().top + window.scrollY - 150))
  await p.screenshot({ path: shots + '/polzunki-smena.png' })
  await ctx.close()
  const f = await api(8302, '/shifts/finish', { client_uid: uid, ended_at: new Date().toISOString(), work_done: 'Фон на левой стене, проклеил под детали', photo_after: JPG,
    parts: { fill: { pct: 60, m2: 12 }, detail: { pct: 25, m2: 1.5 } }, ready_pct: 40, works: ['tape', 'fix'] })
  assert.equal(f.status, 'submitted')
  ;({ p, ctx } = await page(b, 8301, { width: 390, height: 844 }, scale))
  await tab(p, 'Проверка')
  // с 03.12 смена — кольцо с легендой (ShiftChart): «Заливка … 60%»
  const mine = p.locator('.row', { hasText: 'Маликов' }).filter({ has: p.locator('.shchart li', { hasText: '60%' }) }).first()
  await mine.waitFor()
  await mine.locator('.shchart').getByText('✎ Поправить').click()
  await p.locator('.fixbox .tzsliders').first().waitFor()
  await p.locator('.fixbox:has(.tzsliders)').first().evaluate(e => window.scrollTo(0, e.getBoundingClientRect().top + window.scrollY - 260))
  await p.screenshot({ path: shots + '/polzunki-kurator.png' })
  await ctx.close()
  // Принтерщик (HEAD 01.12 «и для принтерщиков в таком же формате»): свои этапы и отметки
  const pu = require('crypto').randomUUID()
  await api(8304, '/shifts/start', { client_uid: pu, object_id: 1587, zone_code: 'print', started_at: new Date(Date.now() - 6 * 36e5).toISOString(), photo_before: JPG })
  ;({ p, ctx } = await page(b, 8304, { width: 390, height: 844 }, scale))
  await tab(p, 'Смена')
  await p.getByText('Перестановка принтера').waitFor()
  const pr = p.locator('.tzsliders input[type=range]')   // печать, подготовка, перестановка, настройка, готовность
  await pr.nth(0).fill('60'); await pr.nth(1).fill('20'); await pr.nth(2).fill('15')
  await p.locator('.tzsliders .tzm2 input').first().fill('8')
  await p.locator('.tzsliders .chips').getByRole('button', { name: 'Чистка головок' }).click()
  await p.locator('.tzsliders').evaluate(e => window.scrollTo(0, e.getBoundingClientRect().top + window.scrollY - 150))
  await p.screenshot({ path: shots + '/polzunki-printer.png' })
  await ctx.close()
  await api(8304, '/shift/' + (await api(8304, '/shifts/open')).shift.id + '/cancel', {})
  await b.close()
  console.log('tabel ok')
})().catch(e => { console.error(e); process.exit(1) })

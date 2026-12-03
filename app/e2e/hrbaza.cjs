// HR-отдел (HEAD 28.11 «полноценный отдел hr с красивым дизайном»): База людей, Подрядчики, Цифры найма;
// пробная — окно дат, кандидат выбирает день, «Перенести пробную», «Ни один день не подходит».
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const fs = require('fs')
const assert = require('assert')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const shots = '/mnt/project-files/hr/screens/baza'
fs.mkdirSync(shots, { recursive: true })
const psql = q => execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -qc "${q.replace(/"/g, '\\"')}"`)
const fits = async (p, what) => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), `${what}: ничего не уезжает вбок`)

async function open(b, id, path = '/', width = 390) {
  const ctx = await b.newContext({ viewport: { width, height: width > 500 ? 900 : 844 }, deviceScaleFactor: 2 })
  const p = await ctx.newPage()
  if (id) { const d = sign(id)
    await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d) }
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.addInitScript(() => { try { sessionStorage.setItem('artgame.cand.view', 'stages') } catch { /* */ } })   // HEAD 03.12: по умолчанию «Воронка», этот тест — «По этапам»
  await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
  await p.goto('http://127.0.0.1:4173' + path)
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

const PEOPLE = [
  ['Художники', 'Кадырхан Ержанов', '87011112233', 'Астана', 'Пригласить', 'Отлично рисует, большой опыт, всегда готов выйти', 5, 'comment', 'Отлично рисует, большой опыт, всегда готов выйти', 'ok'],
  ['Художники', 'Арсен Тлеуов', '87012223344', 'Астана', 'В команде', 'Классный, будет толк', 5, 'comment', 'Классный, будет толк', null],
  ['Художники', 'Элина Ким', '87013334455', 'Алматы', 'Резерв', 'Хорошее портфолио, аккуратная', 4, 'comment', 'Хорошее портфолио, аккуратная', null],
  ['Помощник принтера', 'Ерасыл Нурлан', '87014445566', 'Астана', 'Пригласить', 'Нормально, под вопросом по графику', 3, 'comment', 'Нормально, под вопросом по графику', null],
  ['Продажи', 'Малика Сейт', '87015556677', 'Астана', 'Резерв', 'Средний опыт продаж', 3, 'head', null, null],
  ['Художники', 'Арслам Бек', '87016667788', 'Шымкент', 'Не актуален', 'Слабый, медленно', 2, 'comment', 'Слабый, медленно', null],
  ['Видеографы', 'Аля Омар', '87017778899', 'Астана', 'Пригласить', '', null, null, null, null],
  ['Художники', 'Рауан Бектас', '87019990011', 'Астана', 'Не актуален', 'Был суппортом, перестал выходить', null, null, null, 'risk'],
  ['Художники', 'Малика Тлеу', '87019990022', 'Астана', 'Резерв', 'Аккуратно, но медленно; в свободное время. 1 день, после не выходила', 3, 'comment', 'Аккуратно, но медленно', null],
  ['Художники', 'Евгений Субботин', '87010000417', 'Астана', 'В команде', 'Теперь сотрудник — художник с 28.03.2026', null, null, null, null],
  ['Художники', 'Али Сейтов', '87010000111', 'Астана', 'В команде', 'Суппорт', null, null, null, null],
  ['Художники', 'Артем Ли', '87018889900', 'Алматы', 'Не приглашать', 'Очень плохо, после пробной не вышел', 1, 'comment', 'Очень плохо, после пробной не вышел', 'risk'],
]
const CO = [
  ['Резка трафаретов (лазер, ЧПУ)', 'Астана', 'Нуреке (трафареты)', '87010000076', 'трафареты, лист 120×240', '1 мм — 4 700 ₸ за лист', '', 'Работаем', 'работают в праздники, заказывать заранее', 4],
  ['Резка трафаретов (лазер, ЧПУ)', 'Астана', 'Pro-Graver', '87010000570', 'лазерная резка плёнки, пластика, акрила', 'от 60 ₸/м', '4.7', 'Новый', 'прозрачный прайс, дёшево', null],
  ['Печать', 'Алматы', 'ПринтЛаб', '87013330000', 'широкоформатная печать', 'от 3 000 ₸/м²', '4.8', 'Работаем', 'хорошо, аккуратно', 4],
]

;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'HEAD' })
  await call(2001, '/register', { full_name: 'Ержан Главный' })
  psql("UPDATE people SET status='active', role_code='lead_artist', phone='87012223344' WHERE tg_id=2001")
  await call(2003, '/register', { full_name: 'Али Сейтов' })
  psql("UPDATE people SET status='active', role_code='support', phone='87010000111' WHERE tg_id=2003")
  psql("INSERT INTO objects (id, title, city, bitrix_stage, gip_person_id) SELECT 1501, 'Школа BI', 'Астана', 'UC_AV00QK', id FROM people WHERE tg_id=2001 ON CONFLICT (id) DO NOTHING")
  const q = v => v === null ? 'NULL' : `'${String(v).replace(/'/g, "''")}'`
  for (const r of PEOPLE) psql(`INSERT INTO talent (kind, sheet, name, phone, city, status, comment, rating, rating_src, rating_quote, reliable, key)
    VALUES ('person', ${r.slice(0, 10).map(q).join(', ')}, ${q(r[2])}) ON CONFLICT DO NOTHING`)
  for (const r of CO) psql(`INSERT INTO talent (kind, sheet, category, city, name, phone, service, price, rating_2gis, status, comment, rating, rating_src, key)
    VALUES ('contractor', 'Подрядчики', ${r.slice(0, 9).map(q).join(', ')}, ${q(r[9])}, ${r[9] ? "'comment'" : 'NULL'}, ${q(r[3])}) ON CONFLICT DO NOTHING`)
  psql("UPDATE talent t SET person_id=p.id FROM people p WHERE p.phone=t.phone")
  execSync(`cd ${BE} && ${PY} -c "import psycopg; from psycopg.rows import dict_row; from artgame import talent; c = psycopg.connect('${process.env.ARTGAME_DATABASE_URL}', row_factory=dict_row); talent.backfill(c); c.commit()"`)
  psql("INSERT INTO talent_sync (id, at, rows) VALUES (1, now(), 11) ON CONFLICT (id) DO UPDATE SET at=now()")
  // кандидаты для цифр и пробной
  const apply = async (name, phone, src) => { const r = await (await fetch(API + '/hr/apply', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ dir: 'art', src, answers: { full_name: name, phone, city: 'Астана' } }) })).json()
    await fetch(API + `/hr/c/${r.token}/done`, { method: 'POST' }); return r.token }
  const tok = await apply('Абдрахманов Лев', '87770001122', 'instagram')
  await apply('Иванова Дана', '87770001133', 'instagram')
  await apply('Сериков Нурбол', '87770001144', 'olx')
  const items = (await call(1000, '/hr/candidates')).items
  const lev = items.find(x => x.full_name === 'Абдрахманов Лев')
  const day = n => new Date(Date.now() + n * 864e5).toISOString().slice(0, 10)
  await call(1000, `/hr/candidates/${lev.id}`, { stage: 'trial', trial_object: 1501, trial_from: day(3), trial_to: day(7) })

  // 1. База — телефон
  const h = await open(b, 1000)
  await h.evaluate(() => sessionStorage.setItem('artgame.team.v', 'base'))
  await tab(h, 'Команда')
  await h.locator('.tbrow').first().waitFor()
  // HEAD 28.11: штатный Арсен (Главный в приложении) скрыт; саппорт Али — сверху «в приложении · надёжный»; дальше группы
  assert.strictEqual(await h.locator('.tbrow').count(), 11)
  assert.ok((await h.locator('.tbrow').first().innerText()).includes('в приложении · надёжный'))
  assert.deepStrictEqual(await h.locator('.tbgrp').allInnerTexts(), ['Сейчас в приложении · 1', 'Работали с нами · 3', 'Не работали · 7'])
  assert.strictEqual(await h.locator('.tbrow', { hasText: 'Арсен' }).count(), 0)
  assert.ok((await h.locator('.tbrow').last().innerText()).includes('Артем'), '«Не приглашать» — в конце')
  await fits(h, 'База')
  await h.screenshot({ path: `${shots}/1-baza.png` })
  await h.locator('.tbsearch').fill('аккуратн')
  await h.waitForFunction(() => document.querySelectorAll('.tbrow').length === 2)
  await h.locator('.tbsearch').fill('')
  await h.waitForFunction(() => document.querySelectorAll('.tbrow').length === 11)
  // «выходил» из комментария (HEAD 28.11 «как поймём, кто выходил?») и «почему» у «Не актуален»
  const ra = await h.locator('.tbrow', { hasText: 'Рауан' }).innerText()
  assert.ok(ra.includes('выходил') && ra.includes('Почему: Был суппортом, перестал выходить'), ra)
  assert.ok((await h.locator('.tbrow', { hasText: 'Малика Тлеу' }).innerText()).includes('1 день, после не выходила'))
  await h.locator('.tbtile.v-worked').click()
  await h.waitForFunction(() => document.querySelectorAll('.tbrow').length === 4)   // Али (в приложении), Рауан, Малика — из комментария, Субботин — работал раньше
  await h.screenshot({ path: `${shots}/12-baza-vyhodili.png`, fullPage: true })
  await h.locator('.tbtile.v-all').click()
  await h.waitForFunction(() => document.querySelectorAll('.tbrow').length === 11)
  // «нужна анкета»: попросить подряд
  await Promise.all([h.waitForResponse(r => r.url().includes('view=need')), h.locator('.tbtile.v-need').click()])
  await h.locator('.tbneedhint').waitFor()
  await h.waitForTimeout(300)
  const nNeed = await h.locator('.tbrow').count()
  assert.ok(nNeed >= 3, 'нужна анкета: ' + nNeed)
  const wa = await h.locator('.tbaskbox a').first().getAttribute('href')
  assert.ok(wa.startsWith('https://wa.me/7') && decodeURIComponent(wa).includes('/?job=') && decodeURIComponent(wa).includes('&ph=8'), wa)
  await fits(h, 'Нужна анкета')
  await h.screenshot({ path: `${shots}/14-nuzhna-anketa.png`, fullPage: true })
  await h.context().route('https://wa.me/**', r => r.fulfill({ body: 'ok' }))
  await h.locator('.tbaskbox a').first().click()
  await h.waitForFunction(n => document.querySelectorAll('.tbrow').length === n - 1, nNeed)
  await h.locator('.tbtile.v-all').click()
  await h.waitForFunction(() => document.querySelectorAll('.tbrow').length === 11)
  await h.locator('.tbtile.v-strong').click()
  await h.waitForFunction(() => document.querySelectorAll('.tbrow').length === 2)
  await h.locator('.tbrow', { hasText: 'Кадырхан' }).locator('.tbmain').click()
  await h.locator('.tbedit').first().waitFor()
  await h.screenshot({ path: `${shots}/2-baza-kartochka.png` })
  await h.locator('.tbpick button').nth(3).click()
  await h.locator('.tbrow', { hasText: 'Кадырхан' }).locator('.tbedit .kick', { hasText: 'оценка HEAD' }).waitFor()

  // 1a. HEAD 28.11 «Субботин уволен — как он в команде?»: без активного аккаунта — «Работал раньше»; HEAD ставит «Уволен» с причиной
  await h.locator('.tbrow', { hasText: 'Кадырхан' }).locator('.tbmain').click()
  await h.locator('.tbtile.v-all').click()
  await h.waitForFunction(() => document.querySelectorAll('.tbrow').length === 11)
  const su = h.locator('.tbrow', { hasText: 'Субботин' })
  assert.ok((await su.innerText()).includes('Работал раньше'))
  await su.locator('.tbmain').click()
  await su.locator('.tbstset button', { hasText: 'Уволен' }).click()
  await su.locator('.tbedit textarea').first().fill('Уволен в ноябре 2026, не звать')
  await su.locator('.tbedit > button', { hasText: 'Уволен' }).click()
  await su.locator('.tbst.st-no', { hasText: 'Уволен' }).waitFor()
  assert.ok((await su.innerText()).includes('Почему: Уволен в ноябре 2026, не звать'))
  assert.strictEqual(await su.getByRole('button', { name: 'Пригласить сразу' }).count(), 0)
  await su.scrollIntoViewIfNeeded()
  await fits(h, 'Уволен')
  await h.screenshot({ path: `${shots}/13-baza-uvolen.png` })
  await su.locator('.tbmain').click()
  await h.locator('.tbrow', { hasText: 'Кадырхан' }).locator('.tbmain').click()

  // 1b. «Пригласить сразу» из Базы — данные уже заполнены (HEAD 28.11 «многие уже выходили»)
  await h.locator('.tbrow', { hasText: 'Кадырхан' }).locator('.tbmain').click()
  await h.locator('.tbrow', { hasText: 'Элина' }).locator('.tbmain').click()
  const el = h.locator('.tbrow', { hasText: 'Элина' })
  await el.getByRole('button', { name: 'Пригласить сразу' }).click()
  assert.strictEqual(await el.locator('.hrinv input').nth(0).inputValue(), 'Элина Ким')
  assert.strictEqual(await el.locator('.hrinv input').nth(1).inputValue(), '87013334455')
  await el.locator('.hrinv').scrollIntoViewIfNeeded()
  await fits(h, 'Пригласить из базы')
  await h.screenshot({ path: `${shots}/11-baza-priglasit.png` })
  await el.locator('.hrinv > button', { hasText: 'Пригласить' }).click()
  await el.getByText('Отправь ему вход').waitFor()
  await el.getByRole('button', { name: 'Открыть карточку' }).click()
  await h.locator('.tbrow', { hasText: 'Элина' }).locator('.tbinv', { hasText: 'приглашён' }).waitFor()

  // 2. Подрядчики и цифры
  await h.locator('.hrtabs button', { hasText: 'Подрядчики' }).click()
  await h.locator('.tbrow', { hasText: 'Pro-Graver' }).waitFor()
  await fits(h, 'Подрядчики')
  await h.screenshot({ path: `${shots}/3-podryadchiki.png` })
  await h.locator('.hrtabs button', { hasText: 'Цифры' }).click()
  await h.locator('.tbstep').first().waitFor()
  assert.ok((await h.locator('.tbfunnel').first().innerText()).includes('3'))
  await fits(h, 'Цифры')
  await h.screenshot({ path: `${shots}/4-cifry.png`, fullPage: true })

  // 3. Компьютер — на всю ширину
  const d = await open(b, 1000, '/', 1440)
  await d.evaluate(() => sessionStorage.setItem('artgame.team.v', 'base'))
  await d.locator('aside, nav').first().waitFor()
  await d.getByRole('button', { name: /^Команда/ }).first().click()
  await d.locator('.tbrow').first().waitFor()
  await d.screenshot({ path: `${shots}/5-baza-kompyuter.png` })

  // 4. Перенести пробную в карточке
  await h.locator('.hrtabs button', { hasText: 'Кандидаты' }).click()
  await h.locator('.hrstages button', { hasText: 'Пробная' }).click()
  await h.locator('.hritem', { hasText: 'Лев' }).click()
  await h.locator('.hrtrial').waitFor()
  assert.ok((await h.locator('.hrtrial').innerText()).includes('окно'))
  await h.getByRole('button', { name: 'Перенести пробную' }).click()
  await h.locator('.hrwinq button', { hasText: 'Следующая неделя' }).click()
  await h.locator('.hrmove').scrollIntoViewIfNeeded()
  await fits(h, 'Перенос')
  await h.screenshot({ path: `${shots}/6-perenos.png` })
  await h.locator('.hrmove button', { hasText: 'Перенести пробную' }).click()
  await h.locator('.hrmove').waitFor({ state: 'detached' })
  // «Сейчас» наверху, анкета свёрнута при повторном открытии (HEAD 28.11)
  await h.getByRole('button', { name: '← Кандидаты' }).click()
  await h.locator('.hrstages button', { hasText: 'Пробная' }).click()
  await h.locator('.hritem', { hasText: 'Лев' }).click()
  await h.locator('.hrnow').waitFor()
  assert.ok((await h.locator('.hrnow').innerText()).includes('не в боте'))
  assert.ok(await h.getByRole('button', { name: /^Показать анкету/ }).isVisible(), 'анкета свёрнута')
  assert.strictEqual(await h.locator('.hrans').count(), 0)
  await fits(h, 'Карточка свёрнута')
  await h.screenshot({ path: `${shots}/8-kartochka-seychas.png` })
  await h.getByRole('button', { name: /^Показать анкету/ }).click()
  await h.getByRole('button', { name: 'Свернуть анкету' }).waitFor()

  // 4b. «Пригласить сразу» — знакомый человек без анкеты (HEAD 28.11)
  await h.getByRole('button', { name: '← Кандидаты' }).click()
  await h.getByRole('button', { name: 'Пригласить сразу' }).click()
  await h.locator('.hrinv input').nth(0).fill('Жумабаев Арман')
  await h.locator('.hrinv input').nth(1).fill('8 701 555 11 22')
  await h.locator('.hrinv input').nth(2).fill('Астана')
  await h.locator('.hrinv .segf button', { hasText: 'Гостевая неделя' }).click()
  // HEAD 03.12: гостю — куратор обязательно, без него «Пригласить» не нажать
  assert.ok(await h.locator('.hrinv > button', { hasText: 'Пригласить' }).isDisabled(), 'гость без куратора')
  await h.locator('.hrinv select').nth(1).selectOption({ index: 1 })
  await fits(h, 'Пригласить сразу')
  await h.screenshot({ path: `${shots}/9-priglasit-srazu.png` })
  await h.locator('.hrinv > button', { hasText: 'Пригласить' }).click()
  await h.getByText('гостевая неделя. Отправь ему вход').waitFor()
  assert.ok((await h.locator('.hrinv').innerText()).includes('start=c_'))
  await h.screenshot({ path: `${shots}/10-priglasit-tekst.png` })
  await h.getByRole('button', { name: 'Открыть карточку' }).click()
  await h.locator('.hrnow').waitFor()

  // 5. Страница кандидата: дни из окна, «Ни один день не подходит»
  const c = await open(b, null, `/?me=${tok}`)
  await c.locator('.hjdays button').first().waitFor()
  assert.strictEqual(await c.locator('.hjdays button').count(), 7)
  await c.getByRole('button', { name: 'Ни один день не подходит' }).click()
  await c.locator('.hjother textarea').fill('с 7 декабря любой день')
  await fits(c, 'Страница кандидата')
  await c.screenshot({ path: `${shots}/7-kandidat-dni.png` })
  await c.getByRole('button', { name: 'Отправить куратору' }).click()
  await c.getByText('Куратор предложит новые дни').waitFor()
  await b.close()
  console.log('hrbaza: ok')
})().catch(e => { console.error(e); process.exit(1) })

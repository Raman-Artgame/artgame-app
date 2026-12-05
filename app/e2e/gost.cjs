// Гостевая неделя новичка (HEAD 28.11): HEAD → «Гостевая неделя», гость видит только смену и кабинет, через 3 смены
// куратор даёт рекомендацию, HEAD в Пульте → «Принять в команду».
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
const PNG = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==', 'base64')
const psql = q => execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -qc "${q}"`)
const fits = async (p, what) => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), `${what}: ничего не уезжает вбок`)

async function open(b, id, path = '/') {
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 })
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


;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'HEAD' })
  await fetch(API + '/_e2e/consts', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({
    'pay.support.shift': '10 000', 'pay.artist.shift': '15 000' }) })
  await call(2001, '/register', { full_name: 'Ержан Главный' })
  psql("UPDATE people SET status='active', role_code='lead_artist' WHERE tg_id=2001")
  psql("INSERT INTO person_zones (person_id, zone_code) SELECT id, 'mural' FROM people WHERE tg_id=2001 ON CONFLICT DO NOTHING")
  psql("INSERT INTO objects (id, title, city, bitrix_stage, gip_person_id) SELECT 881, 'Кафе Нур', 'Астана', 'UC_AV00QK', id FROM people WHERE tg_id=2001 ON CONFLICT (id) DO NOTHING")
  const r = await (await fetch(API + '/hr/apply', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ dir: 'art', answers: { full_name: 'Садыкова Айгерим', phone: '87771234567', city: 'Астана' } }) })).json()
  await fetch(API + `/hr/c/${r.token}/done`, { method: 'POST' })
  const cand = (await call(1000, '/hr/candidates')).items.find(x => x.full_name === 'Садыкова Айгерим')
  await call(1000, `/hr/candidates/${cand.id}`, { stage: 'trial', trial_object: 881 })

  // HEAD: «Принять в команду» → «Гостевая неделя»
  const h = await open(b, 1000)
  await h.evaluate(() => sessionStorage.setItem('artgame.team.v', 'hr'))
  await tab(h, 'Команда')
  await h.locator('.hrstages button', { hasText: 'Пробная' }).click()
  await h.locator('.hritem', { hasText: 'Садыкова' }).click()
  await h.getByRole('button', { name: 'Принять в команду' }).click()
  await h.locator('.hrform .segf button').first().click()
  await h.locator('.hracts').scrollIntoViewIfNeeded()
  await fits(h, 'гостевая неделя — назначить'); await h.locator('.hracts').screenshot({ path: `${shots}/guest-0-naznachit.png` })
  await h.getByRole('button', { name: 'Гостевая неделя — отправить указания' }).click()
  await h.locator('.hrguest').waitFor()

  // гость входит с тем же телефоном: знакомство, потом только «Смена» и «Кабинет»
  await call(7777, '/register', { full_name: 'Айгерим Садыкова', phone: '+7 777 123 45 67' })
  const me = await call(7777, '/me')
  assert.ok(me.guest_until, 'гость до …'); assert.equal(me.role_code, 'support')
  await call(7777, '/profile', { last_name: 'Садыкова', first_name: 'Айгерим', birth_date: '2000-05-03', phone: '87771234567', city: 'Астана' })
  const g = await open(b, 7777)
  await g.getByText('Добро пожаловать в команду, Айгерим').waitFor()
  await g.getByRole('button', { name: 'Прочитал(а), дальше' }).click()
  await g.getByText('ТБ на объекте').waitFor()
  await g.getByRole('button', { name: 'Прочитал(а), дальше' }).click()
  await g.locator('.obsign input:not([type=checkbox])').fill('Садыкова Айгерим Маратовна')
  await g.locator('.obcheck input').check()
  await g.getByRole('button', { name: 'Принимаю' }).click()
  await g.getByRole('button', { name: 'В приложение' }).click()
  await g.locator('nav').waitFor()
  const navs = await g.locator('nav button').allTextContents()
  assert.deepEqual(navs.map(x => x.trim()), ['Смена', 'Кабинет'], 'у гостя только смена и кабинет: ' + navs)
  assert.ok(await g.locator('.guesttag').first().isVisible(), 'метка «Гость до …»')
  await fits(g, 'гость — смена'); await g.screenshot({ path: `${shots}/guest-1-smena.png` })
  await tab(g, 'Кабинет')
  await g.screenshot({ path: `${shots}/guest-2-kabinet.png`, fullPage: true })

  // 3 смены → куратору «рекомендация», HEAD — строка в Пульте
  const pid = me.id
  for (let i = 0; i < 3; i++) psql(`INSERT INTO shifts (client_uid, person_id, object_id, zone_code, started_at, ended_at) VALUES (gen_random_uuid(), ${pid}, 881, 'mural', now() + interval '${i + 1} minutes', now() + interval '${i + 2} minutes')`)
  psql(`UPDATE candidates SET guest_asked_at=now() WHERE id=${cand.id}`)
  const k = await open(b, 2001)
  await k.locator('.trcard').waitFor()
  assert.ok((await k.locator('.trcard').textContent()).includes('Гостевая неделя · смен: 3'))
  await fits(k, 'куратор — карточка гостя'); await k.screenshot({ path: `${shots}/guest-3-kurator.png` })
  await k.locator('.trcard').click()
  await k.locator('.trstars button').nth(3).click()
  await k.locator('.trseg.big').getByRole('button', { name: 'Брать', exact: true }).click()
  await k.locator('.trform textarea').fill('Выходила вовремя, проклейку освоила, по фону ещё медленно. Брать саппортом, толк будет.')
  await fits(k, 'куратор — рекомендация'); await k.screenshot({ path: `${shots}/guest-4-rekomendaciya.png`, fullPage: true })
  await k.getByRole('button', { name: 'Отправить рекомендацию HEAD' }).click()
  await k.locator('nav').waitFor()

  // HEAD: Пульт → карточка → решение; на «Проверке» смены гостя с меткой
  const h2 = await open(b, 1000)
  await h2.getByText('Гостевая неделя — реши: 1').waitFor()
  await h2.getByText('Гостевая неделя — реши: 1').click()
  await h2.locator('.hrstages button', { hasText: 'Гости' }).click()
  await h2.locator('.hritem', { hasText: 'Садыкова' }).click()
  await h2.locator('.hrguest .hrgrec').waitFor()
  await h2.locator('.hrguest').scrollIntoViewIfNeeded()
  await fits(h2, 'HEAD — гостевая неделя'); await h2.locator('.hrguest').screenshot({ path: `${shots}/guest-5-head.png` })
  const h3 = await open(b, 1000)
  await tab(h3, 'Проверка')
  await h3.locator('.guesttag').first().waitFor({ state: 'attached' })
  await h3.screenshot({ path: `${shots}/guest-6-proverka.png` })
  await h2.locator('.hrguest').getByRole('button', { name: 'Принять в команду' }).click()
  await h2.locator('.hrguest').waitFor({ state: 'detached' })
  assert.equal((await call(7777, '/me')).guest_until, null, 'принят — гость снят')
  const g2 = await open(b, 7777)
  await g2.locator('nav').waitFor()
  assert.ok((await g2.locator('nav button').count()) > 2, 'принятому открылось всё по роли')
  console.log('gost: ok')
  await b.close()
})().catch(e => { console.error(e); process.exit(1) })

// Сквозной тест HR «Воронка» (HEAD 03.12 «чтобы я всё видел, кто где и как из кандидатов… дыры и всё починить»):
// все живые кандидаты на одном экране (что сейчас, кто ведёт, сколько дней, застрявшие красным), поиск, «Позвали — анкету
// не заполнили», «История» в карточке, куратор гостя, строки Пульта, метки гостя/новичка в «Команде». Телефон 390 и ПК 1440.
// API — e2e/fake_api.py; экран — vite preview :4173.
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const assert = require('assert')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', ...(id ? { 'X-Telegram-Init-Data': sign(id) } : {}) }, body: body && JSON.stringify(body) })).json()
const shots = process.env.SHOTS || '/var/tmp'
const psql = q => execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -qc "${q}"`)
const fits = async (p, what) => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), `${what}: ничего не уезжает вбок`)
const day = n => new Date(Date.now() + n * 864e5).toISOString().slice(0, 10)

async function open(b, id, w = 390) {
  const ctx = await b.newContext({ viewport: { width: w, height: w > 500 ? 900 : 844 }, deviceScaleFactor: 2 })
  const p = await ctx.newPage()
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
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
async function apply(name, phone, dir = 'art', city = 'Алматы', extra = {}) {
  const r = await call(0, '/hr/apply', { dir, answers: { full_name: name, phone, city }, src: 'instagram', ...extra })
  await call(0, `/hr/c/${r.token}/done`, {})
  const b = await call(1000, '/hr/candidates')
  return b.items.find(x => x.full_name === name).id
}

;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'HEAD' })
  const gip = await call(3000, '/register', { full_name: 'Алина Сергеева' })
  await call(1000, `/people/${gip.id}`, { role_code: 'lead_artist', zones: ['mural'] })

  // кандидаты на разных этапах
  const a = await apply('Садыкова Айгерим', '87771234567')
  psql(`UPDATE candidates SET stage_at=now()-interval '3 days', created_at=now()-interval '3 days' WHERE id=${a}`)   // ждёт ответа — горит
  await apply('Ким Виктор', '87012223344', 'print', 'Астана')
  const k = await apply('Омаров Данияр', '87473334455', 'mop')
  await call(1000, `/hr/candidates/${k}`, { stage: 'interview', meet_on: day(-1) })                                   // собеседование прошло без итога
  const l = await apply('Петров Лев', '87054445566')
  await call(1000, `/hr/candidates/${l}`, { stage: 'trial', trial_from: day(1), trial_to: day(7), trial_by: gip.id })  // не в боте — ссылка
  const n = await apply('Нурланова Асель', '87085556677')
  await call(1000, `/hr/candidates/${n}`, { stage: 'trial', trial_on: day(-1), trial_by: gip.id })
  psql(`UPDATE candidates SET trial_reviewed_at=now(), trial_reviewed_by=${gip.id}, trial_verdict='take', trial_stars=5 WHERE id=${n}`)
  const role = (await call(1000, '/hr/candidates')).levels.art[0][0]
  const g = await call(1000, '/hr/invite', { full_name: 'Тестова Гуля', phone: '87016667788', dir: 'art', role, guest: true, trial_by: gip.id })
  psql(`UPDATE candidates SET hired_at=now()-interval '30 hours', stage_at=now()-interval '30 hours' WHERE id=${g.id}`)
  await call(0, '/hr/apply', { dir: 'art', answers: { full_name: 'Бекова Дана', phone: '87027778899', city: 'Шымкент' }, lead: 501 })   // не нажала «Готово»
  // бот продаж позвал троих; Бекова заполнила по ссылке с лидом 501
  for (const [sid, lead, nm, ch] of [[1, 501, 'Бекова Дана', 'whatsapp'], [2, 502, 'Ержан', 'instagram'], [3, 503, 'Мира', 'whatsapp']])
    psql(`INSERT INTO salesbot_dialogs (session_id, entity, entity_id, channel, facts) VALUES (${sid}, 'lead', ${lead}, '${ch}', '{\\"job\\": \\"art\\", \\"job_name\\": \\"${nm}\\", \\"city\\": \\"Алматы\\"}')`)

  // 1. Воронка на телефоне
  const h = await open(b, 1000)
  await tab(h, 'Команда')
  await h.locator('.hrtabs button', { hasText: 'Кандидаты' }).click()
  await h.locator('.hrpiperow').first().waitFor()
  const t = await h.locator('.hrpipe').innerText()
  for (const s of ['Новая анкета — свяжись', 'итог?', 'Не в боте', 'Пробная оценена: брать — реши', 'Гость ещё не вошёл', 'ведёт', 'Алина Сергеева', 'Заполняет анкету'])
    assert.ok(t.includes(s), 'в воронке: ' + s + '\n' + t)
  assert.equal(await h.locator('.hrpiperow.hot').count(), 4, 'застряли: Садыкова, Омаров, Нурланова, гость')
  const inv = await h.locator('.hrinvited').innerText()
  assert.ok(inv.includes('Ержан') && inv.includes('Мира') && !inv.includes('Бекова'), inv)
  await fits(h, 'воронка')
  await h.screenshot({ path: `${shots}/v1-voronka-telefon.png`, fullPage: true })
  await h.getByRole('button', { name: /Застряли: 4/ }).click()
  assert.equal(await h.locator('.hrpiperow').count(), 4)
  await h.screenshot({ path: `${shots}/v2-zastryali.png` })
  await h.getByRole('button', { name: /показать всех/ }).click()
  // поиск по телефону
  await h.locator('.hrsearch').fill('8747')
  await h.locator('.hrpiperow', { hasText: 'Омаров' }).waitFor()
  assert.equal(await h.locator('.hrpiperow').count(), 1)
  await h.locator('.hrsearch').fill('')

  // 2. Карточка: история
  await h.locator('.hrpiperow', { hasText: 'Омаров' }).click()
  await h.locator('.hrhist').waitFor()
  const hist = await h.locator('.hrhist').innerText()
  assert.ok(hist.includes('Заполнил анкету') && hist.includes('Этап: Собеседование') && hist.includes('HEAD'), hist)
  await h.locator('.hrhist').scrollIntoViewIfNeeded()
  await fits(h, 'история')
  await h.screenshot({ path: `${shots}/v3-istoriya.png` })
  await h.getByRole('button', { name: '← Кандидаты' }).click()

  // 3. Гость: куратор виден, можно сменить
  await h.locator('.hrpiperow', { hasText: 'Тестова' }).click()
  await h.locator('.hrgcur').waitFor()
  assert.ok((await h.locator('.hrgcur').innerText()).includes('Алина Сергеева'))
  await h.locator('.hrguest').scrollIntoViewIfNeeded()
  await h.screenshot({ path: `${shots}/v4-gost-kurator.png` })
  await h.getByRole('button', { name: '← Кандидаты' }).click()

  // 4. «Пригласить сразу» гостем — без куратора не нажать
  await h.getByRole('button', { name: 'Пригласить сразу' }).click()
  await h.locator('.hrinv .segf button', { hasText: 'Гостевая неделя' }).click()
  assert.ok(await h.locator('.hrinv > button', { hasText: 'Пригласить' }).isDisabled())
  await h.locator('.hrinv').scrollIntoViewIfNeeded()
  await h.screenshot({ path: `${shots}/v5-gost-bez-kuratora.png` })
  await h.getByRole('button', { name: 'Закрыть' }).click()

  // 5. Пульт: собеседование без итога, не вошёл в приложение
  await tab(h, 'Пульт')
  await h.getByText('Собеседование без итога: 1').waitFor()
  await h.getByText('Приняты, но не вошли в приложение: 1').waitFor()
  await h.getByText('Собеседование без итога: 1').scrollIntoViewIfNeeded()
  await h.screenshot({ path: `${shots}/v6-pult.png` })

  // 6. Гость вошёл — в «Команде» метки
  await call(4000, '/register', { full_name: 'Тестова Гуля', phone: '87016667788' })
  const pe = (await call(1000, '/people')).find(x => x.full_name.includes('Тестова'))
  assert.ok(pe && pe.guest_until && pe.newbie, JSON.stringify(pe))
  await tab(h, 'Команда')
  await h.locator('.hrtabs button', { hasText: 'Команда' }).click()
  await h.locator('.dept', { hasText: 'Саппорты' }).getByText('Тестова (гость)').waitFor()   // и в свёрнутом отделе видно (саппорт — отдельный отдел, HEAD 08.12)
  await h.locator('.dept .head', { hasText: 'Саппорты' }).click()
  await h.locator('.prow', { hasText: 'Тестова' }).waitFor()
  assert.ok((await h.locator('.prow', { hasText: 'Тестова' }).innerText()).includes('гость до'))
  await h.locator('.prow', { hasText: 'Тестова' }).scrollIntoViewIfNeeded()
  await h.screenshot({ path: `${shots}/v7-komanda-metki.png` })

  // 7. Компьютер: воронка колонками на весь экран
  const pc = await open(b, 1000, 1440)
  await tab(pc, 'Команда')
  await pc.locator('.hrtabs button', { hasText: 'Кандидаты' }).click()
  await pc.locator('.hrpiperow').first().waitFor()
  const cols = await pc.locator('.hrpcol').evaluateAll(xs => xs.map(x => Math.round(x.getBoundingClientRect().top)))
  assert.ok(new Set(cols).size === 1, 'на компьютере этапы — колонками в один ряд: ' + cols)
  await pc.screenshot({ path: `${shots}/v8-voronka-pk.png` })
  await b.close()
  console.log('voronka: ok')
})().catch(e => { console.error(e); process.exit(1) })

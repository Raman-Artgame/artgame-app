// Одно досье на человека (HEAD 28.11 «обязательно»): из Базы, карточки кандидата и Команды — одна карточка.
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const fs = require('fs')
const assert = require('assert')
// новый вход: забыть раздел и открытую карточку (после обновления приложение их восстанавливает — HEAD 04.12)
const fresh = async p => { await p.evaluate(() => Object.keys(sessionStorage).filter(k => /^artgame\.(where|open)\./.test(k)).forEach(k => sessionStorage.removeItem(k))); await p.reload() }
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const shots = '/mnt/project-files/hr/screens/dosye'
fs.mkdirSync(shots, { recursive: true })
const psql = q => execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -qc "${q.replace(/"/g, '\\"')}"`)
const fits = async (p, what) => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), `${what}: ничего не уезжает вбок`)

async function open(b, id, width = 390) {
  const ctx = await b.newContext({ viewport: { width, height: width > 500 ? 900 : 844 }, deviceScaleFactor: 2 })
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

;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'HEAD' })
  await call(2001, '/register', { full_name: 'Ержан Главный' })
  await call(2003, '/register', { full_name: 'Али Сейтов' })
  psql("UPDATE people SET status='active', role_code='lead_artist' WHERE tg_id=2001")
  psql("UPDATE people SET status='active', role_code='support', phone='87010000111', created_at=now() - interval '40 days' WHERE tg_id=2003")
  psql("INSERT INTO objects (id, title, city, bitrix_stage, gip_person_id) SELECT 1501, 'Школа BI', 'Астана', 'UC_AV00QK', id FROM people WHERE tg_id=2001 ON CONFLICT (id) DO NOTHING")
  psql("INSERT INTO objects (id, title, city, bitrix_stage, gip_person_id) SELECT 1502, 'Кафе Арман', 'Астана', 'UC_AV00QK', id FROM people WHERE tg_id=2001 ON CONFLICT (id) DO NOTHING")
  psql(`INSERT INTO talent (kind, sheet, name, phone, city, status, comment, last_contact, key) VALUES
    ('person', 'Художники', 'Али Сейтов', '87010000111', 'Астана', 'Пригласить', 'Аккуратный, хорошо держит линию. Был на пробной в сентябре', 'сентябрь', '87010000111'),
    ('person', 'Помощник принтера', 'Али С.', '87010000111', 'Астана', 'Резерв', '', '', '87010000111')`)
  psql("UPDATE talent t SET person_id=p.id FROM people p WHERE p.phone=t.phone")
  psql(`INSERT INTO candidates (token, dir, full_name, phone, city, stage, source, trial_on, trial_stars, trial_verdict, trial_review, trial_reviewed_at, hired_at, person_id, created_at)
    SELECT 'tok-ali', 'art', 'Али Сейтов', '87010000111', 'Астана', 'hired', 'instagram', current_date - 35, 4, 'take', jsonb_build_object('comment', 'Аккуратный, слушает куратора, немного медленный'),
      now() - interval '35 days', now() - interval '34 days', id, now() - interval '38 days' FROM people WHERE tg_id=2003`)
  for (const [obj, d, stars, note] of [[1501, 30, 5, 'Отлично, чистые края'], [1501, 29, 4, null], [1502, 12, 5, 'Быстро и аккуратно'], [1502, 11, 3, 'Опоздал на час']])
    psql(`INSERT INTO shifts (client_uid, person_id, object_id, zone_code, started_at, ended_at, status, cur_stars, cur_note, cur_by, cur_at)
      SELECT gen_random_uuid(), p.id, ${obj}, 'mural', now() - interval '${d} days', now() - interval '${d} days' + interval '9 hours', 'approved', ${stars}, ${note ? `'${note}'` : 'NULL'},
        g.id, now() - interval '${d - 1} days' FROM people p, people g WHERE p.tg_id=2003 AND g.tg_id=2001`)
  psql(`INSERT INTO wheel_marks (source, cand_id, by_id, marks) SELECT 'trial', c.id, g.id, '{"time":10,"neat":9,"care":8,"quality":7,"speed":4,"task":8,"safety":10,"team":8,"init":6,"resp":8,"comm":9,"skill":7}'::jsonb
    FROM candidates c, people g WHERE c.token='tok-ali' AND g.tg_id=2001`)
  psql(`INSERT INTO talent_ratings (talent_id, stars, comment, object_id, by_id, at) SELECT t.id, 4, 'Можно звать на большие стены', 1502, g.id, now() - interval '9 days'
    FROM talent t, people g WHERE t.sheet='Художники' AND t.phone='87010000111' AND g.tg_id=2001`)
  // надёжность по фактам: не пришёл на пробную — ненадёжный, хотя в базе «хорошие работы»
  psql(`INSERT INTO talent (kind, sheet, name, phone, city, status, comment, key) VALUES ('person', 'Художники', 'Данияр Кайрат', '87010000222', 'Астана', 'Пригласить', 'Хорошие работы, можно звать', '87010000222')`)
  psql(`INSERT INTO candidates (token, dir, full_name, phone, city, stage, trial_on, trial_verdict, trial_review, trial_reviewed_at, trial_moves)
    VALUES ('tok-dan', 'art', 'Данияр Кайрат', '87010000222', 'Астана', 'rejected', current_date - 6, 'no', jsonb_build_object('noshow', true), now(), 2)`)
  psql("UPDATE talent t SET candidate_id=c.id FROM candidates c WHERE c.phone=t.phone")
  execSync(`cd ${BE} && ${PY} -c "import psycopg; from psycopg.rows import dict_row; from artgame import talent, reliability; c = psycopg.connect('${process.env.ARTGAME_DATABASE_URL}', row_factory=dict_row); talent.backfill(c); reliability.apply(c); c.commit()"`)

  // 1. Из Команды
  const h = await open(b, 1000)
  await h.evaluate(() => sessionStorage.setItem('artgame.team.v', 'team'))
  await tab(h, 'Команда')
  await h.locator('.dept .head', { hasText: 'Саппорты' }).click()   // HEAD 08.12: саппорты — отдельный отдел
  await h.locator('.prow', { hasText: 'Али Сейтов' }).click()
  await h.getByRole('button', { name: /Досье/ }).click()
  await h.locator('.ds .dshead').waitFor()
  const t = await h.locator('.ds').innerText()
  for (const s of ['Али Сейтов', 'Саппорт', 'Школа BI', 'Кафе Арман', 'Опоздал на час', 'Можно звать на большие стены', 'Пробная смена', 'Принят в команду', 'Художники', 'Печать'])
    assert.ok(t.includes(s), `в досье есть «${s}»`)
  assert.deepStrictEqual(await h.locator('.dstiles b').allInnerTexts(), ['4', '2', '4.2', '0'])
  await fits(h, 'Досье')
  await h.screenshot({ path: `${shots}/1-dosye-verh.png` })
  await h.locator('.ds .radar').scrollIntoViewIfNeeded()
  await h.screenshot({ path: `${shots}/5-karta.png` })
  await h.locator('.ds .dstime').scrollIntoViewIfNeeded()
  await h.screenshot({ path: `${shots}/2-dosye-istoriya.png` })
  await h.locator('.modal .x').click()

  // 1б. Надёжность в Досье: у Али и плюс (пришёл на пробную), и минус («опоздал») — решает HEAD
  assert.ok(t.toLowerCase().includes('надёжность') && t.includes('опоздал') && t.includes('пришёл на пробную'))
  // 1в. База: Данияр — «ненадёжный» и почему
  await h.evaluate(() => sessionStorage.setItem('artgame.team.v', 'base'))
  await fresh(h)   // как при новом входе: раздел и карточка не восстанавливаются (HEAD 04.12)
  await tab(h, 'Команда')
  const dan = h.locator('.tbrow', { hasText: 'Данияр' })
  await dan.waitFor()
  const dt = await dan.innerText()
  assert.ok(dt.includes('ненадёжный') && dt.includes('не пришёл на пробную') && dt.includes('переносил пробную 2 раза'), dt)
  await dan.locator('.tbmain').click()
  await dan.scrollIntoViewIfNeeded()
  await fits(h, 'База: надёжность')
  await h.screenshot({ path: `${shots}/3-baza-nadezhnost.png` })
  await dan.getByRole('button', { name: 'Досье' }).click()
  await h.locator('.dsrely').waitFor()
  assert.ok((await h.locator('.dsrely').innerText()).includes('Ненадёжный'))
  await h.locator('.dsrely').scrollIntoViewIfNeeded()
  await h.screenshot({ path: `${shots}/4-dosye-nadezhnost.png` })
  await h.locator('.modal .x').click()

  // 2. Из карточки кандидата — тот же человек
  const ali = (await call(1000, '/hr/candidates?stage=hired')).items?.find(x => x.full_name === 'Али Сейтов')
  const fromC = await call(1000, `/hr/dossier?cand=${ali ? ali.id : 1}`)
  const fromT = await call(1000, `/hr/dossier?talent=${fromC.base[0].id}`)
  assert.strictEqual(fromC.app.id, fromT.app.id)
  assert.strictEqual(fromC.events.length, fromT.events.length)
  console.log('dosye ok', fromC.events.length, 'событий')
  await b.close()
})().catch(e => { console.error(e); process.exit(1) })

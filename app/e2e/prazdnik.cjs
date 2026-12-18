// Праздник команды (HEAD 04.12): день рождения ARTGAME 15.12, 16:00 (с 14.12 — сбор 15:30, миграция 197) — красный баннер с таймером на самом верху у приглашённых.
// Закрыть нельзя; саппорты не видят, кроме Али Буториной и Индиры; адрес — только с 12:00 15.12; после праздника баннер уходит сам.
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
const DB = process.env.ARTGAME_DATABASE_URL || 'postgresql://t:t@localhost/e2e'
const sql = q => execSync(`psql ${DB} -qAtc "${q}"`).toString().trim()

;(async () => {
  await call(1000, '/register', { full_name: 'Раман Холопов' })
  sql(`INSERT INTO people (tg_id, full_name, role_code, status, profile_at) VALUES
    (2101,'Аля Буторина','support','active',now()), (2102,'Индира Сапарова','support','active',now()),
    (2103,'Пётр Саппортов','support','active',now()), (2104,'Арслан Художников','artist','active',now()),
    (2105,'Анна Тарапата','mop','active',now()), (2106,'Глеб Дизайнов','lead_designer','active',now())
    ON CONFLICT (tg_id) DO NOTHING`)
  sql(`UPDATE people SET status='active', role_code='head' WHERE tg_id=1000`)
  sql(`UPDATE people SET photo_later='2099-01-01' WHERE photo_at IS NULL AND photo_later IS NULL`)   // селфи при входе (HEAD 08.12) — не в этом тесте
  // миграция 163 ещё раз — уже с людьми: из саппортов зовёт только Алю и Индиру
  sql('DELETE FROM team_party')
  execSync(`psql ${DB} -q -f ${BE}/migrations/163_team_party.sql`)
  const add = sql("SELECT array_to_string(add_ids, ',') FROM team_party")
  assert.equal(add.split(',').length, 2, 'из саппортов — двое: ' + add)

  // кто видит
  assert.ok((await call(2104, '/party'))?.title, 'художник видит')
  assert.ok((await call(2101, '/party'))?.title, 'Аля видит')
  assert.ok((await call(2102, '/party'))?.title, 'Индира видит')
  assert.equal(await call(2103, '/party'), null, 'другой саппорт не видит')
  const adm = await call(1000, '/party/admin')
  assert.deepEqual(adm.people.filter(x => x.invited).map(x => x.full_name).sort(),
    ['Аля Буторина', 'Анна Тарапата', 'Арслан Художников', 'Глеб Дизайнов', 'Индира Сапарова', 'Раман Холопов'])

  // адрес вписан, но до 12:00 15.12 сервер его не отдаёт
  await call(1000, `/party/${adm.party.id}`, { address: 'Алматы, пр. Достык 105, ресторан «Тест»' })
  const before = await call(2104, '/party')
  assert.equal(before.address, '', 'адрес до 12:00 скрыт')
  assert.equal(before.address_open, false)

  const b = await chromium.launch()
  const shot = async (id, name, width = 390, prep) => {
    const ctx = await b.newContext({ viewport: { width, height: 844 }, deviceScaleFactor: 2 })
    const p = await ctx.newPage()
    const d = sign(id)
    await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
    await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
    await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
    await p.goto('http://127.0.0.1:4173/')
    if (prep) await prep(p)
    else { await p.locator('.party').waitFor(); await p.waitForTimeout(1200) }
    assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), 'нет прокрутки вбок: ' + name)
    await p.screenshot({ path: `${shots}/${name}.png` })
    return { p, ctx }
  }
  // художник: баннер первым на странице, без кнопки «закрыть», адрес ещё закрыт
  const a = await shot(2104, 'prazdnik-1-hudozhnik')
  assert.ok(await a.p.evaluate(() => { const el = document.querySelector('.party'); const r = el.getBoundingClientRect(); return r.top < 20 }), 'баннер на самом верху')
  await a.p.getByText('Адрес появится здесь сам 15 декабря в 12:00', { exact: false }).waitFor()
  assert.equal(await a.p.locator('.party button').count(), 0, 'у сотрудника в баннере нет кнопок')
  // таймер идёт
  const t1 = await a.p.locator('.partytimer').innerText(); await a.p.waitForTimeout(1500)
  assert.notEqual(t1, await a.p.locator('.partytimer').innerText(), 'таймер тикает')
  await a.ctx.close()
  // другой саппорт — без баннера
  const s = await shot(2103, 'prazdnik-2-sapport-net', 390, async p => { await p.locator('nav').waitFor(); await p.waitForTimeout(1500) })
  assert.equal(await s.p.locator('.party').count(), 0)
  await s.ctx.close()
  // HEAD: «Изменить» — адрес и список приглашённых
  const h = await shot(1000, 'prazdnik-3-head', 390, async p => {
    await p.locator('.party').waitFor()
    await p.getByRole('button', { name: /Изменить/ }).click()
    await p.getByText('Приглашены · 6').waitFor()
    await p.locator('.party').evaluate(el => el.scrollIntoView())
  })
  await h.p.screenshot({ path: `${shots}/prazdnik-3-head-spisok.png`, fullPage: true })
  // HEAD убрал Петра-саппорта? он и так не зван — позовём и уберём обратно
  await h.p.getByRole('button', { name: /Не приглашены · 1/ }).click()
  await h.p.locator('.partyperson', { hasText: 'Пётр Саппортов' }).locator('input').click()
  await h.p.getByText('Приглашены · 7').waitFor()
  await h.p.locator('.partyperson', { hasText: 'Пётр Саппортов' }).locator('input').click()
  await h.p.getByText('Приглашены · 6').waitFor()
  // HEAD 05.12: у HEAD — «Свернуть» и «×» (до конца сессии)
  await h.p.locator('.party').getByRole('button', { name: 'Свернуть', exact: true }).click()
  await h.p.locator('.partymini').waitFor()
  await h.p.evaluate(() => scrollTo(0, 0))
  await h.p.screenshot({ path: `${shots}/prazdnik-6-head-svernut.png` })
  await h.p.reload(); await h.p.locator('.partymini').waitFor()
  await h.p.getByRole('button', { name: 'Скрыть до конца сессии' }).click()
  await h.p.reload(); await h.p.locator('nav').waitFor(); await h.p.waitForTimeout(1500)
  assert.equal(await h.p.locator('.party').count(), 0, 'HEAD скрыл — в этой сессии нет')
  await h.ctx.close()
  // компьютер
  const pc = await shot(2105, 'prazdnik-4-pk', 1440)
  await pc.ctx.close()

  // 12:00 15.12 — адрес появляется сам
  sql("UPDATE team_party SET address_open_at = now() - interval '1 minute'")
  const o = await shot(2104, 'prazdnik-5-adres', 390, async p => { await p.getByText('ресторан «Тест»').waitFor() })
  const map = o.p.getByText('Открыть на карте')
  await map.waitFor()
  assert.match(await map.getAttribute('href'), /^https:\/\/2gis\.kz\/search\//, 'без ссылки — поиск адреса в 2ГИС')
  await call(1000, `/party/${adm.party.id}`, { map_url: 'https://2gis.kz/astana/firm/70000001059358307' })
  assert.equal((await call(2104, '/party')).map_url, 'https://2gis.kz/astana/firm/70000001059358307', 'ссылка HEAD на место')
  await o.ctx.close()
  // после праздника — баннера нет
  sql("UPDATE team_party SET hide_at = now() - interval '1 minute'")
  assert.equal(await call(2104, '/party'), null, 'после праздника баннер ушёл')
  sql("UPDATE team_party SET address_open_at = timestamp '2026-12-15 12:00' AT TIME ZONE 'Asia/Almaty', hide_at = timestamp '2026-12-16 06:00' AT TIME ZONE 'Asia/Almaty'")
  console.log('prazdnik ok')
  await b.close()
})().catch(e => { console.error(e); process.exit(1) })

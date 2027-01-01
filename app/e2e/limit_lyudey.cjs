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
const shots = process.env.SHOTS || '/var/tmp'
const sql = q => execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -qc "${q}"`)

async function open(b, id) {
  const ctx = await b.newContext({ viewport: { width: 375, height: 740 }, deviceScaleFactor: 2 })
  const pg = await ctx.newPage()
  const d = sign(id)
  await pg.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await pg.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await pg.goto('http://127.0.0.1:4173/')
  await pg.locator('nav').waitFor()
  return pg
}
const noScroll = async pg => assert.ok(await pg.evaluate(() => document.documentElement.scrollWidth <= 376), 'горизонтальная прокрутка')
const post = async (id, path) => (await fetch(API + path, { method: 'POST', headers: { 'X-Telegram-Init-Data': sign(id) } })).json()

// Лимит людей на объекте (HEAD 30.11): лимит из согласованного КП, сверх — «Нужно больше», решает HEAD на Пульте.
;(async () => {
  await call(1000, '/register', { full_name: 'Раман Холопов' })
  const ids = {}
  for (const [tg, name, role] of [[7901, 'Ангелина Ким', 'lead_artist'], [7911, 'Али Сейтов', 'support'], [7912, 'Анель Ахметова', 'support'],
    [7913, 'Степан Витвицкий', 'support']]) {
    const p = await call(tg, '/register', { full_name: name })
    await call(1000, `/people/${p.id}`, { role_code: role, zones: ['mural'] })
    ids[tg] = p.id
  }
  sql(`INSERT INTO objects (id, title, city, bitrix_stage) VALUES (1700, '1700 · ШКОЛА — ШЫМКЕНТ', 'Шымкент', 'UC_AV00QK') ON CONFLICT (id) DO UPDATE SET city='Шымкент'`)
  sql(`INSERT INTO kp_agreed (deal_id, total, data, agreed_by) SELECT 1700, 900000, '{\\"crew\\": 2, \\"shifts\\": 6}'::jsonb, id FROM people WHERE tg_id=1000`)
  await call(1000, '/objects/1700/gip', { person_id: ids[7901] })
  const b = await chromium.launch()

  // куратор ГИП: ставит двоих — лимит набран, третьего поставить нельзя
  const gip = await open(b, 7901)
  await gip.locator('nav button', { hasText: 'Проекты' }).click()
  await gip.locator('.pcard', { hasText: '1700' }).first().click()
  await gip.locator('.crewlim', { hasText: 'Люди 0 из 2' }).waitFor()
  await gip.locator('.crewnext', { hasText: 'Поставьте ещё 2 чел.' }).waitFor()
  await gip.locator('.crew').scrollIntoViewIfNeeded()
  await gip.locator('.crew').screenshot({ path: `${shots}/komanda-1-pusto.png` })
  // HEAD 30.11: саппорта не поставили — у него нет объектов; HEAD видит «Команда не набрана»
  const sup = await open(b, 7913)
  await sup.getByText('Тебя пока не поставили ни на один объект').waitFor()
  await noScroll(sup)
  await sup.screenshot({ path: `${shots}/komanda-2-sapport.png` })
  assert.deepStrictEqual((await call(1000, '/head/pulse')).no_crew.map(x => x.id), [1700])
  for (const n of ['Али Сейтов', 'Анель Ахметова']) {
    await gip.locator('.crew select').selectOption({ label: `${n} · Саппорт` }).catch(async () => gip.locator('.crew select').selectOption({ index: 1 }))
    await gip.getByRole('button', { name: 'Поставить' }).click()
    await gip.locator('.crew .who', { hasText: n }).waitFor()
  }
  await gip.locator('.crewlim', { hasText: 'Люди 2 из 2' }).waitFor()
  await gip.locator('.crewnext', { hasText: 'Команда набрана.' }).waitFor()
  await gip.locator('.crewfull').getByText('Лимит людей на объекте набран').waitFor()
  assert.strictEqual(await gip.locator('.crew select').count(), 0, 'сверх лимита выбора нет')
  assert.strictEqual((await fetch(API + '/objects/1700/crew', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(7901) },
    body: JSON.stringify({ person_id: ids[7913] }) })).status, 409)
  await gip.locator('.crew').scrollIntoViewIfNeeded(); await noScroll(gip)
  await gip.locator('.crew').screenshot({ path: `${shots}/limit-1-nabran.png` })
  await gip.getByRole('button', { name: 'Нужно больше' }).click()
  await gip.locator('.crewfull textarea').fill('Клиент сдвинул сдачу на два дня раньше')
  await gip.locator('.crew').screenshot({ path: `${shots}/limit-2-zapros.png` })
  await gip.getByRole('button', { name: 'Отправить HEAD' }).click()
  await gip.locator('.crewfull', { hasText: 'Запрос у HEAD: ещё 1 чел.' }).waitFor()

  // HEAD: на Пульте строка, одобряет — лимит вырос
  const head = await open(b, 1000)
  // HEAD 29.12: на Пульте этих строк нет — они в «Ещё → Сводка недели», цифра запроса на «Ещё»
  const svodka = async () => { await head.locator('nav button').last().click(); await head.locator('.sheetbox button', { hasText: 'Сводка' }).click(); await head.locator('.dghead').waitFor() }
  await head.locator('.pulse-hero').waitFor()
  assert.strictEqual(await head.locator('.qrow', { hasText: /Люди сверх лимита|Команда не набрана|Перерасход смен/ }).count(), 0, 'на Пульте лишнего нет')
  await svodka()
  const row = head.locator('.qrow', { hasText: 'Люди сверх лимита: 1' })
  await row.click()
  const ask = head.locator('.crewask')
  assert.match(await ask.innerText(), /№ 1700.*Ангелина Ким просит ещё 1 чел\. Сейчас 2 из 2.*Клиент сдвинул сдачу/s)
  await ask.evaluate(e => e.scrollIntoView({ block: 'center' })); await head.waitForTimeout(300); await noScroll(head)
  await head.screenshot({ path: `${shots}/limit-3-pult.png` })
  await ask.getByRole('button', { name: 'Одобрить' }).click()
  await row.waitFor({ state: 'detached' })
  await fresh(gip)   // как при новом входе: раздел и карточка не восстанавливаются (HEAD 04.12)
  await gip.locator('nav button', { hasText: 'Проекты' }).click()
  await gip.locator('.pcard', { hasText: '1700' }).first().click()
  await gip.locator('.crewlim', { hasText: 'Люди 2 из 3' }).waitFor()
  await gip.locator('.crewlim', { hasText: '+1 одобрил HEAD' }).waitFor()
  await gip.locator('.crew select').waitFor()
  await gip.locator('.crew').scrollIntoViewIfNeeded()
  await gip.locator('.crew').screenshot({ path: `${shots}/limit-4-odobreno.png` })
  // Перерасход смен (HEAD 01.12): решение прямо на Пульте — спросить куратора ГИП или принять
  sql(`INSERT INTO shifts (client_uid, person_id, object_id, zone_code, started_at, ended_at, status) SELECT gen_random_uuid(), ${ids[7911]}, 1700, 'mural', now() - (g || ' days')::interval, now() - (g || ' days')::interval + interval '10 hours', 'approved' FROM generate_series(1, 7) g`)   // HEAD 01.12: факт по часам — 7 × 10 ч = 7 смен
  head.on('dialog', d => d.accept())
  await fresh(head)   // как при новом входе: раздел и карточка не восстанавливаются (HEAD 04.12)
  await svodka()
  const orow = head.locator('.qrow', { hasText: 'Перерасход смен: 1' })
  await orow.click()
  const oc = head.locator('.crewask', { hasText: 'По норме' })
  assert.match(await oc.innerText(), /№ 1700.*По норме 6 смен, отработано 7 \(70 ч, смена — 10 ч\)\. Сверх нормы: 1\..*Куратор ГИП: Ангелина Ким/s)
  await oc.getByRole('button', { name: 'Спросить куратора ГИП' }).click()
  await oc.getByText('спросили', { exact: false }).waitFor()
  await oc.evaluate(e => e.scrollIntoView({ block: 'center' })); await head.waitForTimeout(300); await noScroll(head)
  await head.screenshot({ path: `${shots}/pererashod-pult.png` })
  await oc.getByRole('button', { name: 'Принять перерасход' }).click()
  await orow.waitFor({ state: 'detached' })
  await b.close()
  console.log('OK: лимит людей и перерасход смен — набран, «Нужно больше», HEAD одобрил на Пульте')
})().catch(e => { console.error('FAIL', e.message); process.exit(1) })

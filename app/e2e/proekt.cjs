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
const sql = q => execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -qc "${q}"`)
const bxCalls = async () => (await fetch(API + '/_e2e/bx_calls')).json()

async function open(b, id, width) {
  const ctx = await b.newContext({ viewport: { width, height: width > 600 ? 900 : 844 }, deviceScaleFactor: 2 })
  const pg = await ctx.newPage()
  const d = sign(id)
  await pg.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await pg.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await pg.goto('http://127.0.0.1:4173/')
  await pg.locator('nav').waitFor()
  return pg
}
async function tab(p, name) {
  const nav = p.locator('nav')
  const re = new RegExp(`^${name}\\s*\\d*$`)
  await nav.locator('button').first().waitFor()
  if (await nav.getByRole('button', { name: re }).waitFor({ timeout: 1500 }).then(() => true, () => false)) return nav.getByRole('button', { name: re }).click()
  await nav.locator('button').last().click()
  await p.locator('.sheetbox').getByRole('button', { name, exact: true }).click()
}
async function card(p, id) {
  await tab(p, 'Сделки')
  await p.locator('.kb .kcol, .kphone, .kstages').first().waitFor({ state: 'attached' })
  await p.locator('.card input[placeholder^="Номер"]').fill(String(id))
  await p.locator('.kc', { hasText: `№ ${id}` }).first().click()
  await p.locator('.hero .steps').waitFor()
}

// HEAD 30.11 по сделке 1709: «где тут вся информация: ГИП, продакшн… почему карточка урезанная», «почему куратор ГИП в битриксе
// не заполняется». Блок «Проект» в карточке сделки; ГИП и люди на объекте — сразу в сделку Битрикса; старые проекты — «Дозаписать».
;(async () => {
  await call(1000, '/register', { full_name: 'Раман Холопов' })
  const ids = {}
  for (const [tg, name, role] of [[7901, 'Ангелина Ким', 'lead_artist'], [7911, 'Али Сейтов', 'support']]) {
    const p = await call(tg, '/register', { full_name: name })
    await call(1000, `/people/${p.id}`, { role_code: role, zones: ['mural'] })
    ids[tg] = p.id
  }
  sql(`UPDATE people SET bitrix_user_id=4901 WHERE tg_id=7901`)
  sql(`INSERT INTO objects (id, title, city, bitrix_stage) VALUES (1700, '1700 · ШКОЛА — ШЫМКЕНТ', 'Шымкент', 'UC_AV00QK') ON CONFLICT (id) DO NOTHING`)
  // куратор ГИП из приложения — сразу в поле «Куратор ГИП» сделки и комментарием в ленту
  const g = await call(1000, '/objects/1700/gip', { person_id: ids[7901] })
  assert.strictEqual(g.bx, 'ok', JSON.stringify(g))
  let calls = await bxCalls()
  assert.ok(calls.some(c => c.method === 'crm.deal.update' && c.params.id === 1700 && c.params.fields.UF_CRM_ARTGAME_PROJECT_CURATOR === 4901), 'ГИП в сделке')
  assert.ok(calls.some(c => c.method === 'crm.timeline.comment.add' && /куратор ГИП — Ангелина Ким/.test(c.params.fields.COMMENT)))
  await call(7901, '/objects/1700/crew', { person_id: ids[7911] })   // у саппорта нет пользователя Битрикса — в «Художники» не попадёт
  sql(`UPDATE objects SET gip_person_id=NULL WHERE id=731`)
  const b = await chromium.launch()

  // компьютер: блок «Проект» справа под показателями; шаг «Расчёт» не висит, если «Итог с клиентом» уже стоит
  sql(`INSERT INTO kp_agreed (deal_id, total, data, agreed_by) SELECT 1700, 2400000, '{}'::jsonb, id FROM people WHERE tg_id=1000`)
  const p = await open(b, 1000, 1440)
  await card(p, 1700)
  const pj = p.locator('.dealside .dealproj')
  await pj.waitFor()
  assert.match(await pj.textContent(), /Проект.*Открыть проект.*Куратор ГИПАнгелина Ким.*На объектеАли Сейтов.*Дизайнер.*Старт · сдача.*Смены.*ещё не было.*Работы сданынет.*Продакшннет фото и видео/)
  assert.ok(!(await p.locator('.hero .steps > div.next', { hasText: 'Расчёт' }).count()), 'шаг «Расчёт» пройден: итог с клиентом')
  assert.ok(!/Посчитать цену и срок/.test(await p.locator('.hero .nextstep').textContent()), 'следующий шаг — не расчёт')
  assert.ok(await p.evaluate(() => { const b = document.querySelector('.hero .nextstep b'); return !b || b.getBoundingClientRect().height < 40 }), '«Следующий шаг» не рвётся по буквам')
  await p.evaluate(() => scrollTo(0, 0)); await p.waitForTimeout(300)
  await p.screenshot({ path: `${shots}/sdelka-proekt-1440.png` })
  // «Дописать»: сделка в работе, а старта и сдачи нет — вводятся прямо в карточке
  await p.locator('.hero').getByRole('button', { name: 'Заполнить недостающее' }).click().catch(async () => {
    await p.locator('.hero .morebtn').click(); await p.locator('.hero').getByRole('button', { name: 'Заполнить карточку' }).click() })
  const late = p.locator('.sheetbox .latefill', { hasText: 'без «В производство»' })
  await late.waitFor()
  await late.locator('input[type=date]').first().fill('2026-11-20')
  await late.locator('input[type=date]').nth(1).fill('2026-12-05')
  await late.screenshot({ path: `${shots}/sdelka-dopisat.png` })
  await late.getByRole('button', { name: /Записать в Битрикс \(2\)/ }).click()
  await p.locator('.toast', { hasText: 'Записано в Битрикс' }).waitFor()
  calls = await bxCalls()
  assert.ok(calls.some(c => c.method === 'crm.deal.update' && c.params.fields.UF_CRM_ARTGAME_PROJECT_START_ACTUAL === '2026-11-20'), 'старт в сделке')
  await pj.locator('.srow', { hasText: '20.11.2026 → 05.12.2026' }).waitFor()
  // «Открыть проект» — карточка проекта
  await pj.getByRole('button', { name: 'Открыть проект' }).click()
  await p.locator('.phero', { hasText: 'ШКОЛА' }).waitFor()

  // HEAD в «Проектах»: старый проект, где ГИП стоит только в приложении, — в списке «Дозаписать в Битрикс»
  sql(`INSERT INTO objects (id, title, city, bitrix_stage, gip_person_id) SELECT 1601, '1601 · КАФЕ', 'Астана', 'UC_AV00QK', id FROM people WHERE tg_id=7901 ON CONFLICT (id) DO UPDATE SET gip_person_id=EXCLUDED.gip_person_id`)
  await p.locator('.phero .back').click()
  const sync = p.locator('.bxsync')
  await sync.waitFor()
  assert.match(await sync.textContent(), /В Битриксе не хватает данных из приложения.*Проектов: 1/)
  await sync.getByRole('button', { name: 'Посмотреть' }).click()
  assert.match(await sync.textContent(), /№ 1601.*Куратор ГИП:.*→.*Ангелина Ким.*Дозаписать в Битрикс \(1\)/)
  await sync.screenshot({ path: `${shots}/dozapisat-bitrix.png` })
  await sync.getByRole('button', { name: /Дозаписать в Битрикс/ }).click()
  await sync.getByText(/Записано в Битрикс: 1/).waitFor()
  calls = await bxCalls()
  assert.ok(calls.some(c => c.method === 'crm.deal.update' && c.params.id === 1601 && c.params.fields.UF_CRM_ARTGAME_PROJECT_CURATOR === 4901))

  // HEAD 30.11: продакшн не держит закрытие — давим на куратора ГИП. Сдали 30 ч назад, продакшна нет: МОП видит плашку
  await fetch(API + '/_e2e/consts', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ 'prod.remind.repeat_h': '24', 'prod.remind.head_h': '48', 'prod.freeze_h': '72' }) })
  sql(`UPDATE objects SET done_on=current_date - 1, prod_due_at=now() - interval '30 hours' WHERE id=1700`)
  await card(p, 1700)
  await p.locator('.dealside .prodlate', { hasText: 'Ждём продакшн от Ангелина Ким' }).waitFor()
  assert.match(await p.locator('.dealside .prodlate').textContent(), /30 ч после сдачи.*Закрыть сделку это не мешает/)
  await p.locator('.dealside .dealproj').screenshot({ path: `${shots}/prodakshn-zhdyom-mop.png` })
  // саппорт из бригады: в карточке проекта — «Фото в Продакшн» и подсказка, как снимать
  const crew = await open(b, 7911, 390)
  await tab(crew, 'Проекты')
  await crew.locator('.pcard', { hasText: '1700' }).first().click()
  const pb = crew.locator('.prodbox')
  await pb.waitFor()
  assert.match(await pb.textContent(), /Ждём продакшн · 30 ч после сдачи.*Фото в Продакшн.*Как снимать продакшн.*Общий план/)
  assert.ok(await pb.locator('details.prodtips[open]').count(), 'ждём продакшн — подсказка раскрыта')
  await pb.scrollIntoViewIfNeeded(); await crew.waitForTimeout(300)
  await pb.screenshot({ path: `${shots}/prodakshn-brigada.png` })
  // бригада загрузила — файл ждёт куратора; куратор подтверждает, ожидание снимается
  const f = execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -tAc "INSERT INTO files (client_uid, object_id, kind, name, mime, drive_id, status, uploaded_by, media_type, review, gip_ok) SELECT gen_random_uuid(), 1700, 'media', 'финал.jpg', 'image/jpeg', 'drv-fin', 'ready', id, 'photo', 'pending', false FROM people WHERE tg_id=7911 RETURNING id"`).toString().trim().split('\n')[0]
  const g2 = await open(b, 7901, 390)
  await tab(g2, 'Проекты')
  await g2.locator('.pcard', { hasText: '1700' }).first().click()
  const gb = g2.locator('.prodbox')
  await gb.locator('.prodwait', { hasText: 'финал.jpg · Али Сейтов' }).waitFor()
  await gb.screenshot({ path: `${shots}/prodakshn-kurator-podtverdit.png` })
  await gb.getByRole('button', { name: 'Подтвердить' }).click()
  await gb.getByText('Подтверждено').waitFor()
  assert.strictEqual(execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -tAc "SELECT prod_got_at IS NOT NULL FROM objects WHERE id=1700"`).toString().trim(), 't')
  assert.ok(f)

  // телефон: блок «Проект» под шапкой карточки, без горизонтальной прокрутки
  const m = await open(b, 1000, 390)
  await card(m, 1700)
  await m.locator('.dealproj').waitFor()
  assert.ok(await m.evaluate(() => document.documentElement.scrollWidth <= 391), 'горизонтальная прокрутка')
  await m.locator('.dealproj').scrollIntoViewIfNeeded(); await m.waitForTimeout(300)
  await m.screenshot({ path: `${shots}/sdelka-proekt-phone.png` })
  await b.close()
  console.log('proekt ok')
})().catch(e => { console.error(e); process.exit(1) })

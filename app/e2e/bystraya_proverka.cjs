// HEAD 27.12: «в ускоренном формате утверждать смены», «в правки тоже бота», «одной кнопкой самое крутое — в Продакшн».
// Пачка с одной оценкой → спорные по одной → «Вернуть» → правки с ботом → разбор «В Продакшн» по проектам и возврат. Пустая база, API — e2e/fake_api.py.
const { chromium } = require('playwright')
const { execSync, execFileSync } = require('child_process')
const assert = require('assert')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => {
  const r = await fetch(API + path, { method: body ? 'POST' : 'GET', headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })
  const j = await r.json(); assert.ok(r.ok, `${path}: ${JSON.stringify(j)}`); return j
}
const psql = q => execFileSync('psql', [process.env.ARTGAME_DATABASE_URL, '-tAqc', q]).toString().trim()
const shots = process.env.SHOTS || '/var/tmp'
const JPG = 'data:image/jpeg;base64,' + require('fs').readFileSync(__dirname + '/chek.png').toString('base64')
const uid = () => require('crypto').randomUUID()
const day = n => new Date(Date.now() - n * 864e5).toISOString().slice(0, 10)

async function open(b, viewport) {
  const p = await (await b.newContext({ viewport, deviceScaleFactor: 2 })).newPage()
  p.errs = []
  p.on('pageerror', e => p.errs.push(e.message))
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'HEAD' } }, ready() {} } } }, sign(1000))
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.goto('http://127.0.0.1:4173/')
  const nav = p.locator('nav')
  const btn = nav.getByRole('button', { name: 'Проверка', exact: true })
  if (await btn.waitFor({ timeout: 3000 }).then(() => true, () => false)) await btn.click()
  else { await nav.locator('button').last().click(); await p.locator('.sheetbox').getByRole('button', { name: 'Проверка', exact: true }).click() }
  await p.locator('.revsec').waitFor()
  return p
}

;(async () => {
  await call(1000, '/register', { full_name: 'HEAD' })
  const ids = {}
  for (const [tg, name, role] of [[3000, 'Анна Жаркова', 'lead_artist'], [2000, 'Дана Ким', 'artist']]) {
    ids[tg] = (await call(tg, '/register', { full_name: name })).id
    await call(1000, `/people/${ids[tg]}`, { role_code: role, zones: ['mural'] })
  }
  psql("INSERT INTO objects (id, title, city, bitrix_stage) VALUES (731, 'Кафе', 'Алматы', 'UC_AV00QK'), (732, 'Школа', 'Алматы', 'UC_AV00QK'), (733, 'Паркинг', 'Алматы', 'UC_AV00QK') ON CONFLICT (id) DO NOTHING")
  const shift = async (n, hours) => {
    const u = uid(), t = Date.parse(day(n) + 'T04:00:00Z')
    await call(3000, '/shifts/start', { client_uid: u, object_id: 731, zone_code: 'mural', started_at: new Date(t).toISOString(), photo_before: JPG })
    return (await call(3000, '/shifts/finish', { client_uid: u, ended_at: new Date(t + hours * 36e5).toISOString(), area_m2: 12, work_done: 'Фон левой стены', photo_after: JPG })).id
  }
  const s = []
  for (const [n, h] of [[7, 9], [6, 9], [5, 9], [4, 9], [3, 13]]) s.push(await shift(n, h))
  for (const [i, id] of s.entries()) {
    const f = i === 1 ? [{ code: 'video', text: 'Нет видео «после»' }] : i === 3 ? [{ code: 'area', text: 'Указано 12 м², на фото видно около 4 м²' }] : []
    psql(`INSERT INTO shift_photo_checks (shift_id, status, flags, model, checked_at) VALUES (${id}, '${f.length ? 'warn' : 'ok'}', '${JSON.stringify(f)}', 't', now()) ON CONFLICT (shift_id) DO UPDATE SET status=excluded.status, flags=excluded.flags`)
  }
  await call(3000, '/appeals', { client_uid: uid(), kind: 'shift_late', why: 'забыла внести', day: day(9), object_id: 731, zone_code: 'mural', start_time: '9:30', hours: 16, work_done: 'слой белого' })
  await call(2000, '/appeals', { client_uid: uid(), kind: 'shift_late', why: 'забыла', day: day(9), object_id: 731, zone_code: 'mural', start_time: '10:00', hours: 8, work_done: 'грунт' })   // сотрудник: сначала куратор
  // «Продакшн»: два проекта, шесть сильных и слабых файлов
  for (const [i, [o, nice, st, shot]] of [[731, 5, 'после', 'общий план'], [731, 5, 'после', 'деталь'], [731, 2, 'после', 'угол'], [732, 4, 'готово', 'общий план'], [732, 5, 'до', 'общий план']].entries())
    psql(`INSERT INTO files (client_uid, object_id, kind, name, mime, size, drive_id, uploaded_by, status, media_type, ai_tags, review)
      VALUES (gen_random_uuid(), ${o}, 'media', 'стена ${i}.png', 'image/png', 10, (SELECT drive_id FROM files WHERE drive_id IS NOT NULL ORDER BY id LIMIT 1), ${ids[3000]}, 'ready', 'photo',
      '${JSON.stringify({ stage: st, nice, shot, ok: true, project: true, desc: 'стена' })}', 'pending')`)

  // выбор куратора: фото, видео без автометки (так застревало на test) и забракованное Claude
  for (const [n, mime, tags] of [[5, 'image/png', null], [6, 'video/mp4', null], [7, 'image/png', { stage: 'после', nice: 3, shot: 'угол', ok: false, issue: 'вёдра в кадре', project: true }]])
    psql(`INSERT INTO files (client_uid, object_id, kind, name, mime, size, drive_id, uploaded_by, status, ai_tags, review, review_note)
      VALUES (gen_random_uuid(), 733, 'photo', 'стена ${n}.png', '${mime}', 10, (SELECT drive_id FROM files WHERE drive_id IS NOT NULL ORDER BY id LIMIT 1), ${ids[3000]}, 'ready',
      ${tags ? `'${JSON.stringify(tags)}'` : 'NULL'}, 'pending', 'Выбрал(а) куратор Анна Жаркова')`)

  const b = await chromium.launch()
  const p = await open(b, { width: 390, height: 844 })
  const snap = (q, n) => q.screenshot({ path: `${shots}/bp-${n}.png` })
  const st = () => psql(`SELECT string_agg(status || coalesce(cur_stars::text,''), ',' ORDER BY id) FROM shifts WHERE id IN (${s})`)
  const box = p.locator('.quick')
  await p.locator('.qhome').getByText('3 пачкой').waitFor()
  await p.waitForTimeout(600); await snap(p, '1-glavnyi')

  // 1. Пачка: без оценки нельзя, одну убираем, отправляем, «Вернуть», снова отправляем
  await p.locator('.qhome .qrow', { hasText: 'Смены' }).click()
  await box.getByText('3 из 3').waitFor()
  assert.equal(await box.getByText('нет видео').count(), 1)
  assert.ok(await box.getByRole('button', { name: 'Поставь оценку' }).isDisabled())
  await p.waitForTimeout(500); await snap(p, '2-pachka')
  await box.locator('.qtile').first().click()
  await box.getByRole('button', { name: '5 из 5' }).click()
  await box.getByRole('button', { name: 'Утвердить 2 · 5★' }).click()
  await box.getByRole('button', { name: 'Вернуть' }).click()
  await box.getByText('2 из 3').waitFor()
  await p.waitForTimeout(5500)
  assert.ok(!st().includes('approved'), 'возвращённое не должно уйти')
  await box.getByRole('button', { name: 'Утвердить 2 · 5★' }).click()
  await box.getByText('1 из 3').waitFor()
  // 2. По одной: звезда — утверждено и следующая; отказ — с причиной; «Потом»
  await p.waitForTimeout(500); await snap(p, '3-po-odnoi')
  await box.getByRole('button', { name: '4 из 5' }).click()
  await box.getByText('2 из 3').waitFor()
  await box.getByRole('button', { name: 'Отклонить' }).click()
  await snap(p, '4-otkaz')
  await box.getByRole('button', { name: 'Площадь не сходится' }).click()
  await box.getByText('3 из 3').waitFor()
  await box.getByText(/дольше 12 ч/).waitFor()
  await box.getByRole('button', { name: 'Потом' }).click()
  await box.getByText('Отложено: 1').waitFor()
  await snap(p, '5-itog')
  const res = st().split(',').map(x => x.replace(/\d/, ''))
  assert.deepEqual(res.slice().sort(), ['approved', 'approved', 'approved', 'rejected', 'submitted'], st())
  assert.equal(res[4], 'submitted')

  // 3. «Дальше: Правки»: бот показывает, что сошлось и что нет; решение — за HEAD
  await box.getByRole('button', { name: /Дальше: Правки/ }).click()
  await box.getByText(/16 ч подряд/).waitFor()
  await p.waitForTimeout(500); await snap(p, '6-pravki')
  await box.getByRole('button', { name: 'Отклонить' }).click()
  await box.getByRole('button', { name: 'Не подтверждается' }).click()
  await box.getByRole('button', { name: 'Закрыть', exact: true }).last().click()
  await box.waitFor({ state: 'detached' })
  assert.equal(psql("SELECT string_agg(status, ',' ORDER BY id) FROM appeals"), 'rejected,submitted')

  // 4. «В Продакшн» (HEAD 29.12: «опять не удобно»): проект на экран, лучшее и выбор куратора отмечены, остальное — в отчёты
  const rv = () => psql("SELECT string_agg(name || '=' || review, ',' ORDER BY id) FROM files WHERE name LIKE 'стена%'")
  await p.locator('.revsec').getByRole('button', { name: /В Продакшн/ }).click()
  const card = p.locator('.prodbest')
  await card.getByRole('button', { name: 'Разобрать по проектам · 3' }).waitFor()
  await card.getByRole('button', { name: /Отправить все сразу · 5/ }).waitFor()
  await p.waitForTimeout(500); await snap(p, '7-prodakshn')
  await card.getByRole('button', { name: /Разобрать/ }).click()
  await box.getByText('№733').waitFor()
  await box.getByText('вёдра в кадре').waitFor()
  await p.waitForTimeout(600); await snap(p, '8-proekt')
  await box.getByRole('button', { name: /^Крупно/ }).first().click()
  await p.getByRole('button', { name: '✓ Отмечено, снять' }).click()
  await p.getByRole('button', { name: 'Отметить в «Продакшн»' }).waitFor()
  await snap(p, '8b-krupno')
  await p.locator('.viewer').getByRole('button', { name: 'Закрыть' }).click()
  await box.getByRole('button', { name: 'В «Продакшн» · 1 из 3' }).click()
  await box.getByText('№732').waitFor()
  await box.getByRole('button', { name: 'Вернуть' }).click()          // передумал — галочки на месте, ничего не ушло
  await box.getByText('№733').waitFor()
  await p.waitForTimeout(5500)
  assert.ok(!rv().includes('approved'), rv())
  await box.getByRole('button', { name: 'В «Продакшн» · 1 из 3' }).click()
  await box.getByRole('button', { name: 'Потом' }).click()            // 732 отложен
  await box.getByText('№731').waitFor()
  await box.getByRole('button', { name: 'В «Продакшн» · 2 из 3' }).click()
  await box.getByText('Отложено проектов: 1').waitFor()
  await snap(p, '8c-itog')
  await box.locator('footer').getByRole('button', { name: 'Закрыть' }).click()
  await box.waitFor({ state: 'detached' })
  await card.getByRole('button', { name: 'Разобрать по проектам · 1' }).waitFor()
  await card.getByText('Что ушло за неделю: 3').waitFor({ timeout: 20000 })
  assert.equal(rv(), 'стена 0.png=approved,стена 1.png=approved,стена 2.png=rejected,стена 3.png=pending,стена 4.png=pending,стена 5.png=rejected,стена 6.png=approved,стена 7.png=rejected')
  await card.getByText('Что ушло за неделю: 3').click()
  await p.waitForTimeout(500); await p.screenshot({ path: `${shots}/bp-8d-ushlo.png`, fullPage: true })
  await p.locator('.pbgrid').getByRole('button', { name: /Вернуть/ }).first().click()
  await card.getByText('Что ушло за неделю: 2').waitFor()
  // одной кнопкой — всё отмеченное, вторым нажатием
  await card.getByRole('button', { name: /Отправить все сразу · 1/ }).click()
  await card.getByRole('button', { name: /Точно отправить 1/ }).click()
  await p.getByText('Всё разобрано.').waitFor({ timeout: 20000 })
  assert.ok(rv().includes('стена 3.png=approved'))

  // Компьютер: тот же экран на всю ширину
  const w = await open(b, { width: 1440, height: 900 })
  await w.waitForTimeout(600); await snap(w, '9-pc')
  await w.locator('.qhome .qrow').first().click(); await w.waitForTimeout(700); await snap(w, '10-pc-odna')
  assert.equal(await p.evaluate(() => document.documentElement.scrollWidth > innerWidth), false)
  assert.deepEqual([...p.errs, ...w.errs], [])
  await b.close()
  console.log('E2E OK')
})().catch(e => { console.error(e); process.exit(1) })

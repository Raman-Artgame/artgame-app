// Сквозной тест «Смены и расходы»: API на тестовой базе + vite preview.
// Запуск: см. app/README.md (API — e2e/fake_api.py, Диск подменён). Подпись Telegram делается тестовым токеном 123:test-token.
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

async function page(b, id, name, android) {
  const ctx = await b.newContext({ viewport: { width: 390, height: 780 }, ...(android ? { permissions: ['camera'],
    userAgent: 'Mozilla/5.0 (Linux; Android 14; SM-A546B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Mobile Safari/537.36 Telegram-Android/11.4.2' } : {}) })
  const p = await ctx.newPage()
  const d = sign(id)
  await p.addInitScript(([d, name]) => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: name } }, ready() {} } } }, [d, name])
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  p.on('dialog', dl => dl.accept('Нет чека'))
  // HEAD 18.12: видео смены уходит прямо в Google (ссылка загрузки от сервера) — здесь Google подменён
  let up = 0
  await p.route('https://upload.example/**', r => r.fulfill({ json: { id: 'drvBIGV' + String(++up).padStart(6, '0') } }))
  await p.goto('http://127.0.0.1:4173/')
  return { p, ctx }
}

async function tab(p, name) {
  const nav = p.locator('nav')
  const btn = nav.getByRole('button', { name, exact: true })
  if (await btn.waitFor({ timeout: 3000 }).then(() => true, () => false)) return nav.getByRole('button', { name, exact: true }).click()
  await nav.locator('button').last().click()   // «Ещё»
  await p.locator('.sheetbox').getByRole('button', { name, exact: true }).click()
}

;(async () => {
  const b = await chromium.launch({ args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream'] })   // камера для Android-проверки
  await call(1000, '/register', { full_name: 'HEAD' })
  const lead = await call(3000, '/register', { full_name: 'Главный' })
  await call(1000, `/people/${lead.id}`, { role_code: 'lead_artist', zones: ['mural'] })

  // 1. Художник регистрируется сам и ждёт роли
  const { p: a, ctx } = await page(b, 2000, 'Дана')
  // первый вход — анкета «Мои данные» (HEAD 09.11)
  const an = a.locator('.card.profile')
  await an.getByRole('button', { name: 'Сохранить' }).waitFor()
  await an.locator('input').nth(0).fill('Дана'); await an.locator('input').nth(1).fill('Ахметова')   // 28.11: сначала Имя
  await an.locator('input[type=date]').fill('2000-05-01')
  await an.locator('input[inputmode=tel]').first().fill('+7 701 000 00 01')
  await an.getByRole('button', { name: 'Астана' }).click()
  await a.screenshot({ path: `${shots}/00-registr.png` })
  await an.getByRole('button', { name: 'Сохранить' }).click()
  await a.getByText('Заявка у HEAD').waitFor()
  await a.screenshot({ path: `${shots}/00-zayavka.png` })
  // HEAD назначает роль и зону на вкладке «Команда»
  const { p: h } = await page(b, 1000, 'HEAD')
  await tab(h, 'Команда')
  const row = h.locator('.person', { hasText: 'Дана' })
  await row.getByText('ждёт роли').first().waitFor()
  // HEAD 08.12: карточка на весь экран, роль — в «Настройках HEAD» внизу
  if (!(await row.locator('select').count())) {
    if (!(await h.locator('.tmcard').count())) { await h.locator('.prow', { hasText: 'Дана' }).first().click(); await h.locator('.tmcard').waitFor() }
    if (!(await h.locator('.tmcard select').count())) await h.locator('.tmset .tmhead').click()
  }
  await h.locator('.person', { hasText: 'Дана' }).last().locator('select').first().selectOption('artist')
  // зона роли ставится сама (08.11): «Роспись» уже включена, кликать не нужно
  await h.waitForFunction(() => [...document.querySelectorAll('.person')].find(r => r.textContent.includes('Дана'))
    ?.querySelector('.zones button:not(.ghost)')?.textContent === 'Роспись')
  await h.screenshot({ path: `${shots}/0-komanda.png` })
  await a.reload()

  // 2. Смена по шагам (HEAD 08.11): объект в работе, условия заполнил МОП → фото «до» → «Начать» → м², «что сделал», фото «после»
  const psql = q => execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -qc "${q}"`)
  psql("INSERT INTO objects (id, title, city, bitrix_stage, level, area_m2, address, geo, drive_folder) VALUES (731, 'Кафе e2e', 'Астана', 'UC_AV00QK', 'medium', 60, 'Мангилик Ел 1', '51.09;71.41', 'deal-731') ON CONFLICT (id) DO UPDATE SET bitrix_stage='UC_AV00QK', level='medium', geo='51.09;71.41', drive_folder='deal-731'")
  psql("INSERT INTO object_crew (object_id, person_id) SELECT 731, id FROM people ON CONFLICT DO NOTHING")   // все — в команде объекта (HEAD 01.12)
  psql(`INSERT INTO deal_calc (deal_id, data) VALUES (731, '{\\"in\\": {\\"service\\": \\"mural\\", \\"level\\": \\"medium\\", \\"extras\\": [\\"height\\"], \\"surface\\": true}}') ON CONFLICT DO NOTHING`)
  await a.reload()
  await a.getByRole('button', { name: 'Начать смену' }).waitFor()
  await a.locator('.promo').getByText('Средний').waitFor()
  assert.ok(await a.getByRole('button', { name: 'Начать смену' }).isDisabled())   // без фото «до» не начать
  // HEAD 17.11: «у Лизы Самсунг, не может сфоткать, только фото добавить» — на Android «Камера» открывает свою камеру в приложении
  {
    const { p: an, ctx: actx } = await page(b, 2000, 'Дана', true)
    await an.getByRole('button', { name: 'Начать смену' }).waitFor()
    await an.locator('.snapbtns button.btnlike', { hasText: 'Камера' }).first().click()
    const sh = an.locator('.shooter')
    await sh.locator('video').waitFor()
    await an.waitForFunction(() => document.querySelector('.shooter video')?.videoWidth > 0)
    await sh.getByRole('button', { name: 'Снять' }).and(an.locator(':enabled')).waitFor()
    await an.screenshot({ path: `${shots}/1-android-kamera.png` })
    await sh.getByRole('button', { name: 'Снять' }).click()
    await an.locator('.snap img').waitFor()
    assert.equal(await an.locator('.shooter').count(), 0)
    assert.ok(await an.locator('.snap img').count() === 1, 'снимок камерой встал в «до»')   // начать — ещё и с видео (HEAD 03.12)
    await an.screenshot({ path: `${shots}/1-android-snyato.png` })
    await actx.close()
  }
  // HEAD 03.12 «фото стены до не должно быть просто близко сфотканной стенкой»: Claude смотрит снимок — крупный план → «Переснять».
  // В тестовом API ключа Claude нет — ответ подставляем: первый снимок «вблизи», второй — общий план.
  let frames = 0
  await a.route('**/api/shifts/frame-check', r => r.fulfill({ json: frames++ ? { wide: true, checked: true } : { wide: false, checked: true, hint: 'Отойди на 3 шага: видна только часть рисунка' } }))
  await a.locator('.wallshot .snapbtns input[type=file]').last().setInputFiles(__dirname + '/chek.png')
  await a.locator('.closebox').waitFor()
  await a.locator('.closebox').scrollIntoViewIfNeeded()
  await a.screenshot({ path: `${shots}/1-blizko.png` })
  await a.locator('.closebox').getByRole('button', { name: 'Переснять' }).click()
  await a.locator('.wallshot .snapbtns input[type=file]').last().setInputFiles(__dirname + '/chek.png')
  await a.locator('.okline').waitFor()
  await a.locator('.snap img').waitFor()
  // HEAD 03.12: в начале смены — коротко план работ (без него не начать); видео «до» — по желанию, «после» — обязательно, от 8 с
  assert.ok(await a.getByRole('button', { name: 'Начать смену' }).isDisabled(), 'без плана смену не начать')
  await a.locator('.planin').fill('Фон левой стены и перенос эскиза')
  assert.ok(await a.getByRole('button', { name: 'Начать смену' }).isEnabled(), 'план есть, видео «до» по желанию — можно начать')
  await a.locator('.vtips').first().waitFor()
  await a.getByRole('button', { name: /Снять видео «до»/ }).first().click()
  await a.waitForFunction(() => document.querySelector('.vrec video')?.videoWidth > 0)
  await a.screenshot({ path: `${shots}/1-video-kamera.png` })
  await a.locator('.vrec').getByRole('button', { name: 'Записать' }).click()
  await a.locator('.vrec-dot').waitFor()
  await a.waitForTimeout(3000)
  assert.ok(await a.locator('.vrec').getByRole('button', { name: 'Стоп' }).isDisabled(), 'раньше 8 с не остановить')
  await a.screenshot({ path: `${shots}/1-video-zapis.png` })
  await a.locator('.vrec').getByRole('button', { name: 'Стоп' }).and(a.locator(':enabled')).waitFor({ timeout: 10000 })
  await a.screenshot({ path: `${shots}/1-video-8s.png` })
  await a.locator('.vrec').getByRole('button', { name: 'Стоп' }).click()
  await a.locator('.vsnap.done video').waitFor({ timeout: 20000 })
  // HEAD 03.12 «работа может вестись сразу на нескольких стенах»: «+ Ещё стена» — своё фото «до»
  await a.getByRole('button', { name: /Ещё стена/ }).click()
  const w2 = a.locator('.wallshot').nth(1)
  await w2.locator('.wallhd').getByText('Стена 2').waitFor()
  assert.ok(await a.getByRole('button', { name: 'Начать смену' }).isDisabled(), 'стена 2 без фото — не начать')
  await w2.locator('.snapbtns input[type=file]').last().setInputFiles(__dirname + '/chek.png')
  await w2.locator('.okline').waitFor()
  assert.equal(await w2.getByText('Не могу снять видео').count(), 0, 'видео «до» по желанию — без «Не могу снять»')
  // HEAD 04.12: «фотографий можно делать и загружать до 10 шт» — ещё фото «до»: из 12 выбранных берётся 10
  await a.locator('.snapbtns').last().locator('input[type=file]').last().setInputFiles(Array(12).fill(__dirname + '/chek.png'))
  await a.getByText('выбрано 10 из 10').waitFor()
  await a.getByText('Взял первые 10 фото').waitFor()
  assert.equal(await a.locator('.pics img').count(), 10)
  await a.locator('.pics').last().scrollIntoViewIfNeeded()
  await a.screenshot({ path: `${shots}/1-foto-10.png` })
  for (let i = 0; i < 8; i++) await a.locator('.pics span button').first().click()
  await a.getByText('выбрано 2 из 10').waitFor()
  await a.screenshot({ path: `${shots}/1-smena.png`, fullPage: true })
  await a.getByRole('button', { name: 'Начать смену' }).click()
  await a.getByText('Смена идёт').waitFor()
  for (let i = 0; ; i++) {   // видео «до» ушло очередью следом за «Начать»
    const n = +execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -tAc "SELECT count(*) FROM shift_videos v JOIN files f ON f.id=v.file_id WHERE v.tag='before' AND f.mime LIKE 'video/%'"`).toString().trim()
    const w = +execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -tAc "SELECT count(*) FROM shift_photos WHERE tag='before'"`).toString().trim()
    if (n === 1 && w === 3) break   // стена 2 «до» + 2 доп. фото «до»
    if (i > 40) throw new Error('видео «до» не дошло')
    await a.waitForTimeout(250)
  }
  const plan = execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -tAc "SELECT plan FROM shifts ORDER BY id DESC LIMIT 1"`).toString().trim()
  assert.equal(plan, 'Фон левой стены и перенос эскиза')
  // роспись (HEAD 01.12): м² — у этапа «Заливка», «Сделано» = сумма по этапам
  await a.locator('.tzsliders input[type=range]').nth(1).fill('50')
  await a.locator('.tzsliders .tzm2 input').first().fill('12,5')
  await a.locator('textarea').fill('Загрунтовал стену и перенёс эскиз')
  // HEAD 16.11: в конце смены — несколько фото сразу из галереи, и есть кнопка «Камера»
  await a.locator('label.btnlike', { hasText: 'Камера' }).first().waitFor()
  await a.locator('.snapbtns input[type=file]').last().setInputFiles([__dirname + '/chek.png', __dirname + '/chek.png', __dirname + '/chek.png'])
  await a.locator('.pics img').nth(2).waitFor()
  // «после» по каждой стене, что была утром: фото общим планом (стена 2 — со своим «до» на заднем плане)
  assert.equal(await a.locator('.wallshot').count(), 2)
  for (const i of [0, 1]) {
    await a.locator('.wallshot').nth(i).locator('.snapbtns input[type=file]').last().setInputFiles(__dirname + '/chek.png')
    await a.locator('.wallshot').nth(i).locator('.okline').waitFor()
  }
  // HEAD 12.12: одно видео «после» на смену — у первой стены, у второй своего видео нет
  assert.equal(await a.locator('.wallshot').nth(1).locator('.vsnap').count(), 0, 'стена 2 — без своего видео')
  await a.locator('.wallshot').first().getByText('Одно видео «после» на смену — пройди по всем стенам').waitFor()
  // Грузков 03.12: за смену можно закрыть несколько этапов
  const sp = a.locator('.stagepick')
  await sp.getByRole('button', { name: 'Грунт' }).click(); await sp.getByRole('button', { name: 'Перенос эскиза' }).click()
  await sp.getByRole('button', { name: 'Лак' }).click(); await sp.getByRole('button', { name: /Лак/ }).click()   // повторно — снимает
  if (await sp.locator('button.on').count() !== 2) throw new Error('этапы: должно быть выбрано 2')
  // видео «после»: камера не работает — «Не могу снять видео» с причиной (смена уйдёт, в «Проверке» ⚠)
  assert.ok(await a.getByRole('button', { name: 'Закончить и отправить на проверку' }).isDisabled(), 'без видео «после» не закончить')
  const w1a = a.locator('.wallshot').first()
  await w1a.getByText('Не могу снять видео').click()
  // HEAD 12.12 (Куанышбек: «Забыл»): «забыл» не принимается — сними или «Дошлю сегодня»
  await w1a.locator('.vwhy input').fill('забыл снять')
  await w1a.locator('.vwhy').getByRole('button', { name: 'Ок' }).click()
  await w1a.getByText('«Забыл» — не причина').waitFor()
  assert.equal(await w1a.locator('.vsnap.skip').count(), 0)
  await a.screenshot({ path: `${shots}/1-zabyl-ne-prichina.png`, fullPage: true })
  await w1a.locator('.vwhy input').fill('сел телефон')
  await w1a.locator('.vwhy').getByRole('button', { name: 'Ок' }).click()
  await w1a.locator('.vsnap.skip').waitFor()
  await a.screenshot({ path: `${shots}/1-smena-idet.png`, fullPage: true })
  await a.getByRole('button', { name: 'Закончить и отправить на проверку' }).click()
  await a.getByText('Смена закончена').waitFor()
  const stg = execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -tAc "SELECT stage FROM shifts WHERE status='submitted' ORDER BY id DESC LIMIT 1"`).toString().trim()
  if (stg !== 'prep,transfer') throw new Error('этапы смены в базе: ' + stg)
  for (let i = 0; i < 40; i++) {   // доп. фото ушли очередью после «Закончить»
    const n = +execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -tAc "SELECT count(*) FROM shift_photos"`).toString().trim()
    if (n >= 7) break   // 2 доп. «до» + 3 доп. «после» + стена 2 «до» и «после»
    if (i === 39) throw new Error('доп. фото смены не дошли: ' + n)
    await a.waitForTimeout(250)
  }

  // 3. Расход без сети → очередь → сеть вернулась → ушёл
  await a.getByRole('button', { name: 'Расход' }).click()
  await a.locator('input[inputmode=numeric]').fill('15000')
  // HEAD 24.11: без чека и без «на что потрачено» кнопка не нажимается
  assert.ok(await a.getByRole('button', { name: 'Отправить расход' }).isDisabled())
  await a.getByText('Чтобы отправить, нужны: на что потрачено, чек.').waitFor()
  await a.screenshot({ path: `${shots}/rashod-bez-cheka.png`, fullPage: true })
  await a.getByPlaceholder(/Например: краска/).fill('краска белая, 2 ведра')
  await a.locator('.receipt input').first().setInputFiles(__dirname + '/chek.png')   // из галереи (HEAD 10.11)
  await a.locator('.receipt img').waitFor()
  await a.screenshot({ path: `${shots}/rashod-chek.png`, fullPage: true })
  await ctx.setOffline(true)
  await a.getByRole('button', { name: 'Отправить расход' }).click()
  await a.locator('.toast', { hasText: 'Сохранено на телефоне' }).waitFor()
  await ctx.setOffline(false)
  await a.evaluate(() => window.dispatchEvent(new Event('online')))
  await a.waitForTimeout(800)
  await tab(a, 'Кабинет')
  await a.screenshot({ path: `${shots}/2-moi.png` })
  await a.getByText(/15\s000 ₸/).waitFor()
  await a.screenshot({ path: `${shots}/2-moi.png` })

  // 4. HEAD 11.11: Главный художник (куратор) оценивает — 5★ смене, «есть вопрос» расходу; утверждает HEAD
  const { p: l } = await page(b, 3000, 'Главный')
  await tab(l, 'Проверка')
  await l.getByText('Дана').first().waitFor()
  assert.strictEqual(await l.getByRole('button', { name: '✓', exact: true }).count(), 0, 'куратор не утверждает')
  await l.locator('.starpick').first().getByRole('button', { name: '5 из 5' }).click()
  // HEAD 09.12: 5★ от куратора — только с объяснением «за что»
  assert.ok(await l.locator('.ratebox').first().getByRole('button', { name: 'Оценить' }).isDisabled(), '5★ без комментария не отправить')
  assert.match(await l.locator('.ratebox textarea').first().getAttribute('placeholder'), /за что 5★/)
  await l.locator('.ratebox textarea').first().fill('Чисто, по эскизу')
  await l.screenshot({ path: `${shots}/3-proverka.png`, fullPage: true })
  // HEAD 18.11: фото отчёта листаются — до, после и доп. фото одной смены, «1 из 9 (с фото стены 2 и доп. «до»)», стрелки и клавиши
  const srow = l.locator('.row', { hasText: 'Загрунтовал стену' }).first()
  await srow.locator('a[href*="/api/files/"] img').first().click()
  const vw = l.locator('.lightbox.viewer')
  await vw.locator('.vcount', { hasText: '1 из 9' }).waitFor()
  await vw.locator('.vbox img').waitFor()
  await l.screenshot({ path: `${shots}/3-listat-1.png` })
  await vw.getByRole('button', { name: 'Дальше' }).click()
  await vw.locator('.vcount', { hasText: '2 из 9' }).waitFor()
  await l.keyboard.press('ArrowLeft'); await l.keyboard.press('ArrowLeft')
  await vw.locator('.vcount', { hasText: '9 из 9' }).waitFor()
  await l.screenshot({ path: `${shots}/3-listat-4.png` })
  // свайп пальцем влево — следующее фото (4 → 1)
  await l.evaluate(() => {
    const el = document.querySelector('.lightbox.viewer')
    const t = x => new Touch({ identifier: 1, target: el, clientX: x, clientY: 400 })
    el.dispatchEvent(new TouchEvent('touchstart', { bubbles: true, touches: [t(300)], changedTouches: [t(300)] }))
    el.dispatchEvent(new TouchEvent('touchend', { bubbles: true, touches: [], changedTouches: [t(120)] }))
  })
  await vw.locator('.vcount', { hasText: '1 из 9' }).waitFor()
  await vw.getByRole('button', { name: 'Закрыть' }).click()
  assert.equal(await vw.count(), 0)
  await l.locator('.ratebox').first().getByRole('button', { name: 'Оценить' }).click()
  await l.getByText('Всё оценено').waitFor()
  await l.getByRole('button', { name: '⚠ Есть вопрос' }).click()
  await l.locator('.ratebox textarea').fill('Нет чека')
  await l.getByRole('button', { name: 'Оценить' }).click()
  await l.getByText('Всё проверено').waitFor()
  const { p: hd } = await page(b, 1000, 'HEAD')
  await tab(hd, 'Проверка')
  await hd.getByText('Оценил куратор · 1').first().waitFor()
  await hd.locator('.curmark', { hasText: 'Чисто, по эскизу' }).waitFor()
  await hd.screenshot({ path: `${shots}/3-proverka-head.png`, fullPage: true })
  await hd.getByRole('button', { name: /Утвердить все с оценкой 4–5★/ }).click()
  await hd.getByText('Всё проверено').first().waitFor()
  await hd.getByRole('button', { name: '✕' }).first().click()   // расход: отказ с причиной (диалог — «Нет чека»)
  await hd.getByText('Всё проверено').nth(1).waitFor()

  // 4б. Обращение: «не внёс вовремя» — смена за прошлый день; куратор оценивает, HEAD утверждает
  await a.reload()
  await tab(a, 'Кабинет')
  await a.getByRole('button', { name: 'Не внёс вовремя' }).click()
  const yd = new Date(Date.now() - 864e5 * 2 + 5 * 36e5).toISOString().slice(0, 10)
  await a.locator('.fixbox input[type=date]').fill(yd)
  await a.locator('.fixbox textarea').first().fill('Грунт под фон')
  await a.locator('.fixbox textarea').last().fill('Не было связи на объекте')
  // HEAD 22.11: к забытой смене — несколько фото
  await a.locator('.fixbox .snapbtns input[type=file]').last().setInputFiles([__dirname + '/chek.png', __dirname + '/chek.png', __dirname + '/chek.png'])
  await a.locator('.fixbox .pics img').nth(2).waitFor()
  await a.screenshot({ path: `${shots}/6-obrashchenie.png`, fullPage: true })
  await a.locator('.fixbox').getByRole('button', { name: 'Отправить' }).click()
  await a.getByText('Обращение ушло').first().waitFor()
  await l.reload(); await tab(l, 'Проверка')
  await l.getByText('Не внёс смену').waitFor()
  await l.locator('.pics img').nth(2).waitFor()
  await l.screenshot({ path: `${shots}/6-obrashchenie-foto.png`, fullPage: true })
  await l.locator('.starpick').first().getByRole('button', { name: '4 из 5' }).click()
  await l.getByRole('button', { name: 'Оценить' }).click()
  await l.getByText('Не внёс смену').waitFor({ state: 'detached' })
  await hd.reload(); await tab(hd, 'Проверка')
  await hd.getByText('Обращения на правку').waitFor()
  await hd.screenshot({ path: `${shots}/6-obrashchenie-head.png`, fullPage: true })
  await hd.locator('.card', { hasText: 'Обращения на правку' }).getByRole('button', { name: '✓' }).click()
  await hd.getByText('Обращения на правку').waitFor({ state: 'detached' })

  // 5. «Проекты» = бывшие «Объекты» (HEAD 08.11): карточка проекта, фото с объекта и файл дизайна (большой файл — прямо в Google, здесь подменён)
  await call(1000, `/people/${(await call(1000, '/people')).find(x => x.full_name === 'Дана Ахметова').id}`, { zones: ['mural', 'design'] })
  psql("INSERT INTO objects (id, title, city, bitrix_stage) VALUES (1700, 'ШКОЛА', 'Шымкент', 'UC_AV00QK') ON CONFLICT (id) DO NOTHING")
  await a.reload()
  await a.route('https://upload.example/**', r => r.fulfill({ contentType: 'application/json', body: JSON.stringify({ id: 'drvBIG00000001' }) }))
  await tab(a, 'Проекты')
  await a.locator('.pcard', { hasText: 'Школа' }).waitFor()
  await a.screenshot({ path: `${shots}/4-proekty.png`, fullPage: true })
  await a.locator('.pcard', { hasText: 'Школа' }).click()
  await a.locator('.phero').waitFor()
  await a.locator('.dzbox').getByText(/Загрузить эскиз/).waitFor()   // эскизы — в блоке «Дизайн» (HEAD 14.11)
  await a.locator('.dzbox label.photo input[type=file]').setInputFiles({ name: 'Эскиз.psd', mimeType: 'image/vnd.adobe.photoshop', buffer: Buffer.from('PSD-DATA') })
  await a.getByText('Эскиз.psd').waitFor()
  await a.locator('.segf').getByRole('button', { name: 'Фото' }).click()
  await a.locator('label.btnlike', { hasText: 'Из галереи' }).locator('input[type=file]').setInputFiles([__dirname + '/chek.png', __dirname + '/chek.png'])
  await a.locator('.grid img').nth(1).waitFor()
  await a.screenshot({ path: `${shots}/5-kartochka-proekta.png`, fullPage: true })

  const my = await call(2000, '/my')
  assert.deepStrictEqual(my.shifts.map(s => s.status), ['approved', 'approved'])
  assert.deepStrictEqual(my.shifts.map(s => s.cur_stars), [5, 4])
  assert.ok(my.shifts[1].appeal_id && my.shifts[1].backfill)
  assert.deepStrictEqual(my.expenses.map(e => [e.status, e.reason]), [['rejected', 'Нет чека']])
  assert.strictEqual(Number(my.shifts[0].area_m2), 12.5)
  assert.ok(my.shifts[0].photo_before && my.shifts[0].photo_after && my.shifts[0].work_done)
  assert.strictEqual(my.shifts[0].complexity, 'medium')   // из сделки, не с телефона
  assert.ok(my.shifts[0].at_height && my.shifts[0].hard_surface)
  assert.match(my.expenses[0].receipt_url, /^\/api\/files\/\d+\/content\?exp=/)
  // 30.11: отклонённая трата — «Прикрепить чек и отправить снова» (PDF квитанции Kaspi тоже можно) → снова на проверке
  await a.reload(); await tab(a, 'Кабинет')
  await a.getByRole('button', { name: '🧾 Прикрепить чек и отправить снова' }).click()
  await a.locator('.receipt.need input[type=file]').setInputFiles({ name: 'kaspi.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4\n%kaspi\n') })
  await a.locator('.receipt.need .rok', { hasText: 'kaspi.pdf' }).waitFor()
  await a.locator('.receipt.need input[placeholder^="Пояснение"]').fill('квитанция Kaspi')
  await a.screenshot({ path: `${shots}/7-chek-snova.png`, fullPage: true })
  await a.getByRole('button', { name: 'Отправить снова' }).click()
  await a.getByText('прикреплён — снова на проверке').first().waitFor()
  const again = (await call(2000, '/my')).expenses[0]
  assert.strictEqual(again.status, 'submitted'); assert.strictEqual(again.reason, null)
  console.log('E2E OK')
  await b.close()
})().catch(e => { console.error(e); process.exit(1) })

// Игра, этап 1 (HEAD 10.12): вкладка «Игра» только у HEAD и у того, кому он открыл; опыт за принятые смены; экран по правкам
// дизайнера — только ранг (без лиги и «LV»), полоса опыта приклеена к нижнему блоку, всё по сетке 16 px; магазин — вещи героя,
// инвентарь — купленное. API — e2e/fake_api.py.
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const assert = require('assert')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const sql = q => execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -qAtc "${q}"`).toString().trim()
const shots = process.env.SHOTS || '/var/tmp'
const uid = () => require('crypto').randomUUID()

;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'Раман Холопов' })
  await call(1000, '/_e2e/consts', { 'pay.artist.shift': 15000, 'pay.artist.hour': 1500, 'pay.chief.shift': 20000, 'shift.hours': 10,
    'game.xp.shift5': 100, 'game.xp.shift4': 80, 'game.xp.shift3': 60, 'game.xp.test': 2, 'game.rank.writer': 150, 'game.rank.master': 10000,
    'game.bal.per100xp': 50, 'game.shop.hat': 40, 'game.shop.top': 80, 'game.shop.bot': 60, 'game.shop.shoe': 60, 'game.shop.acc': 30 })
  sql(`INSERT INTO objects (id, title, city, bitrix_stage) VALUES (731, 'Кафе', 'Астана', 'UC_AV00QK') ON CONFLICT DO NOTHING`)
  const ids = {}
  for (const [tg, name, role] of [[2000, 'Игрок Тестовый', 'artist'], [2100, 'Без Доступа', 'artist'], [3000, 'Главный Тестовый', 'lead_artist']]) {
    ids[tg] = (await call(tg, '/register', { full_name: name })).id
    await call(1000, `/people/${ids[tg]}`, { role_code: role, zones: ['mural'] })
  }
  await call(1000, `/people/${ids[2000]}`, { game: true })
  for (const stars of [5, 4]) {
    const s = await call(2000, '/shifts', { client_uid: uid(), object_id: 731, zone_code: 'mural', started_at: `2026-12-0${stars}T09:00:00+05:00`, ended_at: `2026-12-0${stars}T19:00:00+05:00` })
    await call(3000, `/shift/${s.id}/rate`, { stars, note: 'ровный контур, чисто сдал' })
    await call(1000, `/shift/${s.id}/review`, { approve: true })
  }
  const open = async tg => {
    const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 })
    const d = sign(tg)
    await ctx.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
    await ctx.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
    await ctx.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
    const p = await ctx.newPage()
    p.on('pageerror', e => { throw e })
    await p.goto('http://127.0.0.1:4173/')
    await p.locator('nav').first().waitFor()
    return p
  }
  const fits = async (p, what) => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), `${what}: ничего не уезжает вбок`)

  // 1) у сотрудника без доступа вкладки нет
  let p = await open(2100)
  assert.strictEqual(await p.locator('nav').getByRole('button', { name: 'Игра' }).count(), 0, 'без доступа вкладки «Игра» нет')
  await p.context().close()

  // 2) у того, кому HEAD открыл: герой, ранг по опыту, сетка
  p = await open(2000)
  await p.locator('nav').getByRole('button', { name: 'Игра' }).click()
  await p.locator('.gmhero svg').waitFor()
  assert.ok(/Райтер/.test(await p.locator('.gmbar').innerText()), 'ранг по опыту: 180 → Райтер')
  assert.ok(/180 \/ 10 000 XP/.test(await p.locator('.gmbar').innerText()), 'полоса опыта')
  assert.strictEqual(await p.locator('.gm').getByText(/LV|Лига/).count(), 0, 'нет «LV» и лиги')
  const box = async s => p.locator(s).boundingBox()
  const [cur, lv, menu, top] = [await box('.gmcur'), await box('.gmlv'), await box('.gmmenu'), await box('.gmtop')]
  for (const [n, r] of [['валюты', cur], ['ранг и опыт', lv], ['нижний блок', menu], ['шапка', top]]) {
    assert.ok(Math.abs(r.x - 16) < 1 && Math.abs(r.x + r.width - 374) < 1, `${n}: по сетке 16 px от краёв (${r.x}–${r.x + r.width})`)
  }
  assert.ok(menu.y - (lv.y + lv.height) <= 12, 'полоса опыта приклеена к нижнему блоку')
  const hr = await box('.gmhero')
  assert.ok(hr.height > 380, `герой занимает всю область между валютами и опытом (${hr.height})`)
  await fits(p, 'герой')
  await p.screenshot({ path: `${shots}/igra-1-geroy.png` })

  // 3) задачи: за что опыт — из настоящих смен
  await p.locator('.gmmenu').getByRole('button', { name: 'Задачи' }).click()
  assert.ok(/× 1 = 100/.test(await p.locator('.gmrow', { hasText: 'Смена принята на 5★' }).innerText()), 'смена на 5★ посчитана')
  assert.strictEqual(await p.locator('.gmwarn').count(), 0, 'незаданные ключи видит только HEAD')
  await fits(p, 'задачи'); await p.screenshot({ path: `${shots}/igra-2-zadachi.png` })

  // 4) магазин: только вещи героя, 5 разделов; покупка → инвентарь → надеть
  await p.locator('.gmmenu').getByRole('button', { name: 'Магазин' }).click()
  assert.deepStrictEqual(await p.locator('.gmchips button').allInnerTexts(), ['Голова', 'Верх', 'Штаны', 'Ботинки', 'Аксессуары'])
  await p.locator('.gmit', { hasText: 'Кепка' }).getByRole('button').click()
  await p.locator('.gmit', { hasText: 'Кепка' }).getByRole('button', { name: 'В инвентаре' }).waitFor()
  assert.ok(/50/.test(await p.locator('.gmcur').first().innerText()), 'баллоны списаны: 90 − 40')
  await fits(p, 'магазин'); await p.screenshot({ path: `${shots}/igra-3-magazin.png` })
  await p.locator('.gmmenu').getByRole('button', { name: 'Инвентарь' }).click()
  assert.strictEqual(await p.locator('.gmgrid .gmit').count(), 2, 'в инвентаре базовый образ и купленная кепка')
  await p.locator('.gmit', { hasText: 'Кепка' }).click()
  await p.locator('.gmit.on', { hasText: 'Кепка' }).waitFor()
  await fits(p, 'инвентарь'); await p.screenshot({ path: `${shots}/igra-4-inventar.png` })
  await p.locator('.gmmenu').getByRole('button', { name: 'Герой' }).click()
  await p.locator('.gmhero svg').waitFor(); await p.waitForTimeout(300)
  await p.screenshot({ path: `${shots}/igra-5-geroy-v-kepke.png` })

  // 4а) «Мир» — Карта славы (HEAD 13.12): города с объектами, в городе — объекты, в объекте — кто работал
  sql(`INSERT INTO objects (id, title, city, bitrix_stage, status, done_on) VALUES (732, 'Школа', 'АЛМАТЫ', 'WON', 'done', '2026-11-20'), (733, 'Двор', 'Шымкент', 'WON', 'done', '2026-10-02'), (735, 'Офис', 'АЛМАТЫ', 'WON', 'done', '2026-09-12') ON CONFLICT DO NOTHING`)
  await p.locator('.gmmenu').getByRole('button', { name: 'Мир' }).click()
  await p.locator('.gmwc').first().waitFor()
  assert.strictEqual(await p.locator('.gmwc').count(), 3, 'на карте три города: Астана, Алматы, Шымкент')
  const mapBox = await box('.gmws'), mn = await box('.gmmenu')
  assert.ok(mapBox.width >= 389 && mapBox.height > 500, 'карта на весь экран игры')
  await fits(p, 'мир'); await p.screenshot({ path: `${shots}/igra-9-mir.png` })
  const vb0 = await p.locator('.gmws').getAttribute('viewBox')
  await p.getByRole('button', { name: 'Приблизить' }).click()
  assert.notStrictEqual(await p.locator('.gmws').getAttribute('viewBox'), vb0, 'карта приближается')
  await p.mouse.move(120, 300); await p.mouse.down(); await p.mouse.move(180, 340, { steps: 4 }); await p.mouse.up()
  await p.locator('.gmwit', { hasText: 'Астана' }).click()
  assert.ok(/в работе: 1 · твоих: 1/.test(await p.locator('.gmwhd').innerText()), 'карточка города: объект в работе, мой')
  await p.locator('.gmwo', { hasText: 'Кафе' }).getByRole('button').click()
  assert.ok(/Игрок Тестовый/.test(await p.locator('.gmwppl').innerText()) && /смен: 2/.test(await p.locator('.gmwppl').innerText()), 'в объекте видно, кто работал и сколько смен')
  const cardB = await box('.gmwcard')
  assert.ok(cardB.y + cardB.height <= mn.y + 1, 'карточка города не залезает на нижний блок')
  await fits(p, 'мир, город'); await p.screenshot({ path: `${shots}/igra-10-mir-gorod.png` })
  await p.locator('.gmwchip select').selectOption({ label: 'Алматы · 2' })
  assert.ok(/Сдано объектов: 2/.test(await p.locator('.gmwhd').innerText()), 'выбор города сверху: Алматы, название из Битрикса приведено к обычному')
  await p.setViewportSize({ width: 1600, height: 900 }); await p.waitForTimeout(3000)
  await p.getByRole('button', { name: 'Вся карта' }).click()
  await p.screenshot({ path: `${shots}/igra-11-mir-pk.png` })
  await p.locator('.gmwit', { hasText: 'Астана' }).click(); await p.locator('.gmwo', { hasText: 'Кафе' }).getByRole('button').click()
  const [pin, cd] = [await p.locator('.gmwc[data-city="Астана"]').boundingBox(), await box('.gmwcard')]
  assert.ok(pin.x > cd.x + cd.width || pin.y + pin.height < cd.y, 'ПК: карточка города не закрывает сам город')
  await p.screenshot({ path: `${shots}/igra-12-mir-pk-gorod.png` })
  await p.setViewportSize({ width: 390, height: 844 }); await p.waitForTimeout(600)

  // 4б) «Команда» (HEAD 22.12): рейтинг по опыту, первые трое на пьедестале, своё место сверху, герой крупно; баллонов других нет
  const crew = [['Кай Тестовый', 'support', 6, 'KAI', { hat: 'beanie' }], ['Ангелина Тестовая', 'lead_artist', 4, 'Geli', { acc: 'phones' }], ['Владимир Сайлаубаев', 'artist_pro', 3, 'Liko', { hat: 'capb', acc: 'drone' }],
    ['Индира Тестовая', 'artist', 1, null, {}], ['Ануар Тестовый', 'mop', 7, 'Deal', { hat: 'capb' }], ['Анна Тестовая', 'mop', 1, null, {}], ['Саппорт Новый', 'support', 0, null, {}]]
  crew.forEach(([n, role, k, nick, fit], i) => {
    sql(`INSERT INTO people (tg_id, full_name, role_code, status, game) VALUES (${5000 + i}, '${n}', '${role}', 'active', true)`)
    if (nick) sql(`INSERT INTO game_hero (person_id, nick, fit) SELECT id, '${nick}', '${JSON.stringify(fit).replace(/"/g, '\\"')}' FROM people WHERE tg_id=${5000 + i}`)
    if (k) sql(`INSERT INTO shifts (client_uid, person_id, object_id, zone_code, role_code, started_at, ended_at, checked_at, status, cur_stars) SELECT gen_random_uuid(), id, 731, 'mural', role_code, '2026-12-01T09:00+05'::timestamptz + g * interval '1 day', '2026-12-01T19:00+05'::timestamptz + g * interval '1 day', now(), 'approved', 5 FROM people, generate_series(1, ${k}) g WHERE tg_id=${5000 + i}`)
  })
  await p.locator('.gmmenu').getByRole('button', { name: 'Команда' }).click()
  await p.locator('.gmpod').waitFor()
  assert.deepStrictEqual((await p.locator('.gmp').allInnerTexts()).map(t => t.split('\n')[0]), ['1', '2', '3'], 'первые трое')
  assert.ok(/Кай Тестовый/.test(await p.locator('.gmp.p1').innerText()), 'первый — у кого больше опыта')
  assert.ok(/Ты на 4 месте/.test(await p.locator('.gmme').innerText()) && /До 3 места: 120 XP/.test(await p.locator('.gmme').innerText()), 'своё место сразу сверху')
  assert.ok(/Саппорт Новый/.test(await p.locator('.gmpr').last().innerText()) && /^—/.test(await p.locator('.gmpr').last().innerText()), 'без опыта — в конце, без места')
  assert.strictEqual(await p.locator('.gmpage .bal').count(), 0, 'баллонов других людей нет')
  assert.strictEqual(await p.locator('.gmpage').getByText('Ануар').count(), 0, 'продажи — не в рейтинге мастерской')
  await p.locator('.gmchips').getByRole('button', { name: 'Дилеры' }).click()
  assert.ok(/Ануар Тестовый/.test(await p.locator('.gmp.p1').innerText()) && await p.locator('.gmp').count() === 2, 'дилеры — своим списком')
  assert.ok(await p.evaluate(() => [...document.querySelectorAll('.gmp')].every(c => c.querySelector('svg').getBoundingClientRect().bottom <= c.querySelector('b').getBoundingClientRect().top + 1)), 'герой на пьедестале не залезает на имя')
  await fits(p, 'дилеры'); await p.screenshot({ path: `${shots}/igra-17-dilery.png` })
  await p.locator('.gmp.p1').click(); assert.ok(/Дилер/.test(await p.locator('.gmcard').innerText()), 'ранг продаж'); await p.getByRole('button', { name: 'К рейтингу' }).click()
  await p.locator('.gmchips').getByRole('button', { name: 'Мастерская' }).click()
  for (const w of [390, 360]) {
    await p.setViewportSize({ width: w, height: 844 }); await p.waitForTimeout(800); await fits(p, `команда ${w}`)
    assert.ok(await p.evaluate(() => [...document.querySelectorAll('.gmmenu button')].every(x => x.scrollWidth <= x.clientWidth + 1)), `ширина ${w}: шесть подписей нижнего блока помещаются`)
    await p.screenshot({ path: `${shots}/igra-13-komanda-${w}.png` })
  }
  await p.setViewportSize({ width: 390, height: 844 })
  await p.locator('.gmpr', { hasText: 'Индира' }).scrollIntoViewIfNeeded(); await p.screenshot({ path: `${shots}/igra-13-komanda-niz.png` })
  await p.locator('.gmp.p3').click(); await p.locator('.gmbig svg').waitFor(); await p.waitForTimeout(800)
  assert.ok(/Liko/.test(await p.locator('.gmcard').innerText()) && /Дрон/i.test(await p.locator('.gmone').innerText()), 'герой крупно: ник и что надето')
  const [bg, bc] = [await box('.gmbig svg'), await box('.gmcard')]
  assert.ok(bg.y + bg.height <= bc.y + 1, 'карточка не закрывает ноги героя')
  await fits(p, 'герой человека'); await p.screenshot({ path: `${shots}/igra-14-geroy-cheloveka.png` })
  await p.getByRole('button', { name: 'К рейтингу' }).click(); await p.locator('.gmpod').waitFor()
  await p.setViewportSize({ width: 1600, height: 900 }); await p.waitForTimeout(900); await p.screenshot({ path: `${shots}/igra-15-komanda-pk.png` })
  await p.locator('.gmp.p1').click(); await p.waitForTimeout(800); await p.screenshot({ path: `${shots}/igra-16-geroy-pk.png` })
  await p.context().close()
  sql(`UPDATE people SET game=false WHERE tg_id BETWEEN 5000 AND 5006`)

  // 5) HEAD: игра в «Ещё», свой герой, список незаданных ключей; галочка «Игра (тест)» в «Команде»
  p = await open(1000)
  await p.locator('nav').getByRole('button', { name: 'Ещё' }).click()
  await p.getByRole('button', { name: 'Игра' }).click()
  await p.locator('.gmhero svg').waitFor()
  await p.screenshot({ path: `${shots}/igra-6-head.png` })
  // 12.12: в Telegram экран ниже (шапка Telegram, полоса сообщения) — нижний блок игры целиком над меню приложения, без прокрутки
  for (const h of [844, 700, 600]) {
    await p.setViewportSize({ width: 390, height: h }); await p.waitForTimeout(900)
    const [m, lvb, nv] = [await p.locator('.gmmenu').boundingBox(), await p.locator('.gmlv').boundingBox(), await p.locator('nav').last().boundingBox()]
    assert.ok(m.y + m.height <= nv.y + 1, `высота ${h}: нижний блок игры над меню приложения (${m.y + m.height} ≤ ${nv.y})`)
    assert.ok(lvb.y > 0 && m.y - (lvb.y + lvb.height) <= 12, `высота ${h}: полоса опыта видна и приклеена к нижнему блоку`)
    await p.screenshot({ path: `${shots}/igra-7-head-${h}.png` })
  }
  // 13.12 (HEAD: «на компьютере сыро, нет рук, аватар закрыт»): на ПК меню приложения слева — блок игры внизу экрана, шапку не закрывает; руки нарисованы
  for (const [w, h] of [[1600, 900], [1280, 720]]) {
    await p.setViewportSize({ width: w, height: h }); await p.waitForTimeout(900)
    const [m, av, hr] = [await p.locator('.gmmenu').boundingBox(), await p.locator('.gmav').boundingBox(), await p.locator('.gmhero').boundingBox()]
    assert.ok(m.y > av.y + av.height + 200 && m.y + m.height <= h + 1, `ПК ${w}×${h}: нижний блок внизу экрана, аватар открыт (${m.y})`)
    assert.ok(hr.height >= 260, `ПК ${w}×${h}: герой крупно (${hr.height})`)
    await p.screenshot({ path: `${shots}/igra-8-pk-${w}.png` })
  }
  assert.ok(await p.evaluate(() => !!document.getElementById('phd') && !!document.querySelector('.gmhero use[href="#phd"]')), 'у героя есть руки (форма кисти в общих заготовках)')
  await p.setViewportSize({ width: 390, height: 844 })
  await p.locator('.gmmenu').getByRole('button', { name: 'Задачи' }).click()
  assert.ok(/game\.xp\.deal/.test(await p.locator('.gmwarn').innerText()), 'HEAD видит, каких ключей нет в «Значениях»')
  await p.context().close()
  assert.strictEqual(sql(`SELECT count(*) FROM people WHERE game`), '1', 'доступ открыт одному человеку')
  await b.close()
  console.log('igra: ok')
})().catch(e => { console.error(e); process.exit(1) })

// «Диалог с HEAD» (HEAD 09.11): сотрудник пишет во вкладке «HEAD», HEAD видит в «Пульте» и «Сообщениях», отвечает и пишет всем.
// Ширина iPhone 375: слова не рвутся, панель у нижнего края. Скриншоты — в SHOTS.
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

async function open(b, id) {
  const ctx = await b.newContext({ viewport: { width: 375, height: 740 }, deviceScaleFactor: 2, permissions: ['clipboard-read', 'clipboard-write'] })
  const pg = await ctx.newPage()
  const d = sign(id)
  await pg.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await pg.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await pg.goto('http://127.0.0.1:4173/')
  await pg.locator('nav').waitFor()
  return pg
}

;(async () => {
  await call(1000, '/register', { full_name: 'Раман Холопов' })
  const people = [[7801, 'Ангелина Ким', 'lead_artist', ['mural']], [7802, 'Данияр Сапаров', 'artist', ['mural']], [7803, 'Малика Ахметова', 'lead_designer', ['design']],
    [7900, 'Алина Сергеева', 'head', []]]
  for (const [tg, name, role, zones] of people) {
    const p = await call(tg, '/register', { full_name: name })
    await call(1000, `/people/${p.id}`, { role_code: role, zones })
  }
  const b = await chromium.launch()
  // сотрудник: «Чат» — сверху «HEAD», ниже личные; вопрос руководству и личное коллеге
  const art = await open(b, 7802)
  await art.locator('nav button', { hasText: 'Чат' }).click()
  await art.locator('.dmhq').waitFor()
  // HEAD 28.11: люди без переписки — в свёрнутых группах по ролям; раскрыли группу — видно людей
  await art.locator('.dmfoldh').first().waitFor()
  assert.strictEqual(await art.locator('.dmgroups .dmrow').count(), 0, 'группы свёрнуты')
  await art.locator('.dmfoldh', { hasText: 'HEAD' }).click()
  await art.locator('.dmgroups .dmrow').first().waitFor()
  await art.screenshot({ path: `${shots}/chat-worker-list.png` })
  await art.locator('.dmhq').click()
  await art.getByText('Увидит руководство (все HEAD)').waitFor()
  await art.locator('.dm textarea').fill('На объекте УЙДОМДОНЕР закончилась белая краска. Докупить самому?')
  await art.getByRole('button', { name: 'Отправить' }).click()
  await art.locator('.dmb.me').waitFor()
  await art.getByRole('button', { name: '‹ Все чаты' }).click()
  await art.locator('.dmsearch').fill('Анг')
  await art.locator('.dmrow:not(.dmhq)', { hasText: 'Ангелина Ким' }).click()
  await art.getByText('Увидит только Ангелина Ким').waitFor()
  await art.locator('.dm textarea').fill('Ангелина, во сколько завтра выезд?')
  await art.getByRole('button', { name: 'Отправить' }).click()
  await art.locator('.dmb.me').waitFor()
  // HEAD 24.11: файл и фото в чат — фото с подписью, файл без текста
  await art.locator('.dmform input[type=file]').setInputFiles(__dirname + '/chek.png')
  await art.locator('.dmatt img').waitFor()
  await art.locator('.dm textarea').fill('Вот стена, посмотри')
  await art.screenshot({ path: `${shots}/chat-vlozhenie-0.png` })
  await art.getByRole('button', { name: 'Отправить' }).click()
  await art.locator('.dmb.me .dmpic').waitFor()
  await art.locator('.dmform input[type=file]').setInputFiles({ name: 'Смета фасад.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4 smeta') })
  await art.locator('.dmatt', { hasText: 'Смета фасад.pdf' }).waitFor()
  await art.getByRole('button', { name: 'Отправить' }).click()
  await art.locator('.dmb.me .dmfile', { hasText: 'Смета фасад.pdf' }).waitFor()
  await art.locator('.dmb.me .dmfile').scrollIntoViewIfNeeded()
  await art.screenshot({ path: `${shots}/chat-worker-pm.png` })
  // Ангелина отвечает лично
  const ang = await open(b, 7801)
  await ang.locator('nav button', { hasText: 'Чат' }).click()
  await ang.locator('.dmrow:not(.dmhq)', { hasText: 'Данияр Сапаров' }).click()
  await ang.getByText('во сколько завтра выезд').waitFor()
  await ang.locator('.dm textarea').fill('В 8:30 от склада.')
  await ang.getByRole('button', { name: 'Отправить' }).click()
  await ang.locator('.dmb.me').waitFor()
  // Алина (HEAD): вопрос в «HEAD» видит, личное сотрудников — нет; отвечает
  const al = await open(b, 7900)
  await al.locator('nav button', { hasText: 'Ещё' }).click()
  await al.locator('.sheetbox button', { hasText: 'Чат' }).click()
  await al.locator('.dmhq .dmcnt').waitFor()
  await al.screenshot({ path: `${shots}/chat-head2-list.png` })
  await al.locator('.dmhq').click()
  await al.locator('.dmrow:not(.dmhq)', { hasText: 'Данияр Сапаров' }).click()
  assert.equal(await al.getByText('во сколько завтра выезд').count(), 0)
  // HEAD 20.11: «не могу скопировать сообщение» — долгое нажатие / правая кнопка → «Скопировать»
  const q = al.locator('.dmb.them .dmtext', { hasText: 'закончилась белая краска' })
  await q.click({ button: 'right' })
  await q.getByRole('button', { name: /Скопировать/ }).waitFor()
  await al.screenshot({ path: `${shots}/chat-copy.png` })
  await q.getByRole('button', { name: /Скопировать/ }).click()
  await q.getByText('✓ Скопировано').waitFor()
  assert.match(await al.evaluate(() => navigator.clipboard.readText()), /закончилась белая краска/)
  await al.locator('.dm textarea').fill('Да, купи и внеси чек в «Расход».')
  await al.getByRole('button', { name: 'Отправить' }).click()
  await al.locator('.dmb.me').waitFor()
  await al.screenshot({ path: `${shots}/chat-head2-reply.png` })
  // Раман: видит ответ Алины, пишет лично Данияру, объявление художникам
  const head = await open(b, 1000)
  await head.locator('nav button', { hasText: 'Ещё' }).click()
  await head.locator('.sheetbox button', { hasText: 'Чат' }).click()
  await head.locator('.dmhq').click()
  await head.locator('.dmrow:not(.dmhq)', { hasText: 'Данияр Сапаров' }).click()
  await head.getByText('Алина Сергеева · ').waitFor()
  await head.getByRole('button', { name: '‹ Чат HEAD' }).click()
  await head.getByRole('button', { name: '📣 Написать всем' }).click()
  await head.locator('.chips button', { hasText: 'Главный художник' }).click()
  await head.locator('.chips button', { hasText: /^Художник\d/ }).click()
  await head.locator('.dm textarea').fill('Завтра в 9:00 общий сбор на складе.')
  await head.screenshot({ path: `${shots}/chat-head-broadcast.png` })
  await head.getByRole('button', { name: 'Отправить' }).click()
  await head.getByText('Отправлено: 2 чел.').waitFor()
  await head.getByRole('button', { name: 'Готово' }).click()
  await head.getByRole('button', { name: '‹ Все чаты' }).click()
  await head.locator('.dmsearch').fill('Данияр')   // без переписки — в свёрнутой группе, поиск раскрывает (HEAD 28.11)
  await head.locator('.dmrow:not(.dmhq)', { hasText: 'Данияр Сапаров' }).click()
  await head.locator('.dm textarea').fill('Данияр, зайди после смены.')
  await head.getByRole('button', { name: 'Отправить' }).click()
  await head.locator('.dmb.me').waitFor()
  // Данияр: полоса, цифра 3 (HEAD: ответ Алины + объявление; Ангелина; Раман — 4), всё читает
  await art.reload(); await art.locator('nav').waitFor()
  await art.locator('nav button', { hasText: 'Смена' }).click()
  await art.locator('.dmbar').waitFor()
  assert.equal(await art.locator('nav button', { hasText: 'Чат' }).locator('.cnt').textContent(), '4')
  await art.locator('.dmbar').click()
  await art.locator('.dmhq .dmcnt').waitFor()
  await art.screenshot({ path: `${shots}/chat-worker-new.png` })
  await art.locator('.dmhq').click(); await art.locator('.dmcast').waitFor()
  await art.screenshot({ path: `${shots}/chat-worker-hq.png` })
  await art.getByRole('button', { name: '‹ Все чаты' }).click()
  for (const t of ['Ангелина Ким', 'Раман Холопов']) {
    await art.locator('.dmrow:not(.dmhq)', { hasText: t }).click(); await art.locator('.dmb').first().waitFor()
    await art.getByRole('button', { name: '‹ Все чаты' }).click(); await art.locator('.dmhq').waitFor()
  }
  await art.waitForTimeout(300)
  assert.equal(await art.locator('nav button', { hasText: 'Чат' }).locator('.cnt').count(), 0)
  const dz = await open(b, 7803)
  assert.equal(await dz.locator('.dmbar').count(), 0)
  for (const pg of [art, head, dz, al, ang]) {
    const nav = await pg.locator('nav').boundingBox()
    assert(Math.abs(nav.y + nav.height - 740) < 2, 'панель не у нижнего края')
  }
  // компьютер (HEAD 28.11 «как мессенджер»): слева список, справа открытый разговор; список не пропадает
  await art.setViewportSize({ width: 1440, height: 900 }); await art.waitForTimeout(300)
  await art.locator('.dmsplit .dmleft .dmhq').waitFor()
  await art.locator('.dmright .dmnone').waitFor()
  await art.locator('.dmleft .dmrow:not(.dmhq)', { hasText: 'Ангелина Ким' }).click()
  await art.locator('.dmright .dmb').first().waitFor()
  assert.ok(await art.locator('.dmleft .dmrow.on', { hasText: 'Ангелина Ким' }).isVisible(), 'открытый чат подсвечен в списке')
  assert.strictEqual(await art.locator('.dmright .dmall').isVisible(), false, '«Все чаты» на компьютере не нужна')
  await art.screenshot({ path: `${shots}/chat-wide.png` })
  await b.close()
  console.log('dm ok')
})().catch(e => { console.error(e); process.exit(1) })

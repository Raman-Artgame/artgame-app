// Помощник по договору и утверждение HEAD (HEAD 04.12: «что бы человек описал и сформировался договор», «бартер»,
// «подсвечивал незаполненные пункты», «договора на утверждение мне падали на пульт… утвердил или отправил обратно»).
// МОП: свой .docx + «500 000 бартером, остальное 50/50, срок 10 дней» → «Собрать» → пустое списком → «На утверждение HEAD».
// HEAD: Пульт → «Договоры на утверждение» → «Вернуть» с комментарием; МОП видит комментарий, отправляет снова → «Утвердить»:
// файл в поле сделки. Ширина iPhone.
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const assert = require('assert')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const bxCalls = async () => (await fetch(API + '/_e2e/bx_calls')).json()
const shots = process.env.SHOTS || '/var/tmp'
const noScroll = async p => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), 'нет прокрутки вбок')
const sample = execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from contract_sample import sample;sys.stdout.buffer.write(sample())"`)

async function page(b, id) {
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 })
  const p = await ctx.newPage()
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
  await p.goto('http://127.0.0.1:4173/')
  await p.locator('nav button').first().waitFor()
  return p
}

async function openDeal(p) {
  await p.locator('nav').getByRole('button', { name: /^Сделки/ }).click()
  await p.locator('.card input[placeholder^="Номер"]').fill('1601')
  await p.locator('.kc', { hasText: '№ 1601' }).first().click()
  await p.locator('.hero .steps').waitFor()
  await p.locator('.hero .steps > div', { hasText: 'Договор' }).click()
  const h = p.locator('.card.docsbox .contracthelp')
  await h.waitFor()
  return h
}

;(async () => {
  await call(1000, '/register', { full_name: 'HEAD' })
  const m = await call(6000, '/register', { full_name: 'Ануар', phone: '+7 701 111 22 33' })
  await call(1000, `/people/${m.id}`, { role_code: 'mop', zones: ['sales'], bitrix_user_id: 4565 })
  await fetch(API + '/_e2e/consts', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ vat: '16' }) })
  const b = await chromium.launch()
  // МОП
  const p = await page(b, 6000)
  let h = await openDeal(p)
  await h.locator('textarea').fill('500 000 бартером, остальное 50/50, срок 10 дней, гарантия 12 мес')
  await h.locator('input[type=file]').setInputFiles({ name: 'ARTGAME_Dogovor_1601.docx', mimeType: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', buffer: sample })
  await h.locator('.gaps').waitFor()
  assert.match(await h.textContent(), /Вписал: срок 10 раб\. дн\..*бартер 500 000 ₸ зачётом \+ Приложение № 2/)
  assert.match(await h.locator('.gaps').textContent(), /Прил\. 2, п\. 1/)
  await noScroll(p)
  await h.scrollIntoViewIfNeeded()
  await p.screenshot({ path: `${shots}/dogovor-1-sobran.png` })
  // бот не пускает к HEAD непроверенное: замечания списком, отправить — только с объяснением (HEAD 06.12)
  await h.getByRole('button', { name: 'На утверждение HEAD' }).click()
  await h.locator('.botsay').waitFor()
  assert.match(await h.locator('.botsay').textContent(), /не заполнено/)
  await h.locator('.botsay textarea').fill('дату и что именно бартер клиент впишет при подписании')
  await h.locator('.botsay').scrollIntoViewIfNeeded()
  await p.screenshot({ path: `${shots}/dogovor-1b-bot.png` })
  await h.getByRole('button', { name: 'Отправить с замечаниями' }).click()
  await h.locator('.cstatus.s-sent').waitFor()
  // HEAD
  const hp = await page(b, 1000)
  const row = hp.locator('.qrow', { hasText: 'Договоры на утверждение: 1' })
  await row.waitFor(); await row.click()
  const ask = hp.locator('.contractask')
  await ask.getByText('500 000 бартером').waitFor()
  await ask.getByText('МОП отправил с замечаниями').waitFor()
  await ask.scrollIntoViewIfNeeded()
  await noScroll(hp)
  await hp.screenshot({ path: `${shots}/dogovor-2-pult.png` })
  hp.once('dialog', d => d.accept('Впиши, что именно бартер и до какой даты'))
  await ask.getByRole('button', { name: 'Вернуть' }).click()
  await row.waitFor({ state: 'detached' })
  // МОП видит комментарий, отправляет снова
  await p.reload(); h = await openDeal(p)
  await h.locator('.cstatus.s-returned', { hasText: 'Впиши, что именно бартер' }).waitFor()
  await h.scrollIntoViewIfNeeded()
  await p.screenshot({ path: `${shots}/dogovor-3-vernul.png` })
  await h.getByRole('button', { name: 'На утверждение HEAD' }).click()
  await h.locator('.botsay textarea').fill('дату и что именно бартер клиент впишет при подписании')
  await h.getByRole('button', { name: 'Отправить с замечаниями' }).click()
  await h.locator('.cstatus.s-sent').waitFor()
  // HEAD утверждает → файл в сделке
  await hp.reload()
  await hp.locator('.qrow', { hasText: 'Договоры на утверждение: 1' }).click()
  const before = (await bxCalls()).length
  await hp.locator('.contractask').getByRole('button', { name: 'Утвердить' }).click()
  await hp.locator('.qrow', { hasText: 'Договоры на утверждение' }).waitFor({ state: 'detached' })
  const upd = (await bxCalls()).slice(before).find(x => x.method === 'crm.deal.update')
  assert.ok(upd && upd.params.fields.UF_CRM_ARTGAME_DOC05_OTHER && upd.params.fields.STAGE_ID === 'FINAL_INVOICE', 'файл договора — в сделке, стадия по договору')
  await p.reload(); h = await openDeal(p)
  await h.locator('.cstatus.s-approved').waitFor()
  await h.scrollIntoViewIfNeeded()
  await p.screenshot({ path: `${shots}/dogovor-4-utverzhden.png` })
  console.log('dogovor ok')
  await b.close()
})().catch(e => { console.error(e); process.exit(1) })

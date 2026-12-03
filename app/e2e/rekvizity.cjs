// Реквизиты сами и проверка документа перед отправкой (HEAD 03.12 «максимально автоматизированно»).
// МОП вставляет текст с реквизитами → поля заполнились, БИН проверен по реестру (подменён в fake_api), юр. адрес из
// реестра → «Сохранить» пишет компанию, реквизиты, банк и адрес. Потом «Проверить перед отправкой»: договор с неверным
// НДС — красный список, верный — «можно отправлять». Ширина iPhone.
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
// docx из строк — тем же способом, каким Word хранит текст (zip + word/document.xml)
const docx = lines => execSync(`${PY} -c "import io,sys,zipfile;b=io.BytesIO();z=zipfile.ZipFile(b,'w');` +
  `z.writestr('word/document.xml','<w:document xmlns:w=\\"x\\"><w:body>'+''.join('<w:p><w:r><w:t>'+l+'</w:t></w:r></w:p>' for l in sys.argv[1:])+'</w:body></w:document>');` +
  `z.close();sys.stdout.buffer.write(b.getvalue())" ${lines.map(l => JSON.stringify(l)).join(' ')}`)

;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'HEAD' })
  const m = await call(6000, '/register', { full_name: 'Ануар', phone: '+7 701 111 22 33' })
  await call(1000, `/people/${m.id}`, { role_code: 'mop', zones: ['sales'], bitrix_user_id: 4565 })
  await fetch(API + '/_e2e/consts', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ vat: '16' }) })
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 })
  const p = await ctx.newPage()
  const d = sign(6000)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
  await p.goto('http://127.0.0.1:4173/')
  const nav = p.locator('nav')
  await nav.locator('button').first().waitFor()
  await nav.getByRole('button', { name: /^Сделки/ }).click()
  await p.locator('.card input[placeholder^="Номер"]').fill('1601')
  await p.locator('.kc', { hasText: '№ 1601' }).first().click()
  await p.locator('.hero .steps').waitFor()

  // 1. «Клиент и реквизиты» → «Заполнить само» из текста
  await p.locator('.hero .morebtn').click()
  await p.locator('.hero').getByRole('button', { name: 'Клиент и реквизиты', exact: true }).click()
  const cs = p.locator('.sheetbox .client')
  await cs.locator('.autofill').waitFor()
  await cs.locator('label', { hasText: 'Название ТОО' }).locator('input').fill('')
  await cs.locator('.autofill textarea').fill('Реквизиты: ТОО «Ромашка Арт», БИН 000740001307\nИИК KZ12 3456 7890 1234 5678, БИК CASPKZKA')
  await cs.getByRole('button', { name: 'Из текста' }).click()
  await cs.getByText('Заполнено полей').waitFor()
  assert.strictEqual(await cs.locator('label', { hasText: 'БИН' }).locator('input').inputValue(), '000740001307')
  assert.strictEqual(await cs.locator('label', { hasText: 'ИИК' }).locator('input').inputValue(), 'KZ123456789012345678')
  await cs.locator('label', { hasText: 'БИН' }).getByText('есть в реестре').waitFor()
  assert.strictEqual(await cs.locator('label', { hasText: 'Кто подписывает' }).locator('input').inputValue(), 'СИДОРОВ САМАТ', 'директор из реестра')
  assert.strictEqual(await cs.locator('label', { hasText: 'Юридический адрес' }).locator('input').inputValue(), 'г. Астана, ул. Достык, 5', 'адрес из реестра')
  await noScroll(p)
  await p.screenshot({ path: `${shots}/rekv-1-zapolnil.png` })
  // опечатка в БИН видна сразу
  await cs.locator('label', { hasText: 'БИН' }).locator('input').fill('000740001308')
  await cs.locator('label', { hasText: 'БИН' }).getByText('не сходится контрольная цифра').waitFor()
  await p.screenshot({ path: `${shots}/rekv-2-opechatka.png` })
  await cs.locator('label', { hasText: 'БИН' }).locator('input').fill('000740001307')
  await cs.locator('label', { hasText: 'БИН' }).getByText('есть в реестре').waitFor()
  await cs.getByRole('button', { name: 'Сохранить' }).click()
  await p.locator('.toast', { hasText: 'Записано в Битрикс' }).waitFor()
  assert.match(await p.locator('.toast').textContent(), /юр\. адрес/)
  const calls = await bxCalls()
  assert.strictEqual(calls.find(x => x.method === 'crm.address.add').params.fields.ADDRESS_1, 'г. Астана, ул. Достык, 5')
  assert.strictEqual(calls.filter(x => x.method === 'crm.requisite.add').pop().params.fields.RQ_CEO_NAME, 'СИДОРОВ САМАТ')

  // 2. «Проверить перед отправкой» в блоке «Документы»: НДС посчитан неверно — не отправлять; исправленный — можно
  await p.locator('.hero .steps > div', { hasText: 'Договор' }).click()
  const up = p.locator('.card.docsbox')
  await up.locator('.doccheck').waitFor()
  const inp = up.locator('.doccheck input[type=file]')
  const mime = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
  await inp.setInputFiles({ name: 'ARTGAME_Dogovor_1601.docx', mimeType: mime,
    buffer: docx(['Договор № 1601', 'Исполнитель: ИП Яковлев А.', 'Заказчик: ТОО «Ромашка Арт», БИН 000740001307', 'Итого к оплате: 589 250 тенге', 'в том числе НДС 12%: 63 133,93']) })
  await up.locator('.checkres.bad').waitFor()
  const bad = await up.locator('.checkres').textContent()
  assert.match(bad, /не отправляйте/); assert.match(bad, /Ставка НДС в документе 12%, по «Значениям» — 16%/)
  await up.locator('.checkres').scrollIntoViewIfNeeded()
  await noScroll(p)
  await p.screenshot({ path: `${shots}/rekv-3-proverka-oshibka.png` })
  await inp.setInputFiles({ name: 'ARTGAME_Dogovor_1601.docx', mimeType: mime,
    buffer: docx(['Договор № 1601', 'Исполнитель: ИП Яковлев А.', 'Заказчик: ТОО «Ромашка Арт», БИН 000740001307', 'Итого к оплате: 589 250 тенге', 'в том числе НДС 16%: 81 275,86']) })
  await up.locator('.checkres.ok').waitFor()
  assert.match(await up.locator('.checkres').textContent(), /можно отправлять/)
  await up.locator('.checkres').scrollIntoViewIfNeeded()
  await p.screenshot({ path: `${shots}/rekv-4-proverka-ok.png` })
  assert.ok(!(await bxCalls()).slice(calls.length).some(x => x.method !== 'crm.requisite.list' && !x.method.endsWith('.get') && !x.method.endsWith('.list')), 'проверка в Битрикс не пишет')
  console.log('rekvizity ok')
  await b.close()
})().catch(e => { console.error(e); process.exit(1) })

const { chromium } = require('playwright')
const { execSync } = require('child_process')
const assert = require('assert')
// «Ответ клиенту» из «Сегодня» (HEAD 30.11 «при написании или открытии он открывал эту сделку и было уже сразу сообщение»):
// «Ответить» → карточка лида, сверху — что написал клиент и готовый ответ по скрипту от имени МОП; «Отправить клиенту» — только по нажатию.
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const bxCalls = async () => (await fetch(API + '/_e2e/bx_calls')).json()
const shots = process.env.SHOTS || '/var/tmp'

async function open(b, id, vp) {
  const ctx = await b.newContext({ viewport: vp, deviceScaleFactor: 2 })
  const p = await ctx.newPage()
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
  await p.goto('http://127.0.0.1:4173/')
  return p
}

;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'HEAD' })
  const m = await call(6000, '/register', { full_name: 'Ануар Минкеев' })
  await call(1000, `/people/${m.id}`, { role_code: 'mop', zones: ['sales'], bitrix_user_id: 4565 })
  const p = await open(b, 6000, { width: 390, height: 844 })
  await p.locator('.bucket.hot').waitFor()
  await p.screenshot({ path: `${shots}/otvet-1-segodnya.png` })
  await p.locator('.bucket.hot .qrow', { hasText: 'Дана' }).getByRole('button', { name: 'Ответить' }).click()
  const box = p.locator('.replybox')
  await box.locator('textarea').waitFor()
  assert.match(await p.locator('.card h2').first().textContent(), /Дана/, 'открылся именно этот лид')
  assert.match(await box.textContent(), /Что ответить · WhatsApp.*Клиент ждёт ответа 2 ч.*Сколько стоит роспись\?/)
  const text = await box.locator('textarea').inputValue()
  // спросила цену — сначала ориентир цены, потом вопрос скрипта (30.11 «топорно»: раньше на «сколько стоит?» спрашивали только город)
  assert.match(text, /^Здравствуйте, Дана! Это Ануар, ARTGAME\. .*роспись стоит от .*Подскажите, в каком городе объект\?$/s, 'ответ от имени МОП')
  assert.ok((await box.boundingBox()).y < 844, 'блок виден без прокрутки вниз')
  await p.screenshot({ path: `${shots}/otvet-2-lid.png` })
  const before = (await bxCalls()).length
  assert.strictEqual((await bxCalls()).filter(c => c.method === 'imopenlines.crm.message.add').length, 0, 'само ничего не ушло')
  await box.locator('textarea').fill(text + ' И к какому сроку нужно?')
  await box.getByRole('button', { name: 'Отправить клиенту' }).click()
  await box.locator('.ok').waitFor()
  assert.match(await box.locator('.ok').textContent(), /Отправлено клиенту в WhatsApp/)
  const sent = (await bxCalls()).slice(before).filter(c => c.method === 'imopenlines.crm.message.add')
  assert.strictEqual(sent.length, 1)
  assert.deepStrictEqual(sent[0].params, { CRM_ENTITY_TYPE: 'lead', CRM_ENTITY: 3001, USER_ID: 4565, CHAT_ID: 2411,
    MESSAGE: text + ' И к какому сроку нужно?', fields: {} })
  await p.screenshot({ path: `${shots}/otvet-3-otpravleno.png` })
  // «Дожать сегодня» и «Открыть» тоже ведут в карточку с ответом; без перехода из «Сегодня» блок не мешает
  await p.locator('.card a', { hasText: 'к лидам' }).click()
  await p.locator('nav button', { hasText: 'Сегодня' }).click()
  await p.locator('.bucket').first().waitFor()
  await p.locator('.bucket .qrow', { hasText: '№ 1601' }).first().locator('.qbtns button').first().click()
  await p.locator('.hero .steps').waitFor()
  await p.locator('.replybox .small.muted', { hasText: 'Переписки в WhatsApp или Instagram нет — позвоните клиенту' }).waitFor()
  assert.strictEqual(await p.locator('.replybox').getByRole('button', { name: 'Отправить клиенту' }).count(), 0, 'нет чата — нечего отправлять')
  await p.screenshot({ path: `${shots}/otvet-4-sdelka.png` })
  await p.locator('.replybox .steplines .slhead', { hasText: 'Реплики шага' }).waitFor()   // реплики шага RU/KZ прямо в блоке (30.11)
  assert.strictEqual(await p.locator('.replybox').count(), 1, 'один блок «Что ответить»')
  await b.close()
  console.log('otvet ok')
})().catch(e => { console.error(e); process.exit(1) })

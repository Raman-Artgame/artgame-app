// HEAD 01.01.2027 («Да, придерживать»): «Дошлю сегодня» — смена ждёт видео, HEAD может отпустить. Запуск как smena_bez_seti.cjs.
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
const sql = q => execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -tAc "${q}"`).toString().trim()
const VID = __dirname + '/video9s.mp4', PIC = __dirname + '/chek.png'

async function page(b, id, name) {
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 })
  const p = await ctx.newPage()
  const d = sign(id)
  await p.addInitScript(([d, name]) => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: name } }, ready() {} } } }, [d, name])
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('**/api/shifts/frame-check', r => r.fulfill({ json: { wide: true, checked: true } }))
  // HEAD 18.12: видео смены уходит прямо в Google (ссылка загрузки от сервера) — здесь Google подменён
  let up = 0
  await p.route('https://upload.example/**', r => r.fulfill({ json: { id: 'drvBIGSBS' + String(++up).padStart(4, '0') } }))
  await p.goto('http://127.0.0.1:4173/')
  return { p, ctx }
}
async function tab(p, name) {
  const nav = p.locator('nav')
  const btn = nav.getByRole('button', { name, exact: true })
  if (await btn.waitFor({ timeout: 3000 }).then(() => true, () => false)) return btn.click()
  await nav.locator('button').last().click()
  await p.locator('.sheetbox').getByRole('button', { name, exact: true }).click()
}
const until = async (f, what) => { for (let i = 0; i < 80; i++) { if (f()) return; await new Promise(r => setTimeout(r, 250)) } throw new Error(what) }

;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'HEAD' })
  const { p: a, ctx } = await page(b, 2120, 'Индира')
  const an = a.locator('.card.profile')
  await an.getByRole('button', { name: 'Сохранить' }).waitFor()
  await an.locator('input').nth(0).fill('Индира'); await an.locator('input').nth(1).fill('Печатник')
  await an.locator('input[type=date]').fill('1999-05-01')
  await an.locator('input[inputmode=tel]').first().fill('+7 701 000 00 47')
  await an.getByRole('button', { name: 'Астана' }).click()
  await an.getByRole('button', { name: 'Сохранить' }).click()
  await a.getByText('Заявка у HEAD').waitFor()
  const me = +sql("SELECT id FROM people WHERE tg_id=2120")
  await call(1000, `/people/${me}`, { role_code: 'artist', zones: ['mural'] })
  sql("INSERT INTO objects (id, title, city, bitrix_stage, level, area_m2, drive_folder) VALUES (747, 'Школа e2e', 'Астана', 'UC_AV00QK', 'medium', 60, 'deal-747') ON CONFLICT (id) DO NOTHING")
  sql("INSERT INTO object_crew (object_id, person_id) SELECT 747, id FROM people ON CONFLICT DO NOTHING")
  await a.reload()

  // Начало — с сетью
  await a.getByRole('button', { name: 'Начать смену' }).waitFor()
  await a.locator('.wallshot .snapbtns input[type=file]').last().setInputFiles(PIC)
  await a.locator('.okline').waitFor()
  // HEAD 05.12: рядом со «Снять видео» — «из галереи»
  await a.locator('.vgal').first().waitFor()
  await a.locator('.planin').fill('Печать стены 1')
  await a.getByRole('button', { name: 'Начать смену' }).click()
  await a.getByText('Смена идёт').waitFor()
  await until(() => sql("SELECT count(*) FROM shifts WHERE person_id=" + me + " AND status='open'") === '1', 'смена не началась')

  await a.locator('textarea').first().fill('Расписала стену 1')
  const w = a.locator('.wallshot').first()
  await w.locator('.snapbtns input[type=file]').last().setInputFiles(PIC)
  await w.getByText('Не могу снять видео').click()
  await w.getByRole('button', { name: 'Дошлю сегодня' }).click()
  await w.getByText('Смену утвердят, только когда видео придёт').waitFor()
  await w.screenshot({ path: `${shots}/zhdem-1-knopka.png` })
  await a.getByRole('button', { name: 'Закончить и отправить на проверку' }).click()
  await until(() => sql(`SELECT count(*) FROM shift_videos v JOIN shifts s ON s.id=v.shift_id WHERE s.person_id=${me} AND s.status='submitted' AND v.reason LIKE 'дошлю сегодня%'`) === '1', 'смена не ушла')
  const sid = sql(`SELECT id FROM shifts WHERE person_id=${me} AND status='submitted'`)
  await a.reload(); await tab(a, 'Кабинет')
  await a.getByText('Ждём твоё видео «после»').waitFor()
  sql(`UPDATE shifts SET cur_at=now(), cur_stars=4 WHERE id=${sid}`)

  const { p: h } = await page(b, 1000, 'HEAD')
  h.on('dialog', d => d.accept())
  await tab(h, 'Проверка')
  const hold = h.locator('.vhold').first()
  if (!await hold.waitFor({ timeout: 4000 }).then(() => true, () => false)) await h.getByRole('button', { name: /^Смены/ }).first().click()
  await hold.waitFor()
  const row = h.locator('.row', { has: h.locator('.vhold') }).first()
  assert.equal(await row.getByRole('button', { name: '✓', exact: true }).count(), 0, 'утвердить нельзя')
  await hold.scrollIntoViewIfNeeded()
  await h.screenshot({ path: `${shots}/zhdem-2-head.png` })
  await hold.getByRole('button', { name: 'Отпустить без видео' }).click()
  await h.locator('.vhold').waitFor({ state: 'detached' })
  await h.locator('.row', { hasText: 'Индира' }).first().getByRole('button', { name: '✓', exact: true }).waitFor()
  await until(() => sql(`SELECT count(*) FROM shift_videos WHERE shift_id=${sid} AND reason LIKE 'HEAD отпустил без видео%'`) === '1', 'не отпустили')
  console.log('ok video_zhdem')
  await b.close()
})().catch(e => { console.error(e); process.exit(1) })

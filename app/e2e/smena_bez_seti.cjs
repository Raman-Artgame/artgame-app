// HEAD 05.12: «Не могу прикрепить» у всех стен + «чтобы могли загружать без интернета, а когда он появляется — догружалось всё».
// Смена «после» без сети: видео из галереи → «Закончить» без сети → «⏳ Ждут загрузки» → сеть → «✓ Всё догружено», видео в базе;
// причина «Не могу снять» → в «Кабинете» «Дослать видео «после»» → дошло.
// Запуск: как smeny.cjs (fake_api на пустой базе + vite preview), ARTGAME_DATABASE_URL — та же база.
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
  const { p: a, ctx } = await page(b, 2100, 'Ержан')
  const an = a.locator('.card.profile')
  await an.getByRole('button', { name: 'Сохранить' }).waitFor()
  await an.locator('input').nth(0).fill('Ержан'); await an.locator('input').nth(1).fill('Печатник')
  await an.locator('input[type=date]').fill('1999-05-01')
  await an.locator('input[inputmode=tel]').first().fill('+7 701 000 00 02')
  await an.getByRole('button', { name: 'Астана' }).click()
  await an.getByRole('button', { name: 'Сохранить' }).click()
  await a.getByText('Заявка у HEAD').waitFor()
  const me = +sql("SELECT id FROM people WHERE tg_id=2100")
  await call(1000, `/people/${me}`, { role_code: 'artist', zones: ['mural'] })
  sql("INSERT INTO objects (id, title, city, bitrix_stage, level, area_m2, drive_folder) VALUES (741, 'Школа e2e', 'Астана', 'UC_AV00QK', 'medium', 60, 'deal-741') ON CONFLICT (id) DO NOTHING")
  sql("INSERT INTO object_crew (object_id, person_id) SELECT 741, id FROM people ON CONFLICT DO NOTHING")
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

  // Конец — без сети: фото и видео из галереи (снял обычной камерой телефона)
  await a.locator('textarea').first().fill('Напечатал стену 1')
  const w = a.locator('.wallshot').first()
  await w.locator('.snapbtns input[type=file]').last().setInputFiles(PIC)
  await w.locator('.vgal input[type=file]').setInputFiles(VID)
  await w.locator('.vsnap.done video').waitFor()
  await ctx.setOffline(true)
  await a.evaluate(() => window.dispatchEvent(new Event('offline')))
  await a.screenshot({ path: `${shots}/1-posle-iz-galerei.png`, fullPage: true })
  await a.getByRole('button', { name: 'Закончить и отправить на проверку' }).click()
  await a.getByText(/догрузятся сами/).waitFor({ timeout: 15000 })
  await a.getByText(/Ждут загрузки: 1 видео, 1 фото/).waitFor()
  await a.getByText(/Нет интернета/).waitFor()
  await a.screenshot({ path: `${shots}/2-zhdut-zagruzki.png` })
  assert.equal(sql("SELECT count(*) FROM shifts WHERE person_id=" + me + " AND status='submitted'"), '0', 'без сети ничего не ушло')

  // Сеть появилась — догрузилось само
  await ctx.setOffline(false)
  await a.evaluate(() => window.dispatchEvent(new Event('online')))
  await a.getByText('✓ Всё догружено').waitFor({ timeout: 20000 })
  await a.screenshot({ path: `${shots}/3-vse-dogruzheno.png` })
  const sid = sql("SELECT id FROM shifts WHERE person_id=" + me + " AND status='submitted'")
  assert.ok(sid, 'смена дошла')
  assert.equal(sql(`SELECT video_wait FROM shifts WHERE id=${sid}`), '1')
  assert.equal(sql(`SELECT count(*) FROM shift_videos v JOIN files f ON f.id=v.file_id WHERE v.shift_id=${sid} AND v.tag='after' AND f.mime='video/mp4'`), '1', 'видео «после» дошло')

  // Было «Не могу снять» — дослать из «Кабинета» (и к проверенной смене)
  sql(`UPDATE shift_videos SET file_id=NULL, reason='Не могу прикрепить' WHERE shift_id=${sid} AND tag='after'`)
  sql(`UPDATE shifts SET status='approved' WHERE id=${sid}`)
  await a.reload()
  await tab(a, 'Кабинет')
  await a.getByText('🎬 Дослать видео «после»').click()
  await a.locator('.latevid .vgal input[type=file]').setInputFiles(VID)
  await a.locator('.latevid .vsnap.done video').waitFor()
  await a.screenshot({ path: `${shots}/4-doslat-video.png` })
  await a.locator('.latevid').getByRole('button', { name: 'Отправить' }).click()
  await until(() => sql(`SELECT count(*) FROM shift_videos WHERE shift_id=${sid} AND tag='after' AND file_id IS NOT NULL AND reason IS NULL`) === '1', 'досланное видео не дошло')
  await a.screenshot({ path: `${shots}/5-doslano.png` })
  console.log('ok: смена без сети, догрузка, «Дослать видео»')
  await b.close()
})().catch(e => { console.error(e); process.exit(1) })

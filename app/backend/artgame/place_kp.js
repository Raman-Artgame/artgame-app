/* ARTGAME: конструктор КП в месте МОП — режим «Своё КП» и PDF без сети (HEAD 04.12).
   «Своё КП»: человек сам вписывает позиции, единицы и цены; шаблон ARTGAME и фото подставляются, а всё, чего человек
   не вписал (техника, материалы, сроки, «под ключ», «что входит в стоимость», эскиз до старта), из КП убирается.
   Страницу места не перепаковываем: правим собранные листы КП на лету (сеттер innerHTML у .pagewrap/.pg)
   и собираем PDF сами из готовых листов — html2canvas и jsPDF уже на странице, без сети берутся из кэша планшета (sw.js).
   Помощник КП (HEAD 04.12): правки словами — сервер (kpassist.py) возвращает правки, здесь они вписываются в поля как
   руками; «Вернуть как было» откатывает. Листы можно убрать («убери лист О нас»), фото работ — сколько угодно (лист «Фото работ»).
   Без сети помощник недоступен — так и пишем, ручная правка остаётся.
   Смета (HEAD 14.12): помощник берёт список «позиция, кол-во, цена, сумма» целиком (сумма пустая — кол-во × цена), позиций сколько
   угодно; «Цены без НДС — НДС сверху»: в итоге «Сумма без НДС → в т.ч. НДС → ИТОГО С НДС» (ставка — из «Значений», vat);
   «Условия текстом» — абзац под итогом дословно, как написал человек. */
(function () {
  var MKEY = 'artgame.kp.mode', IKEY = 'artgame.kp.inc', HKEY = 'artgame.kp.hide', TKEY = 'artgame.kp.vattop', NKEY = 'artgame.kp.note'
  var VAT = +((window.ARTGAME_PLACE || {}).vat) || 0   // ставка НДС из «Значений»; нет — «НДС сверху» не предлагаем
  var UNITS = ['м²', 'шт.', 'пог. м', 'услуга', 'компл.']
  var mem = function (k, v) { try { if (v === undefined) return localStorage.getItem(k) || ''; localStorage.setItem(k, v) } catch (e) { return '' } }
  var own = mem(MKEY) === 'own'
  var vatTop = !!VAT && mem(TKEY) === '1'
  var units = []
  var hidden = {}; mem(HKEY).split(',').forEach(function (k) { if (k === 'sketch' || k === 'about') hidden[k] = 1 })
  var extra = []   // доп. фото работ: data:URL или null (место есть, фото не загружено)

  // ---------- листы КП: убрать то, чего человек не вписал ----------
  var d = Object.getOwnPropertyDescriptor(Element.prototype, 'innerHTML')
  if (d && d.set) Object.defineProperty(Element.prototype, 'innerHTML', {
    configurable: true, enumerable: d.enumerable, get: d.get,
    set: function (v) {
      d.set.call(this, v)
      if (!this.classList || !(this.classList.contains('pagewrap') || this.classList.contains('pg'))) return
      try { fix(this) } catch (e) { if (window.console) console.warn('КП: своё КП', e) }
      if (this.classList.contains('pagewrap')) { clearTimeout(lt); lt = setTimeout(relayout, 0) }
    },
  })

  var lt = 0
  var $ = function (id) { return document.getElementById(id) }
  var val = function (id) { var e = $(id); return e ? String(e.value || '').trim() : '' }
  var T = function (el) { return (el.textContent || '').replace(/\s+/g, ' ').trim() }
  var esc = function (s) { return String(s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c] }) }
  function leaf(root, text) {   // элемент, чей собственный текст ровно text
    var all = root.querySelectorAll('div,span,th,td,p'), out = []
    for (var i = 0; i < all.length; i++) if (!all[i].children.length && T(all[i]) === text) out.push(all[i])
    return out
  }
  function up(el, n) { while (el && n-- > 0) el = el.parentElement; return el }
  function rm(el) { if (el && el.parentNode) el.parentNode.removeChild(el) }
  var has = function (slot) { var l = document.querySelector('input[data-slot="' + slot + '"]'); return !!(l && l.closest('label') && l.closest('label').classList.contains('has')) }
  function skip2() { return !has('img1') && !has('img2') && !has('img3') && !val('concept') && !val('desc') }
  function incLines() { var t = $('agInc'); return (t ? t.value : mem(IKEY)).split('\n').map(function (x) { return x.trim() }).filter(Boolean) }
  function itemUnits() {
    var rows = document.querySelectorAll('#items .item'), out = []
    for (var i = 0; i < rows.length; i++) {
      var q = rows[i].querySelector('[data-f="qty"]'), p = rows[i].querySelector('[data-f="price"]')
      if (q && p && parseFloat(String(q.value).replace(',', '.')) * parseFloat(String(p.value).replace(/\s/g, '').replace(',', '.')) > 0) out.push(units[i] || 'шт.')
    }
    return out
  }

  function kindOf(text) { return text.indexOf('КОММЕРЧЕСКОЕ') >= 0 ? 'calc' : text.indexOf('Эскиз и визуализация') >= 0 ? 'sketch' : text.indexOf('О нас') >= 0 ? 'about' : '' }
  function fix(host) {
    var page = host.classList.contains('pagewrap') ? host.querySelector('.pg > div') : host.firstElementChild
    if (!page) return
    var kind = kindOf(T(page)), wrap = host.classList.contains('pagewrap')
    host.setAttribute('data-agkind', kind)
    // лист убран: помощником («убери лист О нас») или в своём КП пустой «Эскиз»
    if ((kind === 'sketch' || kind === 'about') && (hidden[kind] || (own && kind === 'sketch' && skip2()))) {
      host.setAttribute('data-agskip', '1'); if (wrap) host.style.display = 'none'; return
    }
    host.removeAttribute('data-agskip'); if (wrap) host.style.display = ''
    if (kind === 'calc') { if (vatTop) vatAbove(page); note(page) }
    if (!own) return
    if (kind === 'calc') p1(page)
    else if (kind === 'sketch') p2(page)
  }
  // после каждой отрисовки: лист «Фото работ», номера листов «01 / 0N», подпись над превью
  function relayout() {
    photoPages()
    var ws = Array.prototype.filter.call(document.querySelectorAll('#pages .pagewrap, #agPhotoPages .pagewrap'), function (w) { return !w.getAttribute('data-agskip') })
    var N = ws.length, two = function (i) { return (i < 10 ? '0' : '') + i }
    ws.forEach(function (w, i) {
      var page = w.querySelector('.pg > div'); if (!page) return
      var all = page.querySelectorAll('span,div'), cur = null
      for (var j = 0; j < all.length; j++) {
        var m = !all[j].children.length && /^(\d\d) \/ \d\d$/.exec(T(all[j]))
        if (m) { cur = cur || m[1]; all[j].textContent = two(i + 1) + ' / ' + two(N) }
      }
      if (cur) leaf(page, cur).forEach(function (e) { e.textContent = two(i + 1) })
    })
    var h = document.querySelector('#kpgen .pv-head span'); if (h) h.textContent = 'Превью · ' + N + (N === 1 ? ' лист' : N < 5 ? ' листа' : ' листов') + ' A4'
    // без «главной визуализации» в своём КП (там она не обязательна)
    var n = $('pvNote'); if (n && own) n.textContent = n.textContent.replace(/,?\s*главная визуализация/, '').replace(/^Не заполнено:\s*$/, 'Всё заполнено')
    var s = document.querySelectorAll('#kpgen .pagewrap')
    for (var k = 0; k < s.length; k++) if (s[k].firstChild) s[k].firstChild.style.transform = 'scale(' + (s[k].clientWidth / 794) + ')'
  }

  // ---------- лист «Фото работ»: сколько угодно фото (HEAD 04.12 «не только 3 фотографии») ----------
  // Оформление — копия листа «О нас» (шапка с № КП и клиентом, подвал): меняем только середину. Фото — целиком, без обрезки.
  function photoPages() {
    var box = $('agPhotoPages'); if (!box) return
    var src = document.querySelector('#pages .pagewrap[data-agkind="about"] .pg > div')
    var pics = extra.filter(Boolean)
    box.textContent = ''
    if (!src || !pics.length) return
    var per = pics.length <= 4 ? 4 : 6
    for (var i = 0; i < pics.length; i += per) {
      var page = src.cloneNode(true), col = page.children[1]
      if (!col) return
      var kids = Array.prototype.slice.call(col.children)
      kids.forEach(function (c, j) { if (j > 0 && j < kids.length - 1) rm(c) })
      leaf(col, 'О нас').forEach(function (e) { e.textContent = 'Фото работ' })
      var part = pics.slice(i, i + per), rows = Math.ceil(part.length / 2)
      var g = document.createElement('div')
      g.setAttribute('style', 'flex: 1; min-height: 0; display: grid; grid-template-columns: repeat(' + (part.length === 1 ? 1 : 2) + ', minmax(0, 1fr)); grid-template-rows: repeat(' + rows + ', minmax(0, 1fr)); gap: 14px')
      part.forEach(function (u) {
        var c = document.createElement('div')
        c.setAttribute('style', 'position: relative; min-height: 0; border-radius: 14px; overflow: hidden; background: #F3F0EE')
        var im = document.createElement('img'); im.src = u; im.alt = ''
        im.setAttribute('style', 'position: absolute; inset: 0; width: 100%; height: 100%; object-fit: contain')
        c.appendChild(im); g.appendChild(c)
      })
      col.insertBefore(g, col.lastElementChild)
      var w = document.createElement('div'); w.className = 'pagewrap'; w.setAttribute('data-agkind', 'photos')
      var pg = document.createElement('div'); pg.className = 'pg'; pg.appendChild(page); w.appendChild(pg); box.appendChild(w)
    }
  }
  function readImage(file) {
    return new Promise(function (ok, no) {
      var fr = new FileReader()
      fr.onerror = no
      fr.onload = function () {
        var im = new Image()
        im.onerror = no
        im.onload = function () {
          var k = Math.min(1, 1800 / Math.max(im.width, im.height)), c = document.createElement('canvas')
          c.width = Math.round(im.width * k); c.height = Math.round(im.height * k)
          c.getContext('2d').drawImage(im, 0, 0, c.width, c.height); ok(c.toDataURL('image/jpeg', 0.88))
        }
        im.src = fr.result
      }
      fr.readAsDataURL(file)
    })
  }
  // места под доп. фото в форме: «Фото 4», «Фото 5»… (первые три — «Работа 1–3» листа «О нас»)
  function drawPhotos() {
    var g = $('agPhotoSlots'); if (!g) return
    g.textContent = ''
    extra.forEach(function (u, i) {
      var l = document.createElement('label'); l.textContent = 'Фото ' + (i + 4)
      if (u) { l.className = 'has'; l.style.backgroundImage = 'url(' + u + ')' }
      var inp = document.createElement('input'); inp.type = 'file'; inp.accept = 'image/*'; inp.setAttribute('data-agx', i)
      l.appendChild(inp); g.appendChild(l)
    })
    $('agPhotoLess').hidden = !extra.length
  }
  function setPhotos(n) {
    n = Math.max(0, Math.min(24, n | 0))
    while (extra.length < n) extra.push(null)
    extra.length = n
    drawPhotos(); rerender()
  }
  function setHidden(kind, on) {
    if (kind === 'photos') { if (on) setPhotos(0); return }
    if (on) hidden[kind] = 1; else delete hidden[kind]
    mem(HKEY, Object.keys(hidden).join(','))
    rerender()
  }

  // ---------- НДС сверху и условия текстом (HEAD 14.12, смета) ----------
  var f0 = function (n) { return Math.round(n).toLocaleString('ru-RU').replace(/\u00a0/g, ' ') }
  var f2 = function (n) { return (Math.round(n * 100) / 100).toLocaleString('ru-RU', { minimumFractionDigits: 0, maximumFractionDigits: 2 }).replace(/\u00a0/g, ' ') }
  var nm = function (v) { var x = parseFloat(String(v == null ? '' : v).replace(/\s/g, '').replace(',', '.')); return isFinite(x) ? x : 0 }
  function words(n) {   // как в месте МОП: «Семь миллионов сто сорок семь тысяч девятьсот двадцать»
    n = Math.floor(n); if (n === 0) return 'Ноль'
    var u = [['', 'один', 'два', 'три', 'четыре', 'пять', 'шесть', 'семь', 'восемь', 'девять'], ['', 'одна', 'две', 'три', 'четыре', 'пять', 'шесть', 'семь', 'восемь', 'девять']]
    var teens = ['десять', 'одиннадцать', 'двенадцать', 'тринадцать', 'четырнадцать', 'пятнадцать', 'шестнадцать', 'семнадцать', 'восемнадцать', 'девятнадцать']
    var tens = ['', '', 'двадцать', 'тридцать', 'сорок', 'пятьдесят', 'шестьдесят', 'семьдесят', 'восемьдесят', 'девяносто']
    var hund = ['', 'сто', 'двести', 'триста', 'четыреста', 'пятьсот', 'шестьсот', 'семьсот', 'восемьсот', 'девятьсот']
    var sc = [[null, null, null, 0], ['тысяча', 'тысячи', 'тысяч', 1], ['миллион', 'миллиона', 'миллионов', 0], ['миллиард', 'миллиарда', 'миллиардов', 0]]
    var pl = function (x, f) { var a = x % 100, b = x % 10; return a > 10 && a < 20 ? f[2] : b === 1 ? f[0] : b >= 2 && b <= 4 ? f[1] : f[2] }
    var out = [], i = 0
    while (n > 0) {
      var tri = n % 1000
      if (tri) {
        var w = [hund[Math.floor(tri / 100)]], t = tri % 100
        if (t >= 10 && t < 20) w.push(teens[t - 10]); else { w.push(tens[Math.floor(t / 10)]); w.push(u[sc[i][3]][t % 10]) }
        if (i > 0) w.push(pl(tri, sc[i]))
        out.unshift(w.filter(Boolean).join(' '))
      }
      n = Math.floor(n / 1000); i++
    }
    var s = out.join(' '); return s.charAt(0).toUpperCase() + s.slice(1)
  }
  function netTotal() {   // как totals() места: сумма кол-во × цена (два варианта — «НДС сверху» не трогает)
    var r = readItems(), t = 0
    if (r.some(function (it) { return +it.variant })) return null
    r.forEach(function (it) { t += nm(it.qty) * nm(it.price) })
    return t
  }
  function vatAbove(page) {
    var net = netTotal(); if (net == null) return
    var vat = Math.round(net * VAT) / 100, gross = net + vat
    leaf(page, 'ЦЕНЫ В ТЕНГЕ, БЕЗ НДС').forEach(function (e) { e.textContent = 'ЦЕНЫ В ТЕНГЕ, БЕЗ НДС · НДС ' + VAT + '% СВЕРХУ' })
    var l = leaf(page, 'Сумма, ₸')[0], row = l && l.parentElement
    if (row) {
      l.textContent = 'Сумма без НДС, ₸'
      var v = row.cloneNode(true); v.firstChild.textContent = 'В том числе НДС ' + VAT + '%, ₸'; v.lastChild.textContent = f2(vat)
      row.parentNode.insertBefore(v, row.nextSibling)
      var card = row.parentElement
      leaf(card, 'ИТОГО').forEach(function (e) { e.textContent = 'ИТОГО С НДС' })
      leaf(card, f0(net)).forEach(function (e) { if (e !== row.lastChild) e.textContent = f0(gross) })
    }
    var wl = leaf(page, 'Сумма прописью')[0], wv = wl && wl.nextElementSibling
    // итог в форме слева — тот же, что в КП
    var so = $('sumOut'), sl = $('sumLabel'), vo = $('vatOut'), vs = $('vatSum')
    if (so) so.textContent = f0(gross) + ' ₸'; if (sl) sl.textContent = 'Итого с НДС'; if (vo) vo.textContent = f2(vat) + ' ₸'; if (vs) vs.hidden = false
    if (wv && gross) wv.textContent = words(gross) + ' тенге ' + String(Math.round((gross % 1) * 100)).padStart(2, '0') + ' тиын, в том числе НДС ' + VAT + '%'
  }
  function note(page) {
    var t = $('agNote') ? $('agNote').value.trim() : mem(NKEY).trim()
    var wl = leaf(page, 'Сумма прописью')[0], rowEl = wl && wl.parentElement && wl.parentElement.parentElement
    if (!t || !rowEl) return
    var n = document.createElement('div')
    n.setAttribute('data-agnote', '1')
    n.setAttribute('style', 'margin-right: 6px; border-left: 4px solid #E60041; padding: 2px 0 2px 12px; font-size: 12.5px; line-height: 1.45; font-weight: 600; white-space: pre-wrap')
    n.textContent = t
    rowEl.parentNode.insertBefore(n, rowEl.nextSibling)
  }
  function setVatTop(on) {
    vatTop = !!VAT && !!on; mem(TKEY, vatTop ? '1' : '')
    var c = $('agVatTop'); if (c) c.checked = vatTop
    var v = $('vatOn'); if (vatTop && v && v.checked) { v.checked = false; fire(v, 'change') }
    rerender()
  }

  function p1(page) {
    var ths = page.querySelectorAll('thead th')
    for (var i = 0; i < ths.length; i++) {
      var t = T(ths[i])
      if (/^КОЛ-ВО/.test(t)) ths[i].textContent = 'КОЛ-ВО'
      else if (/^ЦЕНА ЗА/.test(t)) ths[i].textContent = 'ЦЕНА, ₸'
    }
    var tr = page.querySelectorAll('tbody tr'), us = itemUnits(), k = 0
    for (var j = 0; j < tr.length; j++) {
      var td = tr[j].children
      if (td.length >= 5 && T(td[2])) { td[2].textContent = T(td[2]) + ' ' + (us[k] || ''); td[2].style.whiteSpace = 'nowrap'; k++ }
    }
    // плашки над таблицей: площадь — только если всё в м²; срок — если вписан; «Под ключ» — никогда
    var allM2 = us.length && us.every(function (u) { return u === 'м²' })
    var chip = function (label) { var l = leaf(page, label)[0]; return l ? l.parentElement : null }
    var grid = null
    ;[['площадь', !allM2], ['срок работ', !val('days')], ['эскиз, материалы, работа', true]].forEach(function (x) {
      var c = chip(x[0]); if (c) { grid = c.parentElement; if (x[1]) rm(c) }
    })
    if (grid && !grid.children.length) rm(grid)
    // условия: строки, которых человек не вписал
    var row = function (label) { var l = leaf(page, label)[0]; return l ? l.parentElement : null }
    rm(row('Эскиз'))
    if (!val('days')) rm(row('Срок выполнения'))
    if (!val('advance')) rm(row('Оплата'))
    if (!val('warranty')) rm(row('Гарантия'))
    if (!val('service')) leaf(page, 'Вид работ').forEach(function (l) { var v = l.nextElementSibling; if (v) v.textContent = '—' })
    // «В стоимость входит» — только строки человека
    var h = leaf(page, 'В стоимость входит')[0]
    if (h) {
      var box = h.parentElement, lines = incLines(), tpl = null
      Array.prototype.slice.call(box.children).forEach(function (c) { if (c !== h) { if (!tpl) tpl = c; rm(c) } })
      if (!lines.length) { var g = box.parentElement; rm(box); if (g) g.style.gridTemplateColumns = 'minmax(0, 1fr)' }
      else lines.forEach(function (t) {
        var n = tpl ? tpl.cloneNode(true) : document.createElement('div')
        var last = n.lastChild; if (last && last.nodeType === 3) last.textContent = t; else n.appendChild(document.createTextNode(t))
        box.appendChild(n)
      })
    }
  }

  function p2(page) {
    var cell = function (label) { var l = leaf(page, label)[0]; return l ? l.parentElement : null }
    rm(cell('Материалы'))
    if (!val('tech')) rm(cell('Техника'))
    if (!val('size')) rm(cell('Размер'))
    var g = null
    var grids = page.querySelectorAll('div')
    for (var i = 0; i < grids.length; i++) if (/repeat\(3/.test(grids[i].style.gridTemplateColumns || '') && !grids[i].children.length) g = grids[i]
    rm(g)
    var all = page.querySelectorAll('div')
    for (var j = 0; j < all.length; j++) if (/^Визуализация показывает идею/.test(T(all[j])) && !all[j].children.length) rm(all[j])
    if (!val('concept')) leaf(page, 'КОНЦЕПЦИЯ').forEach(rm)
    if (!val('desc')) leaf(page, 'Описание концепции').forEach(rm)
    // пустые окна под картинки — прячем
    var boxes = []
    page.querySelectorAll('div').forEach(function (b) { if (/height: (388|214)px/.test(b.getAttribute('style') || '')) boxes.push(b) })
    boxes.forEach(function (b) { if (!b.querySelector('img')) b.style.display = 'none' })
    if (boxes[1] && boxes[2] && boxes[1].style.display === 'none' && boxes[2].style.display === 'none' && boxes[1].parentElement) boxes[1].parentElement.style.display = 'none'
  }

  // ---------- форма: переключатель, единицы, «что входит» ----------
  function rerender() { var c = $('client'); if (c) c.dispatchEvent(new Event('input', { bubbles: true })) }
  function decorate() {
    var rows = document.querySelectorAll('#items .item')
    while (units.length < rows.length) units.push(own ? 'шт.' : 'м²')
    units.length = rows.length
    for (var i = 0; i < rows.length; i++) {
      var q = rows[i].querySelector('[data-f="qty"]'), p = rows[i].querySelector('[data-f="price"]')
      if (!q || !p) continue
      var ql = q.closest('label'), pl = p.closest('label'), sel = rows[i].querySelector('select.agunit')
      if (!ql.getAttribute('data-ag0')) { ql.setAttribute('data-ag0', ql.firstChild.textContent); pl.setAttribute('data-ag0', pl.firstChild.textContent) }
      ql.firstChild.textContent = own ? 'Количество' : ql.getAttribute('data-ag0')
      pl.firstChild.textContent = own ? 'Цена за единицу, ₸' : pl.getAttribute('data-ag0')
      if (own && !sel) {
        var lab = document.createElement('label'); lab.className = 'agunitl'; lab.appendChild(document.createTextNode('Единица'))
        sel = document.createElement('select'); sel.className = 'agunit'; sel.setAttribute('data-i', i)
        sel.innerHTML = UNITS.map(function (u) { return '<option>' + esc(u) + '</option>' }).join('')
        lab.appendChild(sel); ql.parentElement.appendChild(lab)
        ql.parentElement.classList.add('agrow3')
      }
      if (sel) { sel.value = units[i]; sel.setAttribute('data-i', i); sel.closest('label').hidden = !own }
    }
  }
  function setMode(o) {
    own = o; mem(MKEY, o ? 'own' : 'tpl')
    var bs = document.querySelectorAll('#agMode button')
    for (var i = 0; i < bs.length; i++) bs[i].setAttribute('aria-pressed', String((bs[i].getAttribute('data-m') === 'own') === o))
    var inc = $('agIncBox'); if (inc) inc.hidden = !o
    var hint = $('agHint'); if (hint) hint.hidden = !o
    if (o) {
      // заготовка «Художественная роспись стен · по утверждённому эскизу» — не своё, убираем, если её не трогали
      var rows = document.querySelectorAll('#items .item')
      if (rows.length === 1) {
        var n = rows[0].querySelector('[data-f="name"]'), s = rows[0].querySelector('[data-f="sub"]'), q = rows[0].querySelector('[data-f="qty"]')
        if (n && n.value === 'Художественная роспись стен' && s && s.value === 'по утверждённому эскизу' && q && !q.value) {
          n.value = ''; s.value = ''; n.dispatchEvent(new Event('input', { bubbles: true })); s.dispatchEvent(new Event('input', { bubbles: true }))
          units[0] = 'шт.'
        }
      }
      var ai = $('ai'); if (ai && ai.checked) { ai.checked = false; ai.dispatchEvent(new Event('change', { bubbles: true })) }
    }
    decorate(); rerender()
  }

  function mount() {
    var f = $('f'), items = $('items')
    if (!f || !items || $('agMode')) return
    var st = document.createElement('style')
    st.textContent = '#agMode{display:flex;gap:6px;margin:0 0 14px}#agMode button{flex:1;min-height:44px}' +
      '#kpgen #agMode button[aria-pressed="false"]{background:transparent;color:var(--fg)}' +
      '#kpgen .row.agrow3{grid-template-columns:1fr 1fr 1fr}#agHint{font-size:12.5px;color:var(--mut);margin:-6px 0 14px}' +
      '#kpgen .pagewrap tr:nth-child(even) td,#render tr:nth-child(even) td{background:transparent!important}' +   // тёмная тема места красила 2-ю строку таблицы КП
      '#agAsk textarea{min-height:64px}#agAsk .agbtns{display:flex;gap:8px;flex-wrap:wrap;margin-top:8px}#agAsk .agbtns button{flex:1 1 auto;min-height:44px}' +
      '#agAskOff{display:none;font-size:12.5px;color:var(--warn);margin:8px 0 0}#agAsk.off #agAskOff{display:block}' +
      '#agAskDone{font-size:12.5px;margin:8px 0 0;padding-left:18px}#agAskDone li{margin:2px 0}#agAskDone li.no{color:var(--warn)}' +
      '#agPhotos .agpbtns{display:flex;gap:8px;margin-top:8px}#agPhotos .agpbtns button{flex:1 1 auto}#agPhotoPages{display:contents}' +
      '#agNet{display:none;font-size:12.5px;border-radius:8px;padding:8px 10px;margin:0 0 12px;background:var(--warnbg);color:var(--warn)}#agNet.on{display:block}'
    document.head.appendChild(st)
    var box = document.createElement('div')
    box.innerHTML = '<div id="agNet" role="status">Нет сети. КП собирается и сохраняется на этом устройстве, цены — из последней загрузки.</div>' +
      '<div id="agMode" role="group" aria-label="Какое КП"><button type="button" data-m="tpl">Из расчёта</button><button type="button" data-m="own">Своё КП</button></div>' +
      '<p id="agHint" hidden>Свои позиции, единицы и цены. В КП попадёт только то, что вы впишете: шаблон, реквизиты и ваши фото — сами.</p>' +
      '<fieldset id="agAsk"><legend>Помощник: правки словами</legend>' +
      '<label>Напишите, что поменять в КП<textarea id="agAskText" rows="3" placeholder="например: добавь позицию «Роспись колонн» 4 шт. по 50 000, убери лист «О нас», срок 10 дней, ещё 2 фото"></textarea></label>' +
      '<div class="agbtns"><button type="button" id="agAskBtn">Применить</button><button type="button" class="ghost" id="agUndo" hidden>Вернуть как было</button></div>' +
      '<p id="agAskOff">Нет сети — помощник недоступен. Правьте поля вручную, PDF сохранится на устройстве.</p>' +
      '<div class="status" id="agAskStatus" role="status"></div><ul id="agAskDone" hidden></ul></fieldset>'
    var first = f.querySelector('fieldset')
    while (box.firstChild) f.insertBefore(box.firstChild, first)
    $('agMode').addEventListener('click', function (e) { var b = e.target.closest('button'); if (b) setMode(b.getAttribute('data-m') === 'own') })
    // «Что входит в стоимость» — после «Условий»
    var cond = $('coating') && $('coating').closest('fieldset')
    var inc = document.createElement('fieldset'); inc.id = 'agIncBox'; inc.hidden = true
    inc.innerHTML = '<legend>Что входит в стоимость</legend><label>По строке на пункт. Пусто — блока в КП не будет.<textarea id="agInc" rows="3" placeholder="например: доставка и монтаж"></textarea></label>'
    if (cond && cond.parentNode) cond.parentNode.insertBefore(inc, cond.nextSibling)
    // «НДС сверху» — рядом с «Цены с НДС 16%»; «Условия текстом» — в «Условиях» (HEAD 14.12, смета)
    var von = $('vatOn'), vl = von && von.closest('label')
    if (vl && VAT) {
      var tl = document.createElement('label'); tl.className = vl.className; tl.id = 'agVatTopL'
      tl.innerHTML = '<input type="checkbox" id="agVatTop"> Цены без НДС — НДС ' + VAT + '% сверху'
      vl.parentNode.insertBefore(tl, vl.nextSibling)
      $('agVatTop').checked = vatTop
      $('agVatTop').addEventListener('change', function () { setVatTop($('agVatTop').checked) })
      von.addEventListener('change', function () { if (von.checked && vatTop) setVatTop(false) })
      if (vatTop && von.checked) { von.checked = false; fire(von, 'change') }
    }
    var nb = document.createElement('label'); nb.id = 'agNoteL'
    nb.innerHTML = 'Условия текстом — под итогом КП, как напишете. Пусто — не будет.<textarea id="agNote" rows="3" placeholder="например: Работы выполняются «под ключ»… Гарантия 3 года… Аванс 50%"></textarea>'
    if (cond) cond.appendChild(nb)
    $('agNote').value = mem(NKEY)
    $('agNote').addEventListener('input', function () { mem(NKEY, $('agNote').value); rerender() })
    // «Ещё фото работ» — после «Фото наших работ»; лист «Фото работ» в превью — после трёх листов КП
    var works = $('w1') && $('w1').closest('fieldset')
    var ph = document.createElement('fieldset'); ph.id = 'agPhotos'
    ph.innerHTML = '<legend>Ещё фото работ</legend><p class="hint">Сколько угодно — встанут отдельным листом «Фото работ», целиком, без обрезки.</p>' +
      '<div class="upl" id="agPhotoSlots"></div><div class="agpbtns"><button type="button" class="ghost small" id="agPhotoMore">Добавить место под фото</button>' +
      '<button type="button" class="ghost small" id="agPhotoLess" hidden>Убрать последнее</button></div>'
    if (works && works.parentNode) { works.style.borderBottom = ''; works.parentNode.insertBefore(ph, works.nextSibling); ph.style.borderBottom = '0' }
    $('agPhotoMore').addEventListener('click', function () { setPhotos(extra.length + 1) })
    $('agPhotoLess').addEventListener('click', function () { setPhotos(extra.length - 1) })
    $('agPhotoSlots').addEventListener('change', function (e) {
      var inp = e.target; if (!inp.files || !inp.files[0]) return
      var i = +inp.getAttribute('data-agx')
      readImage(inp.files[0]).then(function (u) { extra[i] = u; drawPhotos(); rerender() })
    })
    var pages = $('pages')
    if (pages && !$('agPhotoPages')) { var pp = document.createElement('div'); pp.id = 'agPhotoPages'; pages.parentNode.insertBefore(pp, pages.nextSibling) }
    drawPhotos()
    $('agInc').value = mem(IKEY)
    $('agInc').addEventListener('input', function () { mem(IKEY, $('agInc').value); rerender() })
    items.addEventListener('change', function (e) { var s = e.target.closest('select.agunit'); if (s) { units[+s.getAttribute('data-i')] = s.value; rerender() } })
    items.addEventListener('click', function (e) { var b = e.target.closest('[data-del]'); if (b) units.splice(+b.getAttribute('data-del'), 1) }, true)
    new MutationObserver(decorate).observe(items, { childList: true })
    // картинки и поля p2 меняют, нужен ли второй лист
    document.querySelectorAll('#kpgen .upl input[type=file]').forEach(function (i) { i.addEventListener('change', function () { setTimeout(rerender, 300) }) })
    var net = function () {
      var off = navigator.onLine === false
      $('agNet').classList.toggle('on', off); $('agAsk').classList.toggle('off', off); $('agAskBtn').disabled = off
    }
    $('agAskBtn').addEventListener('click', ask)
    $('agAskText').addEventListener('keydown', function (e) { if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); ask() } })
    $('agUndo').addEventListener('click', undo)
    addEventListener('online', net); addEventListener('offline', net); net()
    var pdf = $('pdfBtn')
    // свой PDF из листов превью: в своём КП, когда лист убран или есть лист «Фото работ» (шаблонный PDF их не знает)
    if (pdf) pdf.addEventListener('click', function (e) {
      if (!own && !hidden.sketch && !hidden.about && !extra.some(Boolean) && !vatTop && !$('agNote').value.trim()) return
      e.stopImmediatePropagation(); e.preventDefault(); ownPdf()
    }, true)
    setMode(own)
  }

  // ---------- помощник: правки словами ----------
  var FIELDS = ['client', 'object', 'service', 'num', 'date', 'days', 'advance', 'warranty', 'valid', 'concept', 'desc', 'tech', 'size', 'var1', 'var2']
  var FLAGS = { coating: 'coating', signed: 'signed', vat: 'vatOn', ai: 'ai' }
  var NAMES = { client: 'заказчик', object: 'объект', service: 'вид работ', num: 'номер КП', date: 'дата КП', days: 'срок, дней', advance: 'предоплата, %',
    warranty: 'гарантия, мес.', valid: 'действует до', concept: 'концепция', desc: 'описание', tech: 'техника', size: 'размер стены', inc: 'что входит в стоимость',
    var1: 'вариант 1', var2: 'вариант 2', coating: 'защитное покрытие', signed: 'подпись и печать', vat: 'НДС', ai: 'метка «ИИ-концепт»',
    vatmode: 'НДС', note: 'условия текстом' }
  var VATMODES = { in: 'цены с НДС', top: 'цены без НДС, НДС сверху', none: 'без НДС' }
  var PAGES = { sketch: '«Эскиз и визуализация»', about: '«О нас»', photos: '«Фото работ»' }
  var snap = null
  var rows = function () { return document.querySelectorAll('#items .item') }
  var fire = function (el, ev) { el.dispatchEvent(new Event(ev, { bubbles: true })) }
  function readItems() {
    return Array.prototype.map.call(rows(), function (r, i) {
      var g = function (f) { var e = r.querySelector('[data-f="' + f + '"]'); return e ? e.value : '' }
      return { n: i + 1, name: g('name'), sub: g('sub'), qty: g('qty'), price: g('price'), variant: +g('variant') || 0, unit: units[i] || (own ? 'шт.' : 'м²') }
    })
  }
  function state() {
    var f = {}
    FIELDS.forEach(function (k) { f[k] = val(k) })
    f.inc = $('agInc') ? $('agInc').value : ''
    f.note = $('agNote') ? $('agNote').value : ''
    f.vatmode = vatTop ? 'top' : ($('vatOn') && $('vatOn').checked ? 'in' : 'none')
    Object.keys(FLAGS).forEach(function (k) { var e = $(FLAGS[k]); f[k] = !!(e && e.checked) })
    return { mode: own ? 'own' : 'tpl', fields: f, items: readItems(),
      pages: { sketch: !hidden.sketch, about: !hidden.about }, photos: extra.length, photos_uploaded: extra.filter(Boolean).length }
  }
  function setField(k, v) {
    if (k === 'inc' || k === 'note') { var t = $(k === 'inc' ? 'agInc' : 'agNote'); if (t) { t.value = v; fire(t, 'input') } return }
    if (k === 'vatmode') {
      if (v === 'top' && VAT) { setVatTop(true); return }
      setVatTop(false); var c0 = $('vatOn'); if (c0) { c0.checked = v === 'in'; fire(c0, 'change') } return
    }
    if (FLAGS[k]) { var c = $(FLAGS[k]); if (c) { c.checked = v === true || v === 'true'; fire(c, 'change') } return }
    var e = $(k); if (!e) return
    e.value = v; fire(e, 'input'); if (k === 'var1' || k === 'var2') fire(e, 'change')
  }
  function fillRow(i, it) {
    var r = rows()[i]; if (!r) return
    ;['name', 'sub', 'qty', 'price'].forEach(function (f) {
      if (it[f] === undefined || it[f] === null) return
      var e = r.querySelector('[data-f="' + f + '"]'); if (e) { e.value = String(it[f]); fire(e, 'input') }
    })
    if (it.variant !== undefined && it.variant !== null) { var v = r.querySelector('[data-f="variant"]'); if (v) { v.value = String(it.variant); fire(v, 'change') } }
    if (it.unit) { units[i] = it.unit; var s = r.querySelector('select.agunit'); if (s) s.value = it.unit }
  }
  function setCount(n) {   // строки позиций: добавить кнопкой «Добавить позицию», убрать — «Убрать» с конца
    var guard = 2 * Math.abs(n - rows().length) + 2
    while (rows().length < n && guard--) { var a = $('addItem'); if (!a || a.hidden) break; a.click() }
    while (rows().length > Math.max(1, n) && guard--) { var d = rows()[rows().length - 1].querySelector('[data-del]'); if (!d) break; d.click() }
  }
  function apply(ops) {
    var done = []
    ops.forEach(function (o) {
      if (o.op === 'mode') { setMode(o.value === 'own'); done.push(o.value === 'own' ? 'режим «Своё КП»' : 'режим «Из расчёта»') }
    })
    ops.forEach(function (o) {
      if (o.op === 'set') {
        setField(o.field, o.value)
        var shown = FLAGS[o.field] ? (o.value === 'true' ? 'да' : 'нет') : o.field === 'vatmode' ? VATMODES[o.value] : o.value === '' ? 'убрано' : o.value.length > 60 ? o.value.slice(0, 60) + '…' : o.value
        done.push((NAMES[o.field] || o.field) + ': ' + shown)
      } else if (o.op === 'clear_items') {
        var was0 = rows().length; setCount(1); fillRow(0, { name: '', sub: '', qty: '', price: '', variant: 0 }); done.push('позиции очищены (было ' + was0 + ')')
      } else if (o.op === 'add_item') {
        if (o.unit && o.unit !== 'м²' && !own) { setMode(true); done.push('режим «Своё КП» — в нём единицы кроме м²') }
        var free = -1, rs = readItems()
        if (rs.length === 1 && !rs[0].name && !rs[0].qty && !rs[0].price) free = 0   // пустая первая строка — заполняем её
        if (free < 0) { var before = rows().length; setCount(before + 1); if (rows().length === before) { done.push('× позиция «' + o.name + '» не добавилась — впишите вручную'); return } free = rows().length - 1 }
        fillRow(free, o)
        done.push('позиция ' + (free + 1) + ': ' + o.name + (o.qty ? ', ' + o.qty + ' ' + (o.unit || units[free] || '') : '') + (o.price ? ' по ' + o.price + ' ₸' : ''))
      } else if (o.op === 'edit_item') {
        fillRow(o.n - 1, o); done.push('позиция ' + o.n + ' изменена')
      } else if (o.op === 'remove_item') {
        var r = rows()[o.n - 1], del = r && r.querySelector('[data-del]')
        if (del) del.click(); else if (r) fillRow(o.n - 1, { name: '', sub: '', qty: '', price: '' })
        done.push('позиция ' + o.n + ' убрана')
      } else if (o.op === 'hide_page' || o.op === 'show_page') {
        setHidden(o.page, o.op === 'hide_page'); done.push((o.op === 'hide_page' ? 'убран лист ' : 'вернул лист ') + PAGES[o.page])
      } else if (o.op === 'photos') {
        var was = extra.length; setPhotos(o.count)
        done.push(o.count > was ? 'мест под фото: ' + o.count + ' — загрузите фото в «Ещё фото работ»' : 'мест под доп. фото: ' + o.count)
      }
    })
    decorate(); rerender()
    return done
  }
  function restore(s) {
    setMode(s.mode === 'own')
    setCount(s.items.length)
    s.items.forEach(function (it, i) { fillRow(i, it) })
    Object.keys(s.fields).forEach(function (k) { setField(k, s.fields[k]) })
    hidden = {}; if (!s.pages.sketch) hidden.sketch = 1; if (!s.pages.about) hidden.about = 1; mem(HKEY, Object.keys(hidden).join(','))
    extra = s.extra.slice(); drawPhotos()
    decorate(); rerender()
  }
  function undo() {
    if (!snap) return
    restore(snap); snap = null
    $('agUndo').hidden = true; $('agAskDone').hidden = true
    var st = $('agAskStatus'); st.className = 'status show ok'; st.textContent = 'Вернул как было.'
  }
  function base() { var m = location.pathname.match(/^\/api\/p\/[^/]+\/[^/]+/); return m ? m[0] : '' }
  async function ask() {
    var btn = $('agAskBtn'), st = $('agAskStatus'), list = $('agAskDone'), text = $('agAskText').value.trim()
    var say = function (k, t) { st.className = 'status show ' + k; st.textContent = t }
    if (navigator.onLine === false) { say('err', 'Нет сети — помощник недоступен. Правьте поля вручную.'); return }
    if (text.length < 2) { say('err', 'Напишите, что поменять.'); return }
    btn.disabled = true; say('ok', 'Думаю…'); list.hidden = true
    try {
      var cur = state()
      var r = await fetch(base() + '/_kp/assist', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text: text, state: cur }) })
      var d = await r.json().catch(function () { return {} })
      if (!r.ok) { say('err', d.offline ? 'Нет сети — помощник недоступен. Правьте поля вручную.' : (d.detail || 'Помощник не ответил. Попробуйте ещё раз.')); return }
      var s = JSON.parse(JSON.stringify(cur)); s.extra = extra.slice()
      var done = (d.ops || []).length ? apply(d.ops) : []
      if (done.length) { snap = s; $('agUndo').hidden = false; $('agAskText').value = '' }
      say(done.length ? 'ok' : 'err', d.reply || (done.length ? 'Готово.' : 'Ничего не поменял. Напишите иначе или поправьте вручную.'))
      list.innerHTML = done.map(function (t) { return '<li' + (t.charAt(0) === '×' ? ' class="no"' : '') + '>' + esc(t.replace(/^× /, '')) + '</li>' }).join('') +
        (d.rejected || []).map(function (t) { return '<li class="no">Не вписал — ' + esc(t) + '</li>' }).join('')
      list.hidden = !list.children.length
    } catch (e) {
      say('err', 'Нет связи с сервером — помощник недоступен. Правьте поля вручную.')
    } finally { btn.disabled = navigator.onLine === false }
  }

  // ---------- PDF своего КП: из готовых листов превью, без второго листа, если он пустой ----------
  function stat(kind, t) { var s = $('pdfStatus'); if (s) { s.className = 'status show ' + kind; s.textContent = t } }
  async function ownPdf() {
    var btn = $('pdfBtn'), old = btn.textContent
    btn.disabled = true; btn.textContent = 'Собираю PDF…'
    try {
      if (!window.html2canvas || !window.jspdf) throw new Error('Не загрузились модули PDF. Откройте КП один раз с интернетом.')
      if (document.fonts && document.fonts.ready) await document.fonts.ready
      rerender(); await new Promise(function (r) { setTimeout(r, 120) })
      var host = $('render') || document.body
      var pdf = new window.jspdf.jsPDF({ unit: 'px', format: [794, 1123], hotfixes: ['px_scaling'] }), n = 0
      var wraps = document.querySelectorAll('#pages .pagewrap, #agPhotoPages .pagewrap')
      for (var i = 0; i < wraps.length; i++) {
        if (wraps[i].getAttribute('data-agskip')) continue
        var src = wraps[i].querySelector('.pg > div'); if (!src) continue
        var el = document.createElement('div'); el.className = 'pgx'; el.appendChild(src.cloneNode(true)); host.appendChild(el)
        await Promise.all(Array.prototype.map.call(el.querySelectorAll('img'), function (im) { return im.complete ? 0 : new Promise(function (r) { im.onload = im.onerror = r }) }))
        var c = await window.html2canvas(el.firstChild, { scale: 2, backgroundColor: '#ffffff', useCORS: true, logging: false })
        if (n++) pdf.addPage([794, 1123])
        pdf.addImage(c.toDataURL('image/jpeg', 0.92), 'JPEG', 0, 0, 794, 1123)
        host.removeChild(el)
      }
      var dt = val('date').split('-').reverse().join('.')
      var name = ('КП ARTGAME ' + (val('num') ? '№' + val('num') + ' ' : '') + val('client') + ' ' + dt).replace(/[\\/:*?"<>|]+/g, ' ').replace(/\s+/g, ' ').trim() + '.pdf'
      var dl = window.claude && await window.claude.use('downloads')
      var res = await dl.save({ filename: name, data: pdf.output('blob') })
      stat('ok', res && res.status === 'delivered' ? 'Файл передан.' : 'Готово: «' + name + '» сохранён в «Загрузки».')
    } catch (e) {
      stat('err', 'Не удалось сохранить PDF: ' + (e && e.message ? e.message : e))
    } finally { btn.disabled = false; btn.textContent = old }
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount); else mount()
})()

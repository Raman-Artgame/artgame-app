"""«Как тебе платят» (HEAD 05.12): схема и пример из «Значений», без цифр в коде."""
from artgame import payrules

# снимок листа «Значения» на 05.12.2026 (только нужные ключи)
V = {"shift.hours": 10, "pay.artist.shift": 15000, "pay.artist.hour": 1500, "pay.chief.shift": 20000, "pay.chief.hour": 2000,
     "pay.chief.min_month": 150000, "pay.promo.chief": 30000, "pay.night": 10, "pay.night.from": "22:00", "pay.night.to": "6:00",
     "pay.trip_food": 3000, "pay.reels": 5000, "pay.reels.max": 10, "pay.final_day": 5,
     "pay.print.operator": 10000, "pay.print.operator_exam": 15000, "print.plan_per_shift": 18, "pay.print.bonus_step_m2": 5,
     "pay.print.bonus_operator": 1000, "pay.print.operator.workshop_hour": 1000,
     "pay.mop.salary": 200000, "pay.mop.step1.from": 2000000, "pay.mop.step1.pct": 3, "pay.mop.step2.from": 7000000,
     "pay.mop.step2.pct": 4, "pay.mop.step3.from": 15000000, "pay.mop.step3.pct": 5, "pay.mop.bonus_plan": 100000, "vat": 16,
     "pay.design.lead.month": 300000, "pay.design.norm_units": 15, "pay.design.unit_over": 10000, "pay.design.catalog": 5000,
     "pay.design.ext_pct": 30, "pay.design.ext_own_pct": 40, "design.unit.xs": 0.5, "design.unit.s": 1, "design.unit.m": 2,
     "design.unit.l": 4, "design.unit.xl": 8, "pay.design_assistant.month": 150000}
CH = {"pay.artist.shift": "03.11.2026", "pay.design.norm_units": "", "shift.hours": "03.11.2026", "pay.chief.min_month": "03.11.2026"}


def nb(s):
    return s.replace(" ", " ")


def test_artist_example():
    r = payrules.build("artist", V, CH)
    assert nb(r["example"]["total"]) == "309 000 ₸"   # 20 × 15 000 + 6 ч × 1 500
    assert r["asof"] == "03.11.2026" and not r["missing"]


def test_chief_minimum():
    r = payrules.build("lead_artist", V, CH)
    assert any("минимум" in s for s in r["scheme"])
    assert nb(r["example"]["total"]) == "150 000 ₸"   # 3 смены × 20 000 = 60 000 → доплата до минимума


def test_print_bonus():
    r = payrules.build("print_operator", V)
    assert nb(r["example"]["total"]) == "12 000 ₸"   # 30 м²: сверх плана 12 → 2 шага × 1 000


def test_mop_step2():
    r = payrules.build("mop", V)
    assert nb(r["example"]["total"]) == "520 000 ₸"   # 8 млн без НДС × 4% + оклад


def test_lead_designer_units():
    r = payrules.build("lead_designer", V)
    assert nb(r["example"]["total"]) == "340 000 ₸"   # 19 ед., сверх нормы 4 × 10 000


def test_missing_key_named_not_invented():
    v = {k: x for k, x in V.items() if k != "pay.design.unit_over"}
    r = payrules.build("lead_designer", v)
    assert "pay.design.unit_over" in r["missing"] and r["example"] is None



def test_api_own_role_head_any(client):
    """Сотрудник — только своя роль; HEAD — любая, с личной ставкой человека."""
    from psycopg.types.json import Jsonb
    from artgame import db
    from conftest import hdr
    with db.pool.connection() as c:
        c.execute("INSERT INTO constants_versions (checksum, values) VALUES (%s, %s)",
                  ("t", Jsonb({k: {"value": str(v), "status": "Утверждено", "who": "head", "changed": CH.get(k, "")} for k, v in V.items()})))
    client.post("/api/register", json={"full_name": "HEAD"}, headers=hdr(1000))
    pid = client.post("/api/register", json={"full_name": "Глеб"}, headers=hdr(7000)).json()["id"]
    client.post(f"/api/people/{pid}", json={"role_code": "lead_designer", "zones": ["design"]}, headers=hdr(1000))
    r = client.get("/api/payrules?role=lead_designer", headers=hdr(7000)).json()
    assert nb(r["example"]["total"]) == "340 000 ₸" and r["asof"]
    assert client.get("/api/payrules?role=mop", headers=hdr(7000)).status_code == 403
    assert client.get("/api/payrules?role=head", headers=hdr(1000)).status_code == 404
    client.post(f"/api/people/{pid}", json={"hour_rate": 1500}, headers=hdr(1000))
    h = client.get(f"/api/payrules?role=lead_designer&person_id={pid}", headers=hdr(1000)).json()
    assert "1 500" in nb(h["personal"])

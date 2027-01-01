"""Смена должности с даты (HEAD 22.12): план в role_changes, роль меняется сама в нужный день.

Ставка смены — по роли на день смены: смена за декабрь, внесённая в январе, идёт по прежней должности, а смена, начатая
1 января до срабатывания таймера, — уже по новой. Месячный минимум — по должности на последний день месяца.
"""
from datetime import date, datetime

from . import db


def _today() -> date:
    from .finance import TZ
    return datetime.now(TZ).date()


def role_on(conn, person_id: int | None, day: date, role: str | None) -> str | None:
    """Какой была (будет) роль `role` этого человека в день day. Вторую роль, которой планы не касаются, не меняет."""
    if not person_id or not role:
        return role
    rows = conn.execute("""SELECT from_role, to_role, from_date, applied_at FROM role_changes
                           WHERE person_id=%s AND status='active' ORDER BY from_date""", (person_id,)).fetchall()
    for c in reversed(rows):   # назад во времени: повышение ещё не наступило — прежняя роль
        if c["applied_at"] and day < c["from_date"] and role == c["to_role"]:
            role = c["from_role"]
    for c in rows:             # вперёд: день уже наступил (или наступит), а роль в «Команде» ещё старая
        if not c["applied_at"] and day >= c["from_date"] and role == c["from_role"]:
            role = c["to_role"]
    return role


def own_hour(pe: dict, started_at: datetime):
    """Личная ставка в час на день смены: до повышения — прежняя, после — та, что стоит в «Команде» (обычно пусто: ставка роли)."""
    from .finance import TZ
    until = pe.get("past_hour_until")
    if until and started_at.astimezone(TZ).date() < until:
        return pe["past_hour_rate"]
    return pe["hour_rate"]


def cancel_pending(conn, person_id: int, role: str) -> None:
    """HEAD сам сменил роль в «Команде» — запланированное больше не действует. Кроме наступившего плана на эту же роль:
    его доведёт apply_due (смены с даты плана, личная ставка, порядок выплат)."""
    conn.execute("UPDATE role_changes SET status='cancelled' WHERE person_id=%s AND status='active' AND applied_at IS NULL "
                 "AND NOT (to_role=%s AND from_date <= %s)", (person_id, role, _today()))


def apply_due(conn, today: date | None = None) -> int:
    """Применить наступившие планы. Повторный вызов ничего не меняет."""
    from .finance import GROUP, SALARY_ROLE
    n = 0
    for c in conn.execute("""SELECT * FROM role_changes WHERE status='active' AND applied_at IS NULL AND from_date <= %s
                             ORDER BY from_date, id FOR UPDATE SKIP LOCKED""", (today or _today(),)).fetchall():
        pid, to = c["person_id"], c["to_role"]
        pe = conn.execute("SELECT role_code, hour_rate FROM people WHERE id=%s FOR UPDATE", (pid,)).fetchone()
        if pe["role_code"] not in (c["from_role"], to):   # роль третья — HEAD решил иначе; уже новая — досчитать смены и выплаты
            conn.execute("UPDATE role_changes SET status='cancelled' WHERE id=%s", (c["id"],))
            continue
        conn.execute("""UPDATE people SET role_code=%s, extra_roles=array_remove(extra_roles, %s), updated_at=now() WHERE id=%s""", (to, to, pid))
        conn.execute("""UPDATE people SET acting_role=NULL, acting_since=NULL, acting_promo=NULL, acting_note=NULL
                        WHERE id=%s AND acting_role=%s""", (pid, to))
        if pe["hour_rate"]:
            conn.execute("UPDATE people SET past_hour_rate=hour_rate, past_hour_until=%s, hour_rate=NULL WHERE id=%s", (c["from_date"], pid))
        shifts = conn.execute("""UPDATE shifts SET role_code=%s WHERE person_id=%s AND role_code=%s AND status <> 'cancelled'
                                 AND (started_at AT TIME ZONE 'Asia/Almaty')::date >= %s RETURNING id""",
                              (to, pid, c["from_role"], c["from_date"])).fetchall()
        payee = None
        if c["from_role"] == "support" and to not in SALARY_ROLE:   # саппортам платят по понедельникам, художникам — за месяц
            payee = conn.execute("""UPDATE fin_payees SET grp=%s, pay_rule='month' WHERE person_id=%s AND pay_rule='weekly' AND scheme='shifts'
                                    RETURNING id""", (GROUP.get(to, "core"), pid)).fetchone()
        conn.execute("UPDATE role_changes SET applied_at=now() WHERE id=%s", (c["id"],))
        db.audit(conn, None, "role_change", "people", pid,
                 {"from": c["from_role"], "to": to, "date": str(c["from_date"]), "note": c["note"], "shifts": [s["id"] for s in shifts],
                  "hour_rate_was": float(pe["hour_rate"]) if pe["hour_rate"] else None, "pay_rule": "weekly → month" if payee else None})
        n += 1
    return n

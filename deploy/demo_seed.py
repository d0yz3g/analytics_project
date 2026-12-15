#!/usr/bin/env python3
"""Ч14: демо-аккаунты для защиты и дымовой сценарий по одному адресу. Только стандартная библиотека Python 3.10+.

Что делает для каждого набора Ч4 (data/sets/<набор>):
  регистрация (или вход, если аккаунт уже есть) → компания (company.json) → анкета (profile.json)
  → предпросмотр и загрузка всех файлов upload/ с опросом статуса → карта категорий (category_map.json)
  → проверка: показатели, отклонения, колесо, авто-диагностики; с --smoke ещё ручная диагностика по внесённой
    проблеме (ground_truth.json) и отчёт (verification.ok), прогноз, ТРИЗ, страницы фронтенда на том же адресе.

Примеры (из корня репозитория):
  python deploy/demo_seed.py --base https://pulse-xxxx.onrender.com --sets agency coffee
  python deploy/demo_seed.py --base http://localhost:10000 --sets agency --smoke --reset
  python deploy/demo_seed.py --base https://pulse-xxxx.onrender.com --wake-only      # только разбудить сервис

Пароль демо-аккаунтов: --password или переменная DEMO_PASSWORD (по умолчанию генерируется и печатается один раз).
Логины: demo-<набор>@pulse.demo (меняются через --email-domain). Итог пишется в deploy/demo_accounts.local.json
(файл в .gitignore — пароль не попадает в репозиторий).
"""
from __future__ import annotations

import argparse
import http.cookiejar
import json
import os
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API = "/api/v1"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class ApiFail(RuntimeError):
    pass


class _LocalhostSecurePolicy(http.cookiejar.DefaultCookiePolicy):
    """Как браузеры: cookie с флагом Secure отправляется и на http://localhost (локальная проверка боевого режима)."""

    def return_ok_secure(self, cookie, request):
        host = urllib.parse.urlsplit(request.get_full_url()).hostname
        return host in ("localhost", "127.0.0.1", "::1") or super().return_ok_secure(cookie, request)


class Client:
    """Клиент с cookie-сессией (как браузер): httpOnly-cookie pulse_session ставит сервер."""

    def __init__(self, base: str, timeout: float = 180):
        self.base = base.rstrip("/")
        self.timeout = timeout
        self.jar = http.cookiejar.CookieJar(policy=_LocalhostSecurePolicy())
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def raw(self, method: str, path: str, body: bytes | None = None, ctype: str | None = None) -> tuple[int, bytes, object]:
        req = urllib.request.Request(self.base + path, data=body, method=method)
        if ctype:
            req.add_header("Content-Type", ctype)
        req.add_header("Accept", "application/json, text/html")
        try:
            with self.opener.open(req, timeout=self.timeout) as r:
                return r.status, r.read(), r.headers
        except urllib.error.HTTPError as e:
            return e.code, e.read(), e.headers or {}

    def call(self, method: str, path: str, json_body=None, files=None, data=None, ok=(200, 201, 202, 204)):
        body, ctype = None, None
        if files is not None:
            body, ctype = multipart(files, data or {})
        elif json_body is not None:
            body, ctype = json.dumps(json_body, ensure_ascii=False).encode(), "application/json"
        st, raw, _ = self.raw(method, API + path, body, ctype)
        val = json.loads(raw) if raw else None
        if st not in ok:
            raise ApiFail(f"{method} {path} → {st}: {raw[:400].decode(errors='replace')}")
        return st, val


def multipart(files: dict, data: dict) -> tuple[bytes, str]:
    b = "----pulse" + uuid.uuid4().hex
    out = bytearray()
    for k, v in data.items():
        out += f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n'.encode() + str(v).encode() + b"\r\n"
    for k, (name, content, ct) in files.items():
        out += (f'--{b}\r\nContent-Disposition: form-data; name="{k}"; filename="{name}"\r\n'
                f"Content-Type: {ct}\r\n\r\n").encode() + content + b"\r\n"
    out += f"--{b}--\r\n".encode()
    return bytes(out), f"multipart/form-data; boundary={b}"


def log(msg: str) -> None:
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def wake(c: Client, limit: float) -> float:
    """Будит сервис: бесплатный Render просыпается около минуты, Neon — доли секунды. Возвращает секунды ожидания."""
    t0 = time.time()
    last = ""
    while time.time() - t0 < limit:
        try:
            st, raw, hdr = c.raw("GET", API + "/health")
            if st == 200 and raw.startswith(b"{"):
                h = json.loads(raw)
                log(f"сервис отвечает: {h} за {time.time() - t0:.0f} с")
                return time.time() - t0
            last = f"{st} {hdr.get('Content-Type', '')}"
        except Exception as e:  # noqa: BLE001 — сеть, таймаут, пока сервис просыпается
            last = e.__class__.__name__
        time.sleep(5)
    raise ApiFail(f"сервис не проснулся за {limit:.0f} с (последний ответ: {last})")


def file_part(path: Path) -> dict:
    return {"file": (path.name, path.read_bytes(), "text/csv" if path.suffix == ".csv" else XLSX)}


def poll(c: Client, upload_id: str, limit: float) -> dict:
    t0 = time.time()
    while True:
        _, rep = c.call("GET", f"/uploads/{upload_id}")
        if rep["status"] != "processing":
            return rep
        if time.time() - t0 > limit:
            raise ApiFail(f"загрузка {upload_id} не завершилась за {limit:.0f} с")
        time.sleep(2)


def login_or_register(c: Client, email: str, password: str, reset: bool) -> bool:
    """True — аккаунт новый. При --reset существующий аккаунт удаляется и создаётся заново."""
    st, _ = c.call("POST", "/auth/login", {"email": email, "password": password}, ok=(200, 401, 422))
    if st == 200 and reset:
        c.call("DELETE", "/account")
        log(f"{email}: старый аккаунт удалён (--reset)")
    elif st == 200:
        return False
    c.call("POST", "/auth/register", {"email": email, "password": password})
    return True


def seed_set(c: Client, sets: Path, gt: dict, set_id: str, email: str, password: str, reset: bool,
             smoke: bool, upload_limit: float) -> dict:
    st = next(s for s in gt["sets"] if s["set_id"] == set_id)
    root = sets / set_id
    t_set = time.time()
    timings: dict[str, float] = {}
    new = login_or_register(c, email, password, reset)
    # Ч12 фиксирует транзакцию уже после отправки ответа (FastAPI ≥ 0.118, зависимость get_db с yield) — на 0,1 CPU
    # следующий запрос изредка не видит только что созданного пользователя. Запрос к Ч12: Depends(get_db, scope="function").
    for _ in range(10):
        st_me, me = c.call("GET", "/auth/me", ok=(200, 401))
        if st_me == 200:
            break
        time.sleep(1)
    else:
        raise ApiFail(f"{email}: после регистрации /auth/me → 401")
    if me["has_company"] and not new:
        _, cov = c.call("GET", "/data/coverage")
        if cov["sales"] and cov["money"]:
            log(f"{set_id}: аккаунт {email} уже с данными ({cov['sales']['rows']} строк продаж) — пропуск загрузки")
            return {"set_id": set_id, "email": email, "skipped": True}
        raise ApiFail(f"{email}: компания есть, но данных нет — запустите с --reset")

    comp = json.loads((root / "company.json").read_text(encoding="utf-8"))
    c.call("POST", "/company", {k: comp[k] for k in ("name", "industry", "currency", "timezone", "opening_balance",
                                                      "opening_balance_date") if k in comp})
    prof = json.loads((root / "profile.json").read_text(encoding="utf-8"))
    c.call("PUT", "/profile/answers", {"answers": prof["answers"]})
    log(f"{set_id}: компания и анкета готовы")

    maps = st["files"].get("column_mapping") or {}
    for f in st["files"]["upload"]:
        path = sets / f["file"]
        t0 = time.time()
        _, pv = c.call("POST", "/uploads/preview", files=file_part(path), data={"kind": f["kind"]})
        mapping = (json.loads((sets / maps[f["kind"]]).read_text(encoding="utf-8")) if f["kind"] in maps
                   else pv["suggested_mapping"])
        code, rep = c.call("POST", "/uploads", files=file_part(path), data={"column_mapping": json.dumps(mapping, ensure_ascii=False)})
        if code != 202:
            raise ApiFail(f"{path.name}: ожидался 202, пришло {code} {rep.get('status')}")
        t_acc = time.time() - t0
        rep = poll(c, rep["upload_id"], upload_limit)
        if rep["status"] != "done":
            raise ApiFail(f"{path.name}: {rep['status']} — {rep.get('error_message_ru') or rep.get('summary_ru')}")
        timings[path.name] = round(time.time() - t0, 1)
        log(f"{set_id}: {path.name} — {rep['rows_loaded']} строк, приём {t_acc:.1f} с, всего {timings[path.name]} с")

    t0 = time.time()
    cmap = json.loads((root / "category_map.json").read_text(encoding="utf-8"))
    c.call("PUT", "/category-map", {"entries": cmap})
    timings["category_map"] = round(time.time() - t0, 1)
    log(f"{set_id}: карта категорий ({len(cmap)}), пересчёт {timings['category_map']} с")

    _, cov = c.call("GET", "/data/coverage")
    _, inds = c.call("GET", "/indicators")
    _, anomalies = c.call("GET", "/anomalies")
    _, diags = c.call("GET", "/diagnoses")
    _, wheel = c.call("GET", "/wheel/snapshots/latest")
    assert cov["sales"]["rows"] == st["rows"]["sales"] and cov["money"]["rows"] == st["rows"]["money"], cov
    assert wheel["kind"] == "full" and len(wheel["axes"]) == 9
    result = {"set_id": set_id, "email": email, "rows": st["rows"], "indicators": len(inds),
              "anomalies": len(anomalies), "auto_diagnoses": sum(d["trigger"] == "auto" for d in diags),
              "timings_s": timings}

    if smoke:
        problems = [p for p in gt["problems"] if p["problem_id"] in st["problem_ids"]]
        checked = []
        for pr in problems:
            req = {"problem_type": pr["problem_type"], "period": pr["period"],
                   "baseline_kind": pr["primary_baseline"]["baseline_kind"]}
            exp = pr["expected"]["anomaly"]
            hit = [a for a in anomalies if (a["indicator_key"], a["period"], a["direction"]) ==
                   (exp["indicator_key"], exp["period"], exp["direction"])]
            if hit:
                req["anomaly_id"] = hit[0]["anomaly_id"]
            t0 = time.time()
            _, dg = c.call("POST", "/diagnoses", req)
            _, rep = c.call("GET", f"/diagnoses/{dg['diagnosis_id']}/report")
            tgt = pr["expected"]["hot_spot"]
            first = next((h["member"] for h in dg["hot_spots"] if h["dimension"] == tgt["dimension"]), None)
            assert rep["verification"]["ok"] is True, rep["verification"]
            assert dg["assessment"]["status"] == "confirmed" and first == tgt["member"], (dg["assessment"]["status"], first)
            checked.append({"problem_id": pr["problem_id"], "diagnosis_s": round(time.time() - t0, 1)})
            log(f"{set_id}: диагностика {pr['problem_type']} {pr['period']} — подтверждена, «{first}» первая; отчёт сверен")
        for key in ("revenue", "cash_balance"):
            c.call("GET", f"/forecast?key={key}")
        _, triz = c.call("GET", f"/wheel/snapshots/{wheel['snapshot_id']}/triz")
        result.update(manual_diagnoses=checked, triz=len(triz))
    result["total_s"] = round(time.time() - t_set, 1)
    return result


def check_frontend(c: Client) -> None:
    """Фронтенд на том же адресе: index.html на маршрутах SPA, ресурсы сборки, ApiError под /api."""
    for p in ("/", "/login", "/diagnosis"):
        st, raw, hdr = c.raw("GET", p)
        assert st == 200 and b'<div id="root">' in raw, (p, st, raw[:200])
    import re
    js = re.search(rb'src="(/assets/[^"]+\.js)"', c.raw("GET", "/")[1])
    assert js, "в index.html нет /assets/*.js"
    st, _, hdr = c.raw("GET", js.group(1).decode())
    assert st == 200 and "immutable" in hdr.get("Cache-Control", ""), (st, hdr)
    st, raw, _ = c.raw("GET", API + "/docs")
    assert st == 404 and json.loads(raw)["error"]["code"] == "not_found"
    log("фронтенд: index.html на маршрутах SPA, ресурсы с кэшем, /api/v1/docs закрыт — ок")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", required=True, help="адрес сервиса, например https://pulse-xxxx.onrender.com")
    ap.add_argument("--sets", nargs="+", default=["agency", "coffee"], help="наборы Ч4 (по умолчанию agency coffee)")
    ap.add_argument("--data", default=str(ROOT / "data" / "sets"), help="папка наборов Ч4")
    ap.add_argument("--password", default=os.environ.get("DEMO_PASSWORD"))
    ap.add_argument("--email-domain", default="pulse.demo")
    ap.add_argument("--reset", action="store_true", help="удалить существующие демо-аккаунты и создать заново")
    ap.add_argument("--smoke", action="store_true", help="плюс ручная диагностика, отчёт, прогноз, ТРИЗ, фронтенд")
    ap.add_argument("--wake-only", action="store_true", help="только разбудить сервис и выйти")
    ap.add_argument("--wake-timeout", type=float, default=240)
    ap.add_argument("--upload-timeout", type=float, default=1800, help="предел ожидания одной загрузки, с")
    ap.add_argument("--out", default=str(ROOT / "deploy" / "demo_accounts.local.json"))
    a = ap.parse_args()

    c = Client(a.base)
    waited = wake(c, a.wake_timeout)
    if a.wake_only:
        return 0
    if a.smoke:
        check_frontend(c)
    sets = Path(a.data)
    gt = json.loads((sets / "ground_truth.json").read_text(encoding="utf-8"))
    password = a.password or secrets.token_urlsafe(12)
    out = {"base": a.base, "woke_in_s": round(waited, 1), "password": password, "accounts": []}
    for s in a.sets:
        cl = Client(a.base)                       # своя cookie-сессия на аккаунт
        email = f"demo-{s}@{a.email_domain}"
        out["accounts"].append(seed_set(cl, sets, gt, s, email, password, a.reset, a.smoke, a.upload_timeout))
    Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    log(f"готово: {', '.join(x['email'] for x in out['accounts'])}; пароль: {password}; итог — {a.out}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ApiFail, AssertionError) as e:
        log(f"ОШИБКА: {e}")
        sys.exit(1)

"""System tests. Run from project root:   python -m pytest tests -q     (pip install pytest httpx)
Uses a temporary database so your real data is not touched."""
import os
import tempfile

_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


def login(c, email, pw):
    r = c.post("/api/login", json={"email": email, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["token"]}


def test_full_flow():
    with TestClient(app) as c:
        # --- authentication -------------------------------------------------
        assert c.post("/api/login", json={"email": "guru@diagno.my", "password": "wrong"}).status_code == 401
        assert c.get("/api/classes").status_code == 401  # not logged in
        t1 = login(c, "guru@diagno.my", "guru123")
        t2 = login(c, "guru2@diagno.my", "guru123")
        adm = login(c, "admin@diagno.my", "admin123")

        # --- RBAC -----------------------------------------------------------
        c1 = c.get("/api/classes", headers=t1).json()
        c2 = c.get("/api/classes", headers=t2).json()
        assert {x["name"] for x in c1} == {"4A", "4B"} and {x["name"] for x in c2} == {"4C"}
        assert len(c.get("/api/classes", headers=adm).json()) == 3
        a_id = c1[0]["id"]
        assert c.get(f"/api/classes/{a_id}/students", headers=t2).status_code == 403
        assert c.get("/api/users", headers=t1).status_code == 403
        assert c.get("/api/users", headers=adm).status_code == 200

        # --- CRUD: students -------------------------------------------------
        r = c.post(f"/api/classes/{a_id}/students", headers=t1, json={"name": "Test Pelajar", "matric": "T001", "gender": "Male"})
        assert r.status_code == 201
        sid = r.json()["id"]
        assert c.post(f"/api/classes/{a_id}/students", headers=t1, json={"name": "Dup", "matric": "T001"}).status_code == 400
        assert c.put(f"/api/students/{sid}", headers=t1, json={"name": "Test Pelajar Baru", "matric": "T001"}).json()["name"] == "Test Pelajar Baru"
        assert c.post(f"/api/classes/{a_id}/students", headers=t1, json={"name": "A"}).status_code == 422  # validation

        # --- CRUD: marks ----------------------------------------------------
        bad = c.post(f"/api/students/{sid}/marks", headers=t1, json={"assessment": "Quiz 2", "scores": {"algebra": 150}})
        assert bad.status_code == 422
        ok = c.post(f"/api/students/{sid}/marks", headers=t1, json={"assessment": "Quiz 2", "scores": {
            "algebra": 30, "geometri": 35, "pecahan": 60, "statistik": 55, "nombor": 70, "trigonometri": 28, "persamaan": 40, "nisbah": 52}})
        assert ok.status_code == 200
        assert c.get(f"/api/students/{sid}/marks", headers=t1).json()[0]["scores"]["algebra"] == 30

        # --- CSV upload -----------------------------------------------------
        csv = ("student_name,matric,algebra,geometri,pecahan,statistik,nombor,trigonometri,persamaan,nisbah\n"
               "CSV Murid,CSV01,40,45,50,55,60,65,70,75\nBad Murid,CSV02,abc,1,1,1,1,1,1,1\nOut Murid,CSV03,120,1,1,1,1,1,1,1\n")
        r = c.post(f"/api/classes/{a_id}/upload-csv", headers=t1, files={"file": ("m.csv", csv, "text/csv")}, data={"assessment": "Quiz 3"})
        assert r.status_code == 200 and r.json()["imported"] == 1 and len(r.json()["errors"]) == 2, r.text
        assert c.post(f"/api/classes/{a_id}/upload-csv", headers=t1, files={"file": ("m.csv", "a,b\n1,2\n", "text/csv")}).status_code == 400
        assert c.post(f"/api/classes/{a_id}/upload-csv", headers=t1, files={"file": ("m.txt", csv, "text/plain")}).status_code == 400
        assert c.get("/api/template.csv").status_code == 200

        # --- AI analysis ----------------------------------------------------
        assert c.get(f"/api/classes/{a_id}/analysis", headers=t1).json() is None
        assert c.post(f"/api/classes/{a_id}/reports/class", headers=t1).status_code == 400  # needs analysis first
        r = c.post(f"/api/classes/{a_id}/analyze", headers=t1)
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["n_analysed"] >= 29 and len(d["students"][0]["topics"]) == 8
        assert all(0 <= v["prob"] <= 1 for s in d["students"] for v in s["topics"].values())
        mine = next(s for s in d["students"] if s["student_id"] == sid)
        assert "algebra" in mine["weak_topics"]  # scores of 30 in algebra must be flagged
        assert mine["topics"]["algebra"]["factors"], "SHAP factors should be present for a weak topic"

        # --- PDF reports ----------------------------------------------------
        r = c.post(f"/api/students/{sid}/reports", headers=t1)
        assert r.status_code == 201, r.text
        rid = r.json()["id"]
        pdf = c.get(f"/api/reports/{rid}/download", headers=t1)
        assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
        assert c.get(f"/api/reports/{rid}/download", headers=t2).status_code == 403
        r2 = c.post(f"/api/classes/{a_id}/reports/class", headers=t1)
        assert r2.status_code == 201, r2.text
        assert c.get(f"/api/reports/{r2.json()['id']}/download", headers=t1).content[:4] == b"%PDF"
        assert len(c.get("/api/reports", headers=t1).json()) == 2
        assert c.delete(f"/api/reports/{rid}", headers=t1).status_code == 200

        # --- dashboard / model info / admin --------------------------------
        dash = c.get("/api/dashboard", headers=t1).json()
        assert dash["n_classes"] == 2 and dash["n_analysed"] >= 29
        assert 0 < c.get("/api/model-info", headers=t1).json()["overall"]["accuracy"] <= 1
        u = c.post("/api/users", headers=adm, json={"name": "Cikgu Baru", "email": "baru@diagno.my", "password": "baru123", "role": "teacher"})
        assert u.status_code == 201
        assert c.post("/api/users", headers=adm, json={"name": "Dup", "email": "baru@diagno.my", "password": "baru123"}).status_code == 400
        uid = u.json()["id"]
        c.put(f"/api/users/{uid}", headers=adm, json={"name": "Cikgu Baru", "email": "baru@diagno.my", "role": "teacher", "active": False})
        assert c.post("/api/login", json={"email": "baru@diagno.my", "password": "baru123"}).status_code == 403  # deactivated
        assert c.delete(f"/api/users/{uid}", headers=adm).status_code == 200
        assert len(c.get("/api/logs", headers=adm).json()) > 5

        # --- delete student + class ----------------------------------------
        assert c.delete(f"/api/students/{sid}", headers=t1).status_code == 200
        assert c.delete(f"/api/classes/{a_id}", headers=t1).status_code == 200
        assert c.get(f"/api/classes/{a_id}/students", headers=t1).status_code == 404


def test_public_endpoints_and_rate_limit():
    with TestClient(app) as c:
        assert c.get("/api/health").json() == {"status": "ok"}
        cfg = c.get("/api/public-config").json()
        assert cfg["production"] is False and cfg["demo_logins"] is True
        for _ in range(8):  # 8 wrong passwords lock this email for a while
            assert c.post("/api/login", json={"email": "nobody@diagno.my", "password": "x"}).status_code == 401
        assert c.post("/api/login", json={"email": "nobody@diagno.my", "password": "x"}).status_code == 429
        assert c.get("/api/health").headers["x-content-type-options"] == "nosniff"


def test_expert_review():
    with TestClient(app) as c:
        t1 = login(c, "guru@diagno.my", "guru123")
        adm = login(c, "admin@diagno.my", "admin123")
        d = c.get("/api/review/profiles", headers=t1).json()
        assert d["total"] == 40 and d["done"] == 0
        assert "prob" not in str(d) and "ai" not in d["profiles"][0]  # blind review: no AI output is sent
        p0 = d["profiles"][0]
        assert c.post(f"/api/review/profiles/{p0['id']}", headers=t1, json={"attention": ["algebra", "bogus"]}).status_code == 422
        assert c.post("/api/review/profiles/99999", headers=t1, json={"attention": []}).status_code == 404
        assert c.get("/api/review/results", headers=t1).status_code == 403
        assert c.get("/api/review/results", headers=adm).json()["pooled"] is None  # nobody has finished yet

        # finish all profiles, answering exactly like the plain rule (score below 50)
        for p in d["profiles"]:
            weak = [k for k, v in p["scores"].items() if v < 50]
            assert c.post(f"/api/review/profiles/{p['id']}", headers=t1, json={"attention": weak}).status_code == 200
        assert c.get("/api/review/profiles", headers=t1).json()["done"] == 40
        r = c.get("/api/review/results", headers=adm).json()
        assert r["pooled"]["rule"]["agreement"] == 1.0 and r["pooled"]["rule"]["kappa"] == 1.0  # same answers as the rule
        assert r["pooled"]["ai"]["n"] == 320 and len(r["pooled"]["per_topic"]) == 8
        assert r["ai_vs_simulated"]["n"] == 320 and r["inter_rater"] is None
        assert len(c.get("/api/review/export.csv", headers=adm).text.strip().split("\n")) == 321
        assert c.get("/api/review/export.csv", headers=t1).status_code == 403
        assert len(c.get("/api/review/mine.csv", headers=t1).text.strip().split("\n")) == 321

        # a second reviewer gives inter-rater agreement; deleting that user removes their answers
        u = c.post("/api/users", headers=adm, json={"name": "Cikgu Semak", "email": "semak@diagno.my", "password": "semak123", "role": "teacher"}).json()
        t2 = login(c, "semak@diagno.my", "semak123")
        for p in d["profiles"]:
            assert c.post(f"/api/review/profiles/{p['id']}", headers=t2, json={"attention": [k for k, v in p["scores"].items() if v < 55]}).status_code == 200
        r2 = c.get("/api/review/results", headers=adm).json()
        assert r2["pooled"]["n_reviewers"] == 2 and r2["inter_rater"]["n"] == 320 and 0 < r2["inter_rater"]["agreement"] < 1
        assert c.delete(f"/api/users/{u['id']}", headers=adm).status_code == 200
        assert c.get("/api/review/results", headers=adm).json()["pooled"]["n_reviewers"] == 1

        # start over
        assert c.delete("/api/review/mine", headers=t1).json()["deleted"] == 320
        assert c.get("/api/review/profiles", headers=t1).json()["done"] == 0

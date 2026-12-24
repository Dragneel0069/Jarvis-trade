import json, threading, urllib.request, urllib.error, time, pytest
from playwright.sync_api import sync_playwright, expect
from app import Runtime, create, Settings, ROOT
from test_safety import Mock
from test_session import snapshot


@pytest.fixture
def site(tmp_path):
    cfg = Settings(
        tmp_path,
        {
            "SHADOW_PROFILE": "off",
            "DEMO_LOGIN": Mock().a.login,
            "DEMO_SERVER": Mock().a.server,
        },
    )
    rt = Runtime(cfg)
    http = create(cfg, rt, 0)
    thread = threading.Thread(target=http.serve_forever, daemon=True)
    thread.start()
    m = Mock()
    st = json.loads(
        (ROOT / "core/checks/ui_fixture.json").read_text(encoding="utf-8-sig")
    )
    st["connection"] = snapshot(m)["connection"]
    st["server_time"] = time.time()
    rt.step(m, st)
    yield "http://127.0.0.1:" + str(http.server_port), rt, m
    http.shutdown()
    http.server_close()
    rt.lost("Test complete")
    assert not m.sends


def test_strategy_names(site):
    from strategy_names import DISPLAY, LABELS
    url, rt, _ = site
    db = rt.session.db
    for key in ("jarvis1", "jarvis2", "jarvis5", "jarvis7", "mm", "course15"):
        db.event("closed", "verified", "EURUSD", key, pnl=1.25)
    rows = db.analytics()["model"]
    assert len(rows) == 6 and sum(row[3] for row in rows) == 7.5
    assert DISPLAY["jarvis1"] != LABELS["mm"]
    assert {r["model"] for r in db.query("events", "Market Maker") if r["kind"]=="closed"} == {"jarvis1","mm"}
    assert db.query("events", "jarvis2")[0]["model_name"] == DISPLAY["jarvis2"]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page()
        page.goto(url)
        page.click("[data-id=analytics]")
        table = page.locator("#stats article").filter(has_text="By Strategy")
        for key in ("jarvis1","jarvis2","jarvis5","jarvis7","course15","mm"):
            expect(table).to_contain_text(DISPLAY[key])
        expect(table).not_to_contain_text("jarvis1")
        browser.close()


def test_control(site):
    url, rt, m = site
    assert json.load(urllib.request.urlopen(url + "/health"))["connected"]
    with pytest.raises(urllib.error.HTTPError):
        urllib.request.urlopen(
            urllib.request.Request(
                url + "/api/control", b"{}", {"Content-Type": "application/json"}
            )
        )
    assert rt.summary()["real"] == "Real account: not configured"
    prev = rt.session.db.key
    m.a.login += 1
    st = snapshot(m)
    st["symbols"] = {}
    st["connection"]["login"] = m.a.login
    rt.step(m, st)
    assert rt.session.db.key != prev
    assert not rt.session.rec and not rt.session.g.armed_until
    rt.step(m, {"connection": {}})
    assert rt.session is None and not rt.connected


def test_browser(site, tmp_path):
    url, rt, m = site
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport=dict(width=1440, height=930))
        page.set_default_timeout(8500)
        errors = []
        page.on("pageerror", lambda x: errors.append(str(x)))
        page.on(
            "console", lambda x: errors.append(x.text) if x.type == "error" else None
        )
        page.on(
            "response",
            lambda r: errors.append((r.url, r.status)) if r.status >= 400 else None,
        )
        page.goto(url)
        page.wait_for_selector("#rows tr")
        assert page.locator("#rows tr").count() == 14
        expect(page.locator("#real")).to_have_text("Real account: not configured")
        page.screenshot(path=str(ROOT / "dashboard-test.png"))
        page.click("[data-id=notes]")
        page.fill("#title", "My test")
        page.fill("#body", "Vault notes")
        page.click("#write button")
        expect(page.locator("#library")).to_contain_text("Vault notes")
        page.click("[data-id=events]")
        page.click("#activity summary")
        page.wait_for_selector("#history .event")
        page.click("[data-id=controls]")
        assert page.locator("#arm").is_disabled()
        page.click("#stop")
        expect(page.locator("#armed")).to_have_text("STOPPED")
        page.goto(url + "/workspace#journal")
        page.wait_for_selector("#journal:visible")
        expect(page.locator("#storageStatus")).to_contain_text("IndexedDB ready")
        assert page.locator("#jarvisStop").count() == 1
        page.goto(url)
        page.set_viewport_size(dict(width=390, height=840))
        page.wait_for_selector("#rows tr")
        assert page.evaluate("document.body.scrollWidth<=innerWidth")
        assert not errors, errors
        browser.close()


def test_integrated(site):
    from playbook.feed import load

    url, rt, m = site
    bars, twin, meta = load(dict(symbol="BTCUSD", source="Replay", bars=900))
    for name in rt.st["symbols"]:
        rt.session.series[name] = (0, bars, meta)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.set_default_timeout(6000)
        page.goto(url)
        page.click("[data-id=live]")
        panel = page.frame_locator("#panel")
        expect(panel.locator("#live")).to_be_visible()
        expect(panel.locator("#livePair")).to_be_visible()
        page.screenshot(path=str(ROOT / "panel-test.png"))
        page.click("[data-id=gate]")
        expect(panel.locator("#gate")).to_be_visible()
        page.click("#additionalPlan summary")
        expect(page.locator("#planName option")).to_have_count(19)
        page.select_option("#planName", "strata1953")
        expect(page.locator("#planChecks label")).to_have_count(4)
        page.fill("#planNotes", "Synthetic plan")
        page.click("#planSave")
        expect(page.locator("#heading")).to_have_text("Plan saved")
        page.click("#close")
        assert rt.session.db.query("notes", "Donchian")
        page.click("[data-id=events]")
        page.click("#events [data-tool=journal]")
        expect(panel.locator("#journal")).to_be_visible()
        expect(panel.locator("#storageStatus")).to_contain_text("IndexedDB ready")
        assert page.url == url + "/"
        page.click("[data-id=live]")
        page.click("#models summary")
        expect(page.locator("#strategies strong[data-n]")).to_have_count(1)
        expect(page.locator("#strategies strong[data-n]")).to_contain_text("London ORB")
        expect(page.locator("#coverage")).to_contain_text("900 closed")
        page.click("#stress")
        expect(page.locator("#stressResults")).to_contain_text("Net after costs")
        assert not errors, errors
        browser.close()


def test_signal_controls(site):
    url, rt, m = site
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page()
        page.goto(url)
        page.wait_for_selector("#rows tr")
        page.click("#goSignals")
        expect(page.locator("#jarvisBuild")).to_contain_text("J19.3 · 19 strategies · 10 Strata")
        expect(page.locator("#strategySwitches tr")).to_have_count(19)
        for selector,mode in [("#visibleSymbols","market_watch")]:
            with page.expect_response("**/api/control") as result:
                page.click(selector)
            assert result.value.ok, result.value.text()
            assert json.loads((rt.cfg.root/"data/scanner.json").read_text())["watchlist_mode"]==mode
        switch=page.locator('.modelAuto[data-model="strata1953"]')
        for state in ("true","false"):
            switch.click()
            expect(switch).to_have_attribute("aria-checked",state)
            assert rt.session.watch.automatic("strata1953")== (state=="true")
        expect(page.locator('#strategySwitches [data-id="mtf_liquidity_sd"]').first).to_be_attached()
        expect(page.locator('#strategySwitches button.modelAuto[role="switch"]')).to_have_count(19)
        with page.expect_response("**/api/control"):
            page.locator(
                '#strategySwitches [data-id="jarvis4"][data-flag="telegram"]'
            ).uncheck()
        assert not rt.session.watch.settings["models"]["jarvis4"]["telegram"]
        with page.expect_response("**/api/control"):
            page.locator(
                '#strategySwitches [data-id="jarvis4"][data-flag="scan"]'
            ).uncheck()
        assert not rt.session.watch.enabled("jarvis4")
        page.click("[data-id=live]")
        page.click("#models summary")
        expect(page.locator('#strategies strong[data-n="4"]')).to_contain_text("Off")
        browser.close()


def test_orbit_launch(site):
    url, _, _ = site
    with sync_playwright() as pw:
        b = pw.chromium.launch(channel="chrome", headless=True)
        page = b.new_page(reduced_motion="no-preference")
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(url)
        expect(page.locator("#boot.arrival")).to_be_visible()
        page.wait_for_function("Number(document.querySelector('#introSound').dataset.seconds)>3.4")
        assert float(page.locator("#introSound").get_attribute("data-seconds")) < 4
        page.keyboard.press("Escape")
        expect(page.locator("#boot")).to_have_count(0)
        page.goto(url+"?launch#desktop-intro")
        expect(page.locator("#boot.arrival")).to_be_visible()
        assert not page.locator("#introSound").get_attribute("data-seconds")
        page.keyboard.press("Escape")
        expect(page.locator("#deskTheme")).to_have_value("orbit")
        expect(page.locator("#nucleus svg")).to_be_visible()
        for width in (1440, 920, 390):
            page.set_viewport_size(dict(width=width,height=830))
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        page.click("[data-id=live]")
        expect(page.frame_locator("#panel").locator("body")).to_have_attribute("data-theme","orbit")
        page.select_option("#deskTheme","ocean")
        expect(page.locator("#horizon")).to_be_hidden()
        page.select_option("#deskTheme","orbit")
        page.emulate_media(reduced_motion="reduce")
        page.reload()
        expect(page.locator("#boot")).to_have_count(0)
        expect(page.locator("#stop")).to_be_visible()
        assert not errors, errors
        b.close()


def test_priority_and_theme(site):
    from sniper import RULES

    url, rt, m = site
    for row in rt.st["symbols"].values():
        for a in ("summary", "analysis"):
            if row.get(a) and not any(x["model"] == "sniper" for x in row[a]["models"]):
                row[a]["models"].append(
                    dict(
                        model="sniper",
                        name="Course: Sniper entry (1m)",
                        checks=list(RULES[:5]),
                        direction="Long",
                        stage="FORMING",
                        d=1,
                        key="s",
                        reason="Waiting for sweep",
                    )
                )
    with sync_playwright() as pw:
        b = pw.chromium.launch(channel="chrome", headless=True)
        page = b.new_page(viewport=dict(width=1440, height=930))
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.set_default_timeout(7000)
        page.goto(url)
        page.select_option("#deskTheme", "light")
        page.reload()
        expect(page.locator("#deskTheme")).to_have_value("light")
        expect(page.locator("#ideas details[data-k=sniper] .smc-tag")).to_have_count(1)
        page.click("[data-id=live]")
        panel = page.frame_locator("#panel")
        expect(panel.locator("body")).to_have_attribute("data-theme", "light")
        card = panel.locator("article[data-model=sniper]").first
        expect(card.locator(".smc-label")).to_have_text("SMC / BRAD GOH")
        expect(card).to_contain_text("5 / 8 checks")
        expect(card).to_contain_text("62%")
        page.select_option("#deskTheme", "aurora")
        expect(panel.locator("body")).to_have_attribute("data-theme", "aurora")
        page.select_option("#deskTheme", "light")
        page.click("[data-id=gate]")
        panel.locator("#model").select_option("sniper")
        expect(panel.locator("#rules input")).to_have_count(8)
        page.set_viewport_size(dict(width=390, height=840))
        assert page.evaluate("document.body.scrollWidth<=innerWidth")
        assert not errors, errors
        b.close()


def test_trade_journal(site):
    url, rt, _ = site
    db = rt.session.db
    plan = dict(
        signal_id="one", symbol="ETHUSD", name="J1", entry_kind="attention-manual"
    )
    entry = dict(entry=0, type=0, position_id=42)
    receipt = dict(
        status="CLOSED_VERIFIED",
        deals=[entry, dict(entry=1, reason=5, ticket=43)],
        entry_vwap=1469.85,
        exit_vwap=1483.01,
        recorded_net_pnl_usd=0.13,
        filled_volume=0.01,
    )
    db.save(
        "one",
        dict(
            plan=plan,
            closed=True,
            reconciliation=receipt,
            manual_levels=dict(sl=1457, tp=1483.03),
        ),
        new=True,
    )
    db.save(
        "two",
        dict(
            plan=dict(symbol="BTCUSD", entry_kind="automatic-confirmed"),
            reconciliation=dict(
                status="OPEN_PROTECTED",
                deals=[dict(entry, type=1, position_id=44)],
                positions=[dict(sl=50, tp=40, price_open=45, volume=0.01)],
                filled_volume=None,
                entry_vwap=None,
            ),
        ),
        new=True,
    )
    db.save("no-fill", dict(plan=plan), new=True)
    for kind in ("fill", "closed"):
        db.event(kind, "verified", ctx=dict(plan=plan))
    for i in range(155):
        db.event("scan", str(i))
    assert db.trades()[1]["entry"] == 45 and db.trades()[1]["volume"] == 0.01
    assert len(db.trades()) == 2 and db.trades()[0]["closed"]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page()
        page.goto(url)
        page.click("[data-id=events]")
        expect(page.locator("#trades tr")).to_have_count(2)
        expect(page.locator("#trades")).to_contain_text("BTCUSD SELL")
        page.select_option("#tradeFilter", "Closed")
        expect(page.locator("#trades tr")).to_have_count(1)
        for value in (
            "ETHUSD BUY",
            "Manual",
            "Take profit",
            "+0.13",
            "1483.01",
            "1483.03",
            "1469.85",
            "IST",
        ):
            expect(page.locator("#trades")).to_contain_text(value)
        expect(page.locator("#tradeSummary")).to_contain_text("+0.13")
        expect(page.locator("#tradeSummary")).to_contain_text("100.0%")
        with pytest.raises(ValueError):
            db.archive_trade(44,True)
        page.once("dialog",lambda dialog:dialog.accept())
        page.click("#trades button")
        expect(page.locator("#journalBin")).to_contain_text("(1)")
        expect(page.locator("#allNet")).to_contain_text("+0.13")
        assert len(db.trades())==2 and db.trades()[0]["archived"]
        page.reload()
        page.click("[data-id=events]")
        expect(page.locator("#trades button")).to_have_count(0)
        page.click("#journalBin")
        expect(page.locator("#trades")).to_contain_text("ETHUSD BUY")
        page.click("#trades button")
        expect(page.locator("#journalBin")).to_contain_text("(0)")
        page.click("#journalMain")
        page.select_option("#tradeResult","Profit")
        with page.expect_download() as download:
            page.click("#tradeExport")
        output=download.value.path().read_text(encoding="utf-8-sig")
        assert "ETHUSD" in output and "BTCUSD" not in output
        page.fill("#tradeSearch", "btc")
        expect(page.locator("#trades")).to_contain_text("No matching")
        expect(page.locator("[data-id=models],#chartSeven,#scanSeven")).to_have_count(0)
        page.click("[data-id=live]")
        scanner=page.frame_locator("#panel")
        expect(scanner.locator("#verifiedFills")).to_have_count(0)
        scanner.locator("#openPositionsLink").click(timeout=6000)
        expect(page.locator("#tradeFilter")).to_have_value("Open")
        expect(page.locator("#tradeSearch")).to_have_value("")
        expect(page.locator("#trades tr")).to_have_count(1)
        expect(page.locator("#trades")).to_contain_text("BTCUSD SELL")
        page.click("[data-id=analytics]")
        expect(page.locator("#analytics")).to_be_visible()
        page.click("[data-tool=manualAnalytics]")
        expect(page.frame_locator("#panel").locator("#analytics")).to_be_visible()
        browser.close()


def test_manual_chart_and_disclosures(site):
    url, rt, _ = site
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page()
        page.set_default_timeout(7000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(url)
        opened = page.locator("#ideas details[open]")
        opened.first.locator("summary").click()
        page.evaluate("markets()")
        expect(opened).to_have_count(0)
        page.locator("#ideas summary").nth(1).click()
        model = opened.get_attribute("data-k")
        page.locator("#rows tr").nth(1).click()
        page.locator("#rows tr").first.click()
        expect(opened).to_have_attribute("data-k", model)
        page.click("[data-id=live]")
        panel = page.frame_locator("#panel")
        pair = panel.locator("#livePair")
        pair.locator("option").nth(2).wait_for(state="attached")
        expect(pair).to_have_value("")
        expect(panel.locator("#scanRows tr").first).to_be_visible()
        selected = pair.select_option(index=2)[0]
        disclosure = panel.locator("#liveModels details.candidate-checks").first
        disclosure.locator("summary").click()
        with page.expect_response("**/api/state?symbol=*"):
            panel.locator("#liveRefresh").click()
        expect(pair).to_have_value(selected)
        expect(
            panel.locator("#liveModels details[open].candidate-checks")
        ).to_have_count(1)
        panel.locator("#liveModels details[open] summary").first.click()
        pair.select_option("")
        with page.expect_response("**/api/state"):
            panel.locator("#liveRefresh").click()
        expect(pair).to_have_value("")
        expect(panel.locator("#liveChartTitle")).to_have_text("Select a market")
        panel.locator("#scanRows .scan-open").first.click()
        expect(pair).not_to_have_value("")
        assert not errors, errors
        browser.close()


def test_guide_library(site):
    from playbook.feed import load
    from playbook.desk import run

    url, rt, _ = site
    bars, _, meta = load(dict(symbol="BTCUSD", source="Replay", bars=2100))
    for name, row in rt.st["symbols"].items():
        stamp = row["quote"]["raw_time"] // 300
        rt.session.series[name] = (stamp, bars, meta)
        rt.session.watch.cache[name] = (
            (stamp, None),
            run(rt.session.series, name, {}, True),
        )
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page()
        page.set_default_timeout(6000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(url)
        page.click("[data-id=live]")
        f = page.frame_locator("#panel")
        pair = f.locator("#livePair")
        pair.locator("option").nth(2).wait_for(state="attached")
        name = pair.select_option(index=1)[0]
        expect(f.locator("#sgModel option")).to_have_count(19)
        expect(f.locator('#sgModel option[value="mtf_liquidity_sd"]')).to_have_text("MTF Liquidity + Supply/Demand")
        f.locator("[data-open-guide=jarvis4]").first.click()
        for key in [
            "strata1953",
            "strata721",
            "liquidity4h",
            "jarvis4",
            "mtf_liquidity_sd",
            "sniper",
            "ifvg",
            "mm",
            "wyckoff",
            "course4h",
            "flip",
        ]:
            f.locator("#sgModel").select_option(key)
            from strategy_names import LABELS
            expect(f.locator("#sgTitle")).to_have_text(LABELS[key])
            expect(f.locator("#sgModel option:checked")).to_have_text(LABELS[key])
            f.locator("#sgExampleTab").click()
            expect(f.locator("#sgChart svg")).to_be_visible()
            if key == "mtf_liquidity_sd":
                for i in [1,2,0]:
                    f.locator("#mtfPath").select_option(index=i)
                    expect(f.locator("#sgChart svg")).to_contain_text(f.locator("#mtfPath").input_value())

            f.locator("#sgShort").click()
            f.locator("#sgFailure").check()
            f.locator("#sgFailure").uncheck()
            f.locator("#sgMarketTab").click()
            if key == "mtf_liquidity_sd":
                expect(f.locator("#mtfSources")).to_contain_text("1H POI")
                expect(f.locator("#mtfSources")).to_contain_text("15m POI")
            expect(f.locator("#sgMarketTitle")).to_contain_text(name)
            expect(f.locator("#sgMarketChart svg")).to_be_visible()
        assert not errors, errors
        browser.close()

@pytest.mark.parametrize("stage", ["READY", "REVIEW"])
def test_ready_blocked_reason(site, stage):
    from sniper import RULES
    url, rt, mt = site
    # Exercise the DRY_RUN guard independently of the default auto toggle.
    rt.session.watch.settings["models"]["sniper"]["auto"] = True
    for row in rt.st["symbols"].values():
        if row.get("summary"):
            row["summary"]["models"].insert(0, dict(
                model="sniper", name="Ready test", checks=list(RULES),
                direction="Long", stage=stage, d=1, key="demo-test",
                reason="All checks passed", entry=100, sl=99, tp=102,
            ))
    with sync_playwright() as pw:
        b = pw.chromium.launch(channel="chrome", headless=True)
        page = b.new_page()
        page.goto(url)
        expect(page.locator("#ideas")).to_contain_text(stage + " - Execution blocked")
        expect(page.locator("#ideas")).to_contain_text("DRY_RUN disables broker orders")
        page.click("[data-id=live]")
        card = page.frame_locator("#panel").locator("article").filter(has_text="Ready test").first
        expect(card).to_contain_text(stage + " - Execution blocked")
        expect(card).to_contain_text("DRY_RUN disables broker orders")
        b.close()

def test_strategy_lab_and_wickline(site, monkeypatch):
    import strategy_lab
    url,rt,_=site
    now=int(time.time())
    bars=[dict(t=now-i*300,o=3600,h=3602,l=3599,c=3601,v=5) for i in range(120,0,-1)]
    meta=dict(symbol="ELEFIN_XAUUSD",label="XAUUSD",group="Elefin MT5",market="Gold",decimals=2,currency="USD")
    rt.chart_snapshot={"ELEFIN_XAUUSD":(meta,{"5m":bars},0,now)}
    strategy_lab._cache.clear()
    monkeypatch.setattr(strategy_lab,"public_json",lambda _:{"error":[],"result":{"XXBTZUSD":[
        [now-i*300,4000,4002,3999,4001,4000,1,1] for i in range(120,-1,-1)]}})
    with sync_playwright() as playwright:
        browser=playwright.chromium.launch(channel="chrome",headless=True)
        page=browser.new_page()
        page.goto(url)
        page.click("[data-id=lab]")
        expect(page.locator("#labSummary")).to_contain_text("Closed trades")
        page.click("[data-lab=gold]")
        expect(page.locator("#goldStatus")).to_contain_text("DISCONNECTED")
        expect(page.locator("#goldRecipes tbody tr")).to_have_count(10)
        expect(page.locator("#goldSignals tbody tr")).to_have_count(10)
        expect(page.locator("#goldValidation")).to_contain_text("-74.259")
        page.route("**/api/lab/gold?*",lambda route: route.fulfill(status=404,json={}))
        page.click("#labRefresh")
        expect(page.locator("#goldStatus")).to_contain_text("HTTP 404")
        expect(page.locator("#goldRecipes tbody tr")).to_have_count(10)
        page.unroute("**/api/lab/gold?*")
        page.click("[data-lab=experiment]")
        expect(page.locator("#labRun")).to_be_visible()
        page.click("[data-lab=charts]")
        expect(page.locator("#labChartStatus")).to_contain_text("Elefin MT5")
        page.select_option("#labSource","KRAKEN")
        expect(page.locator("#labChartStatus")).to_contain_text("Kraken spot")
        expect(page.locator("#labContract option")).to_have_count(3)
        page.goto(url+"/wickline/#s=STRATA%3AKRAKEN_BTCUSD&tf=5m")
        expect(page.locator("#chart-source")).to_have_value("KRAKEN")
        expect(page.locator("#strata-context")).to_contain_text("Kraken spot", timeout=15000)
        page.select_option("#chart-source","ELEFIN")
        expect(page.locator("#strata-market")).to_have_value("STRATA:ELEFIN_XAUUSD")
        expect(page.locator("#strata-context")).to_contain_text("Elefin MT5")
        page.select_option("#chart-source","KRAKEN")
        expect(page.locator("#strata-context")).to_contain_text("Kraken spot")
        rt.chart_snapshot={}
        page.select_option("#chart-source","ELEFIN")
        expect(page.locator("#strata-market")).to_contain_text("Disconnected")
        expect(page.locator("#strata-context")).not_to_contain_text("Kraken")
        suffix=dict(meta,symbol="ELEFIN_EURUSD.a",label="EURUSD.a")
        rt.chart_snapshot={"ELEFIN_EURUSD.a":(suffix,{"5m":bars},0,now)}
        page.click("#refreshMarkets")
        expect(page.locator("#strata-market")).to_have_value("STRATA:ELEFIN_EURUSD.a")
        expect(page.locator("#strata-context")).to_contain_text("Elefin MT5")
        direct=browser.new_page()
        direct.goto(url+"/wickline/")
        expect(direct.locator("#strata-market")).to_have_value("STRATA:ELEFIN_EURUSD.a")
        expect(direct.locator("#strata-context")).to_contain_text("Elefin MT5")
        browser.close()


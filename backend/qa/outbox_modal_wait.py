"""QA-only modal synchronization; deterministic delayed DOM reproduction.
The controlled test substitutes queue reads only, not the production modal code.
It is not a substitute for secure-context API replay in outbox_browser.py.
"""
import os
from pathlib import Path
from playwright.sync_api import expect, sync_playwright


def inspect_and_close_pending(page, expected_ids):
    page.locator('[data-outbox-open]').click()
    dialog=page.get_by_role('dialog',name='Bekleyen işlemler',exact=True)
    expect(dialog).to_be_visible(timeout=10000)
    expect(page.locator('#modalWrap')).to_have_count(1)
    rows=dialog.locator('[data-outbox-remove]')
    expect(rows).to_have_count(len(expected_ids))
    actual_ids=rows.evaluate_all('els=>els.map(e=>e.dataset.outboxRemove)')
    assert actual_ids==expected_ids,('Queue IDs mismatch',actual_ids,expected_ids)
    assert page.evaluate('document.getElementById("root").inert && state.modal')
    dialog.get_by_role('button',name='Kapat',exact=True).click()
    expect(page.locator('#modalWrap')).to_have_count(0)
    page.wait_for_function('!document.getElementById("root").inert && !state.modal')


def verify_modal_race(browser, static_dir):
    page=browser.new_page()
    try:
        page.set_content('<html lang="tr"><body><div id="root"></div><div id="toast"></div></body></html>')
        page.add_style_tag(path=str(static_dir/'style.css'))
        # Use the actual production modal, focus, close-button and outbox handlers.
        page.evaluate("window.fetch=async()=>({status:401,ok:false,json:async()=>({detail:'QA'})})")
        files=['app.js','features.js','decisions.js','measurement.js','premium.js','experience.js','offline.js','milestones.js','work.js','outbox.js','coaching.js','command_center.js','ecosystem.js','advanced.js','push.js','offline_ecosystem.js']
        page.add_script_tag(content='\n'.join((static_dir/f).read_text(encoding='utf-8') for f in files))
        page.locator('#loginForm').wait_for()
        page.evaluate("""()=>{state.me={id:'qa',role:'student'};offlineView=true;outboxPass='synthetic';outboxOwner={id:'qa',role:'student'};root.innerHTML='<button data-outbox-open>Kuyruğu incele / aç</button><p>QA görev · arka plan</p><button data-qa-reconnect>Yeniden bağlan</button>';window.qaRows=[{id:'one',label:'QA görev',body:{date:'2026-01-01'},created:'2026-01-01'},{id:'two',label:'Check-in',body:{day:'2026-01-01'},created:'2026-01-01'}];withOutbox=async fn=>{await new Promise(resolve=>window.qaRelease=resolve);return fn(qaRows)};window.qaClicks=0;root.querySelector('[data-qa-reconnect]').onclick=()=>qaClicks++}""")
        # Reproduce the old test's incorrect early close before async open.
        page.locator('[data-outbox-open]').click()
        page.get_by_text('QA görev ·',exact=False).wait_for()
        assert page.locator('#modalWrap').count()==0,'Controlled delay did not precede old close'
        page.evaluate('closeModal()')
        page.evaluate('qaRelease()')
        dialog=page.get_by_role('dialog',name='Bekleyen işlemler',exact=True)
        expect(dialog).to_be_visible()
        assert page.evaluate('root.inert && state.modal')
        dialog.get_by_role('button',name='Kapat',exact=True).click()
        print('PASS reproduced old early close and inert background',flush=True)
        # The new helper must wait for the exact modal, IDs, and real close action.
        page.evaluate('()=>{withOutbox=async fn=>{await new Promise(resolve=>setTimeout(resolve,600));return fn(qaRows)}}')
        inspect_and_close_pending(page,['one','two'])
        page.locator('[data-qa-reconnect]').click()
        assert page.evaluate('qaClicks===1')
        print('PASS delayed modal close restores real clickability',flush=True)
        # Wrong IDs must fail rather than silently accepting an unrelated dialog.
        try:inspect_and_close_pending(page,['one','wrong'])
        except AssertionError as exc:assert 'Queue IDs mismatch' in str(exc),exc
        else:raise AssertionError('Wrong queue IDs accepted')
        assert page.evaluate('root.inert && state.modal')
        page.get_by_role('dialog',name='Bekleyen işlemler',exact=True).get_by_role('button',name='Kapat',exact=True).click()
        print('PASS incorrect queue IDs rejected',flush=True)
    finally:page.close()


if __name__=='__main__':
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv('PUSULA_CHROMIUM') or ('/usr/bin/chromium' if Path('/usr/bin/chromium').exists() else None),headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
        try:verify_modal_race(browser,Path(__file__).resolve().parents[1]/'static')
        finally:browser.close()

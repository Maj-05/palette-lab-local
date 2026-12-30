import io, json, threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from PIL import Image
from playwright.sync_api import sync_playwright

def png(im):
    buf = io.BytesIO()
    im.save(buf, 'PNG')
    return buf.getvalue()

with ThreadingHTTPServer(('127.0.0.1', 0), SimpleHTTPRequestHandler) as server, sync_playwright() as pw:
    threading.Thread(target=server.serve_forever, daemon=True).start()
    browser = pw.chromium.launch(executable_path='/usr/bin/chromium', args=['--no-sandbox'])
    context = browser.new_context(permissions=['clipboard-read','clipboard-write'])
    page = context.new_page()
    page.set_default_timeout(4000)
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(f'http://127.0.0.1:{server.server_port}/')
    context.set_offline(True)
    page.on('request', lambda req: errors.append(req.url))
    def import_file(data):
        with page.expect_file_chooser() as fc:
            page.click('#pick')
        fc.value.set_files(dict(name='test.png',mimeType='image/png',buffer=data))
        page.wait_for_selector('#pick:enabled')
    def download(selector):
        with page.expect_download() as event:
            page.click(selector)
        return event.value.path()
    im = Image.new('RGBA',(33,19))
    pixels = [(17,23,44,0),(255,0,0,1),(255,0,0,255),(0,0,255,128),(0,0,255,255),(255,0,0,128)]*104+[(255,0,0,255)]*3
    im.putdata(pixels)
    for width in (320,390,1440):
        page.set_viewport_size(dict(width=width,height=850))
        import_file(png(im))
        assert '315 · 60.23%' in page.locator('#freq').inner_text()
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        field=page.locator('#list input[type=text]').first
        field.fill('#00ff00')
        field.press('Enter')
        expected=['#00FF00','#0000FF']
        page.click('#copy')
        assert json.loads(page.evaluate('navigator.clipboard.readText()'))==expected
        assert json.loads(download('#save').read_text())==expected
        for bad in [b'<svg/>',png(Image.new('RGBA',(2049,1))),png(Image.new('RGBA',(2,2))),png(im)[:-4],png(Image.new('RGB',(1025,1024))),bytes(8388609)]:
            import_file(bad)
            assert '失败' in page.inner_text('#status')
        actual=Image.open(download('#png'))
        assert actual.size==im.size
        assert list(actual.getdata())==[(r,g,b,a) if not a else (0,r,b,a) for r,g,b,a in pixels]
        print(width,'OK')
    page.check('#lock')
    import_file(png(Image.new('RGB',(1,1),'blue')))
    assert json.loads(download('#save').read_text())==expected
    page.locator('#freq button').first.press('Enter')
    assert page.locator('.row').count()==3
    assert not errors, errors
    browser.close()
    server.shutdown()

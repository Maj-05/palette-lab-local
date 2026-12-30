import zlib
from struct import pack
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
        assert actual.tobytes()==bytes(v for r,g,b,a in pixels for v in ((r,g,b,a) if not a else (0,r,b,a)))
        print(width,'OK')
    page.check('#lock')
    import_file(png(Image.new('RGB',(1,1),'blue')))
    assert json.loads(download('#save').read_text())==expected
    page.locator('#freq button').first.press('Enter')
    assert page.locator('.row').count()==3
    page.uncheck('#lock')
    def chunk(tag, data):
        return pack('>I', len(data))+tag+data+pack('>I', zlib.crc32(tag+data))

    def fixture(kind, depth, rows, extra=b'', width=9, interlace=0):
        header = pack('>IIBBBBB', width, len(rows), depth, kind, 0, 0, interlace)
        return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header) + extra +
                chunk(b'IDAT', zlib.compress(b''.join(rows))) + chunk(b'IEND', b''))

    def verify(data, rgba):
        import_file(data)
        assert '失败' not in page.inner_text('#status')
        actual = Image.open(download('#png'))
        assert actual.mode == 'RGBA' and actual.size == (9, 5)
        assert actual.tobytes() == bytes(v for pixel in rgba for v in pixel)

    # Four visible colors at most, so the default mapping is the identity.
    for kind in (0, 3):
        for depth in (1, 2, 4, 8):
            top = 2**depth-1
            colors = [(i, 55, 255-i) for i in range(top+1)]
            table = chunk(b'PLTE', bytes(v for c in colors for v in c))
            for transparent in (False, True):
                extra = table if kind == 3 else b''
                if transparent:
                    extra += chunk(b'tRNS', bytes([0, 127][:top]) if kind == 3 else pack('>H', top))
                rows, expected = [], []
                prev = bytes((9*depth+7)//8)
                for f in range(5):
                    raw = bytearray(len(prev))
                    for x in range(9):
                        n = (0, 1, top, top//2)[(x+f)%4]
                        raw[x*depth//8] |= n << (8-depth-x*depth%8)
                        if kind == 3:
                            a = 0 if n == 0 else 127 if n == 1 and top > 1 else 255
                            rgb = colors[n]
                        else:
                            a = 0 if n == top else 255
                            rgb = (n*255//top,)*3
                        expected.append((*rgb, a if transparent else 255))
                    filtered = bytearray([f])
                    for x, val in enumerate(raw):
                        a, b, c = raw[x-1] if x else 0, prev[x], prev[x-1] if x else 0
                        nearest = min((a,b,c), key=lambda t: abs(a+b-c-t))
                        filtered.append((val-[0,a,b,(a+b)//2,nearest][f])%256)
                    rows.append(filtered)
                    prev = raw
                verify(fixture(kind, depth, rows, extra), expected)
    verify(fixture(4, 8, [b'\0'+bytes([67,0,11,128,97,255])*3]*5),
           [(67,67,67,0),(11,11,11,128),(97,97,97,255)]*15)
    verify(fixture(2, 8, [b'\0'+bytes([7,8,9,7,8,10,7,8,11])*3]*5,
                   chunk(b'tRNS', pack('>HHH',7,8,9))),
           [(7,8,9,0),(7,8,10,255),(7,8,11,255)]*15)
    for width in (320, 390, 1440):
        page.set_viewport_size(dict(width=width, height=850))
        for kind in (0, 2, 4, 6):
            gray = kind in (0, 4)
            keyed = kind in (0, 2)
            rows, expected = [], []
            key16 = (12345,) if gray else (12345, 65535, 129)
            extra = chunk(b'tRNS', pack('>'+len(key16)*'H', *key16)) if keyed else b''
            step = 2*(len(key16)+int(not keyed))
            prev = bytes(9*step)
            for f in range(5):
                raw = bytearray()
                for x in range(9):
                    n = (x+f)%4
                    rgb = (12345+n,) if gray else (12345, 65535, 129+n)
                    a = (0 if n==0 else 65535) if keyed else (128,129,32768,65535)[n]
                    for v in rgb if keyed else (*rgb,a):
                        raw.extend(pack('>H',v))
                    expected.append(tuple((v*255+32767)//65535 for v in (*(rgb*3 if gray else rgb),a)))
                filtered = bytearray([f])
                for x, val in enumerate(raw):
                    a,b,c = raw[x-step] if x>=step else 0, prev[x], prev[x-step] if x>=step else 0
                    nearest = min((a,b,c), key=lambda t: abs(a+b-c-t))
                    filtered.append((val-[0,a,b,(a+b)//2,nearest][f])%256)
                rows.append(filtered)
                prev = raw
            verify(fixture(kind,16,rows,extra),expected)
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    previous = download('#png').read_bytes()
    one = chunk(b'PLTE', b'abc')
    key = chunk(b'tRNS', b'\x00')
    bad_cases = [fixture(3, 1, [b'\0\0'], e, 1) for e in (
        b'', one*2, key+one, one+key*2, one+chunk(b'tRNS', b'ab'),
        chunk(b'PLTE', b'ab'), chunk(b'PLTE', b'abcdefghi'))]
    bad_cases += [
        fixture(3, 1, [b'\0\x80'], one, 1),
        fixture(0, 2, [b'\0\0'], chunk(b'tRNS', b'\0\4'), 1),
        fixture(0, 8, [b'\0\0'], one, 1),
        fixture(0, 8, [b'\0\0'], width=1, interlace=1),
        fixture(0, 16, [bytes(2)], width=1),
        fixture(4, 8, [bytes(3)], key, 1),
        fixture(0, 1, [bytes(3)], width=1),
    ]
    for bad in bad_cases:
        import_file(bad)
        assert '失败' in page.inner_text('#status')
    assert download('#png').read_bytes() == previous
    print('30 valid and', len(bad_cases), 'invalid PNG cases OK')
    assert not errors, errors
    browser.close()
    server.shutdown()

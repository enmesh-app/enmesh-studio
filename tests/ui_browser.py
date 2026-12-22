"""Optional browser check for measured previews and active-source controls.

Run with a Playwright-equipped Python and an installed WebKit browser.
"""
import base64
import json
import sys
from pathlib import Path
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from functools import partial
from playwright.sync_api import expect, sync_playwright
from ui_recovery import check_recovery

PAGE = Path(__file__).resolve().parents[1] / 'workbench/static/index.html'
sys.path.insert(0, str(PAGE.parents[2]))
from workbench.mechanical import TEMPLATES
from workbench.suggestions import suggest
plate = {'length_mm': 80, 'width_mm': 20, 'thickness_mm': 3, 'hole_count': 0,
         'hole_diameter_mm': 0, 'hole_spacing_mm': 0, 'centers_mm': []}
cup = {'shape': 'cup', 'outer_diameter_mm': 36, 'height_mm': 24,
       'wall_thickness_mm': 2, 'base_thickness_mm': 3}
projects = {
    'plate': {'id': 'plate', 'messages': [], 'revisions': [{'id': 'one', 'measurements': plate}]},
    'cup': {'id': 'cup', 'messages': [], 'revisions': [{'id': 'two', 'measurements': cup}]},
    'visual': {'id': 'visual', 'messages': [], 'revisions': [{
        'id': 'image', 'visual_review_sha256': 'a' * 64,
        'measurements': {'width_mm': 30, 'depth_mm': 20, 'height_mm': 10},
        'preview': {'points': [[0,0,0],[30,0,0],[0,20,0]], 'faces': [[0,1,2]]}}]},
}
class BrowserTestHandler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path == '/api/projects/cup/revisions/two/model':
            self.send_response(200)
            self.send_header('Content-Type', 'application/octet-stream')
            self.send_header('Content-Length', '12')
            self.end_headers()
            self.wfile.write(b'working copy')
            return
        super().do_GET()

server = ThreadingHTTPServer(('127.0.0.1', 0), partial(BrowserTestHandler, directory=str(PAGE.parent)))
Thread(target=server.serve_forever, daemon=True).start()
with sync_playwright() as playwright:
    browser = playwright.webkit.launch()
    page = browser.new_page(viewport={'width': 390, 'height': 844}, is_mobile=True)
    failures = []
    page.on('pageerror', lambda error: failures.append(str(error)))
    runs = {}
    calls = []
    library_calls = []
    slice_calls = []
    slice_status = 'queued'
    session_role = ['maker']
    desktop_url = ['https://desktop.example']
    desktop_status = {'id': 'edit', 'state': 'open', 'revision_id': None}
    cad_backend = ['local']
    saved_profiles = [{'id': 'sample', 'name': 'Sample profile', 'source': 'legacy'},
                      {'id': 'long', 'name': 'A long profile name for narrow screens', 'source': 'legacy'}]
    default_profile = ['sample']
    created_profiles = []
    new_rev = {'id': 'three', 'measurements': {'width_mm': 15, 'depth_mm': 10, 'height_mm': 5},
               'preview': {'points': [[0,0,0],[15,0,0],[0,10,0]], 'faces': [[0,1,2]]},
               'checks': [{'name': 'Foot length', 'passed': True, 'target_mm': 15,
                           'measured_mm': 15, 'tolerance_mm': 0.1}],
               'features': [{'label': 'Foot', 'type': 'Part::Box'}]}
    def respond(route):
        path = route.request.url.split('/api/', 1)[-1]
        if path.endswith('/visual-review'):
            route.fulfill(content_type='image/png', body=base64.b64decode(
                'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Y9R1ZsAAAAASUVORK5CYII='))
            return
        slice_job = {'id': 'new-job', 'source_name': 'Revised guide', 'status': slice_status,
                      'profile_name': 'Sample profile', 'created_at': '2026-01-01T00:00:00Z',
                      'source_revision': {'revision_id': 'changed'},
                      'review': {'source': {'sha256': 'b' * 64},
                                 'artifact': {'sha256': 'c' * 64, 'size': 100}, 'review': {}}}
        data = {'session': {'role': session_role[0], 'oidc': True, 'desktop': desktop_url[0], 'printbuddy': True},
                'manual/templates': TEMPLATES,
                'profiles': [{'id': 'sample', 'name': 'Sample profile'},
                             {'id': 'long', 'name': 'A long profile name for narrow screens'}],
                'assistant': {'configured': True}, 'projects': [{'id': key, 'name': key} for key in projects],
                'jobs': ([slice_job] if slice_calls else []) +
                        [{'id': 'old-job', 'source_name': 'Previous job', 'status': 'ready',
                          'profile_name': 'Sample profile', 'created_at': '2026-01-01T00:00:00Z', 'review': {}}]}
        if path == 'jobs/new-job/printbuddy':
            assert route.request.method == 'POST'
            library_calls.append(path)
            if len(library_calls) % 2:
                route.fulfill(status=502, json={'error': 'Library unavailable'})
            else:
                route.fulfill(json={'id': 42, 'url': 'https://library.example/gcode-viewer?library_file=42'})
            return
        if path == 'settings/profiles':
            if route.request.method == 'POST':
                item = route.request.post_data_json
                created_profiles.append(item)
                identifier = 'saved-' + str(len(saved_profiles))
                saved_profiles.append({'id': identifier, 'name': item['name'],
                                       'source': 'custom' if isinstance(item['machine'], dict) else 'OrcaSlicer',
                                       'selections': {kind: value if isinstance(value, str) else 'custom'
                                                      for kind, value in item.items()
                                                      if kind in ('machine', 'process', 'filament')}})
                if item['default']:
                    default_profile[0] = identifier
                route.fulfill(status=201, json={'id': identifier})
            else:
                route.fulfill(json={'profiles': saved_profiles, 'default_id': default_profile[0],
                                    'catalog_available': True})
            return
        if path == 'settings/profiles/default':
            default_profile[0] = route.request.post_data_json['id']
            route.fulfill(json={'id': default_profile[0]})
            return
        if path == 'settings/presets':
            route.fulfill(json={'machines': ['Example 0.4 nozzle', 'Another 0.4 nozzle']})
            return
        if path.startswith('settings/presets?machine='):
            route.fulfill(json={'processes': ['0.20mm Standard'],
                                'filaments': ['Generic PLA'],
                                'default_process': '0.20mm Standard',
                                'default_filament': 'Generic PLA'})
            return
        if path == 'settings/cad':
            if route.request.method == 'POST':
                cad_backend[0] = route.request.post_data_json['backend']
            route.fulfill(json={'backend': cad_backend[0], 'hosted_configured': True})
            return
        if path == 'desktop-sessions/active':
            route.fulfill(json={'edit': None if desktop_status['state']=='open' else
                                {**desktop_status, 'project_id':'cup', 'parent_id':'two'}})
            return
        if path == 'desktop-sessions/edit/save':
            assert route.request.headers['x-parent'] == 'two'
            assert route.request.post_data_buffer == b'changed'
            desktop_status.update(state='saved', revision_id='edited')
            route.fulfill(json=desktop_status)
            return
        if path == 'desktop-sessions/edit/close':
            desktop_status.update(state='closed')
            route.fulfill(json=desktop_status)
            return
        if path == 'projects/cup/revisions/two/desktop' or path == 'desktop-sessions/edit':
            route.fulfill(json=desktop_status)
            return
        parts = path.split('/')
        if path == 'projects' and route.request.method == 'POST':
            projects['fresh'] = {'id': 'fresh', 'messages': [], 'revisions': []}
            route.fulfill(status=201, json=projects['fresh'])
            return
        if len(parts) == 5 and parts[0] == 'projects' and parts[2] == 'revisions' and parts[4] == 'slice':
            slice_calls.append((parts[1], parts[3], route.request.post_data_json))
            route.fulfill(status=202, json={**slice_job, 'status': 'queued', 'review': None})
            return
        answer = projects.get(parts[1]) if len(parts) == 2 and parts[0] == 'projects' else data.get(path)
        if len(parts) >= 3 and parts[2] == 'runs':
            pid = parts[1]
            if len(parts) == 3:
                calls.append(route.request.post_data_json)
                runs[pid] = {'id': 'run1', 'state': 'working', 'phase': 'building', 'attempt': 1}
                route.fulfill(status=202, json=runs[pid])
            else:
                route.fulfill(body=json.dumps(runs.get(pid)), content_type='application/json')
            return
        if path == 'models/preview':
            answer = {'source_sha256': 'a' * 64, 'measurements': {'width_mm': 36, 'depth_mm': 36, 'height_mm': 24},
                      'preview': {'points': [[0,0,0],[36,0,0],[0,36,0],[0,0,24]], 'faces': [[0,1,2],[0,1,3]]}}
            if route.request.headers.get('x-file-name') == 'assembly.sc':
                answer['measurements'].update(bbox_mm=[36, 36, 24], volume_mm3=4000)
                answer['bodies'] = [
                    {'id': f'body:{index}', 'name': f'Block {index}', 'measurements': {
                        'width_mm': 10, 'depth_mm': 10, 'height_mm': 10, 'volume_mm3': 1000,
                        'bbox_mm': [10, 10, 10], 'bbox_min_mm': [x, 0, 0], 'bbox_max_mm': [x + 10, 10, 10],
                    }} for index, x in enumerate([0, 20], 1)]
        if answer is None:
            route.fulfill(status=404, json={'error': 'Unavailable'})
        else:
            route.fulfill(json=answer)
    page.route('**/api/**', respond)
    page.goto('http://127.0.0.1:' + str(server.server_port) + '/index.html')
    expect(page.locator('#sessionRole')).to_have_text('Maker access')
    expect(page.locator('#suiteSwitcher')).to_be_hidden()

    # Opening the library must not save the draft or require upload access.
    linked = browser.new_page(viewport={'width': 360, 'height': 780})
    linked.route('**/api/**', respond)
    linked.route('**/api/session', lambda route: route.fulfill(
        json={'role': 'maker', 'hub_public_origin': 'https://hub.example.org'}))
    linked.context.route('https://hub.example.org/**', lambda route: route.fulfill(
        content_type='text/html', body='<title>Hub</title>'))
    linked.goto(page.url)
    expect(linked.locator('#openHub')).to_be_visible()
    assert linked.locator('.app-header').evaluate('el => el.scrollWidth <= el.clientWidth')
    linked.locator('#manualTab').click()
    linked.locator('#openManual').click()
    linked.locator('#cadName').fill('Unfinished bracket')
    open_hub = linked.locator('#cad').get_by_role('link', name='Open Enmesh Hub in a new tab')
    expect(open_hub).to_be_visible()
    expect(linked.locator('#saveEnmeshHub')).to_be_hidden()
    with linked.expect_popup() as library:
        open_hub.press('Enter')
    expect(library.value).to_have_url('https://hub.example.org/')
    assert library.value.evaluate('!window.opener && !document.referrer')
    library.value.close()
    expect(linked.locator('#cadName')).to_have_value('Unfinished bracket')
    for address in (f'http://127.0.0.1:{server.server_port}', 'javascript:alert(1)',
                    'https://maker:password@hub.example.org', 'https://hub.example.org/?code=123'):
        linked.route('**/api/session', lambda route: route.fulfill(
            json={'role': 'viewer', 'hub_public_origin': address}), times=1)
        linked.goto(page.url)
        expect(linked.locator('#sessionRole')).to_have_text('Viewer access')
        expect(linked.locator('#suiteSwitcher')).to_be_hidden()
        for link in ('#openHub', '#sketchHub'):
            assert linked.locator(link).get_attribute('href') is None
    linked.close()

    # WebKit lowercases hostnames and strips the default port on message origins.
    page.context.route('https://hub.example.org/**', lambda route: route.fulfill(
        content_type='text/html', body="""<body><script>
          const id = location.hash.split('=')[1];
          window.onmessage = e => {
            if (e.data.id === id && e.data.type === 'enmesh.review.offer.v1')
              document.body.textContent = e.data.offer.name;
          };
          opener.postMessage({type: 'enmesh.review.request.v1', id}, 'http://127.0.0.1:PORT');
        </script></body>""".replace('PORT', str(server.server_port))))
    page.evaluate("""() => {
      const send = document.createElement('button');
      send.id = 'testReview';
      send.textContent = 'Send test review';
      send.onclick = () => sendReview('https://HUB.example.org:443', 'job', 'reviewed',
        async () => ({name: 'Case'}), send);
      document.body.prepend(send);
    }""")
    with page.expect_popup() as popup:
        page.locator('#testReview').click()
    expect(popup.value.locator('body')).to_have_text('Case')
    popup.value.close()
    page.locator('#testReview').evaluate('button => button.remove()')
    page.get_by_role('button', name='Settings', exact=True).click()
    dialog = page.get_by_role('dialog')
    expect(dialog).to_be_visible()
    dialog.get_by_role('button', name='Add profile').click()
    dialog.locator('#newProfileName').fill('Workshop PLA')
    dialog.locator('#orcaMachine').fill('Example 0.4 nozzle')
    dialog.locator('#orcaMachine').dispatch_event('change')
    expect(dialog.locator('#orcaProcess')).to_be_enabled()
    dialog.locator('#defaultProfile').check()
    dialog.get_by_role('button', name='Save profile').click()
    expect(dialog.locator('#savedProfiles')).to_contain_text('Workshop PLA')
    expect(dialog.locator('#savedProfiles')).to_contain_text('0.20mm Standard')
    expect(page.locator('#profile')).to_have_value('saved-2')
    dialog.get_by_role('button', name='Add profile').click()
    dialog.locator('#orcaMachine').fill('Example 0.4 nozzle')
    dialog.locator('#orcaMachine').dispatch_event('change')
    expect(dialog.locator('#orcaProcess')).to_be_enabled()
    dialog.get_by_role('button', name='Cancel').click()
    dialog.get_by_role('button', name='Add profile').click()
    assert dialog.locator('#orcaMachine').input_value() == ''
    assert dialog.locator('#orcaProcess').is_disabled()
    dialog.get_by_role('button', name='Cancel').click()
    dialog.get_by_role('button', name='Add profile').click()
    dialog.get_by_role('button', name='Import my presets').click()
    dialog.locator('#newProfileName').fill('Imported')
    for kind in ('Machine', 'Process', 'Filament'):
        dialog.locator('#import' + kind).set_input_files({
            'name': kind.lower() + '.json', 'mimeType': 'application/json',
            'buffer': json.dumps({'name': kind.lower(), 'type': kind.lower()}).encode()})
    dialog.get_by_role('button', name='Save profile').click()
    expect(dialog.locator('#savedProfiles')).to_contain_text('Imported')
    dialog.get_by_role('button', name='Add profile').click()
    dialog.get_by_role('button', name='Import my presets').click()
    dialog.locator('#newProfileName').fill('Mixed')
    dialog.locator('#orcaMachine').fill('Example 0.4 nozzle')
    dialog.locator('#orcaMachine').dispatch_event('change')
    expect(dialog.locator('#orcaProcess')).to_be_enabled()
    dialog.locator('#importFilament').set_input_files({
        'name': 'custom-filament.json', 'mimeType': 'application/json',
        'buffer': json.dumps({'name': 'Custom filament', 'type': 'filament'}).encode()})
    dialog.get_by_role('button', name='Save profile').click()
    expect(dialog.locator('#savedProfiles')).to_contain_text('Mixed')
    dialog.get_by_role('button', name='Add profile').click()
    dialog.get_by_role('button', name='Import my presets').click()
    dialog.locator('#newProfileName').fill('Derived machine')
    dialog.locator('#orcaMachine').fill('Example 0.4 nozzle')
    dialog.locator('#orcaMachine').dispatch_event('change')
    expect(dialog.locator('#orcaProcess')).to_be_enabled()
    dialog.locator('#importMachine').set_input_files({
        'name': 'derived-machine.json', 'mimeType': 'application/json',
        'buffer': json.dumps({'name': 'Derived machine', 'type': 'machine',
                              'inherits': 'Example 0.4 nozzle'}).encode()})
    dialog.get_by_role('button', name='Save profile').click()
    expect(dialog.locator('#savedProfiles')).to_contain_text('Derived machine')
    assert isinstance(created_profiles[-1]['machine'], dict)
    assert created_profiles[-1]['process'] == '0.20mm Standard'
    assert created_profiles[-1]['filament'] == 'Generic PLA'
    dialog.get_by_role('tab', name='CAD connection').click()
    dialog.get_by_label('Connection for new revisions').select_option('hosted')
    dialog.get_by_role('button', name='Test and save').click()
    expect(dialog.locator('#cadStatus')).to_have_text('Connection tested and saved.')
    assert cad_backend[0] == 'hosted'
    dialog.get_by_role('button', name='Close settings').click()
    assert not page.locator('#designHistory').evaluate('(node) => node.open')
    assert not page.locator('#jobHistory').evaluate('(node) => node.open')
    page.locator('#designHistory summary').click()
    page.locator('#projects button').first.wait_for()
    page.locator('#projects button[data-project="visual"]').click()
    expect(page.locator('#geometry img.visual-review')).to_be_visible()
    expect(page.locator('#viewAngle')).to_have_value('review')
    page.locator('#viewAngle').select_option('iso')
    expect(page.locator('#geometry svg')).to_be_visible()
    page.locator('#designHistory summary').click()
    assert page.locator('#reviewCard').is_hidden()
    page.locator('#projects button[data-project="cup"]').click()
    page.get_by_text('Outside diameter', exact=True).wait_for()
    assert 'Floor' in page.locator('#measurements').inner_text()
    downloads = page.locator('#downloads summary')
    more = page.locator('#moreActions summary')
    expect(page.locator('#revisionDetails')).to_be_hidden()
    downloads.click()
    expect(page.locator('#downloadModel')).to_be_visible()
    expect(page.locator('#downloadModel')).to_have_attribute('href', '/api/projects/cup/revisions/two/model')
    expect(page.locator('#downloadStep')).to_be_hidden()
    expect(page.locator('#downloadStl')).to_be_hidden()
    more.click()
    expect(page.locator('#downloadModel')).to_be_hidden()
    expect(page.locator('#openDesktop')).to_be_visible()
    page.locator('#openDesktop').press('Escape')
    expect(more).to_be_focused()
    expect(page.locator('#openDesktop')).to_be_hidden()
    downloads.click()
    page.locator('#measurements').click()
    expect(page.locator('#downloadModel')).to_be_hidden()
    page.locator('#designHistory summary').click()
    page.locator('#projects button[data-project="plate"]').click()
    page.get_by_text('Length × width × thickness', exact=True).wait_for(timeout=3000)
    assert page.locator('#reviewCard').is_hidden()
    page.locator('#jobHistory summary').click()
    page.locator('#jobs button[data-job="old-job"]').click()
    assert page.locator('#reviewCard').is_visible()
    assert page.locator('.preview-card').is_hidden()
    assert page.locator('#sliceRevision').is_hidden()
    assert not page.locator('#jobHistory').evaluate('(node) => node.open')
    page.locator('#importTab').click()
    assert page.locator('#reviewCard').is_hidden()
    assert page.locator('#importCard').is_visible()
    assert page.locator('#geometry svg').count() == 0
    page.locator('#model').set_input_files({'name': 'cup.sc', 'mimeType': 'application/octet-stream', 'buffer': b'preview fixture'})
    assert page.locator('#importCard').is_visible()
    assert page.locator('#assistantCard').is_hidden()
    page.locator('#previewImport').click()
    page.locator('#sourceName').get_by_text('Import · cup.sc').wait_for()
    expect(page.locator('#revisionTools')).to_be_hidden()
    assert page.locator('#geometry svg').count() == 1
    expect(page.locator('.preview-caption')).to_have_text('36 × 36 × 24 mm')
    page.locator('#geometry').press('ArrowRight')
    expect(page.locator('#viewAngle')).to_have_value('orbit')
    page.locator('#geometry').press('Home')
    expect(page.locator('#viewAngle')).to_have_value('iso')
    assert page.locator('#sliceRevision').is_enabled()
    page.locator('#model').set_input_files({'name': 'assembly.sc', 'mimeType': 'application/octet-stream', 'buffer': b'assembly'})
    page.locator('#previewImport').click()
    expect(page.locator('#measurements')).to_contain_text('Overall Width')
    page.locator('#prepareSlice').click()
    expect(page.locator('#sliceRevision')).to_be_disabled()
    page.locator('#cadSelection').select_option('body:2')
    expect(page.locator('#geometry line.selection')).to_have_count(12)
    expect(page.locator('.preview-caption')).to_have_text('Block 2 · 10 × 10 × 10 mm')
    expect(page.locator('#measurements')).to_contain_text('36 mm')
    page.locator('#cadSelection').select_option('plate')
    expect(page.locator('#geometry line.selection')).to_have_count(0)
    page.locator('#backToDesign').click()
    page.locator('#designHistory summary').click()
    page.locator('#projects button[data-project="plate"]').click()
    page.locator('#message').fill('Add an angled foot')
    page.locator('#sendMessage').click()
    page.get_by_text('Building and inspecting the model', exact=False).wait_for()
    assert calls[0]['revision_id'] == 'one' and calls[0]['request_id']
    page.reload()
    page.get_by_text('Building and inspecting the model', exact=False).wait_for()
    assert page.locator('#sendMessage').is_disabled()
    runs['plate'] = {'id': 'run1', 'state': 'ready', 'revision_id': 'three', 'message': 'Foot ready'}
    projects['plate']['revisions'].append(new_rev)
    page.get_by_text('Revision ready for review.').wait_for()
    page.locator('#revisionDetails summary').click()
    page.get_by_text('Foot length', exact=True).wait_for()
    assert page.locator('#geometry svg line').count() == 3
    assert page.locator('#revision').input_value() == 'three'
    page.locator('#message').fill('Revise this foot')
    page.locator('#sendMessage').click()
    page.get_by_text('Building and inspecting the model', exact=False).wait_for()
    runs['plate'] = {'id': 'run1', 'state': 'failed', 'message': 'Cannot measure this edit.'}
    expect(page.locator('#previewStatus')).to_have_text('Preview failed. Cannot measure this edit.')
    expect(page.locator('#geometry svg')).to_be_visible()
    assert page.locator('#revision').input_value() == 'three'
    page.locator('#message').fill('Try a separate change')
    page.locator('#sendMessage').click()
    page.get_by_text('Building and inspecting the model', exact=False).wait_for()
    page.locator('#importTab').click()
    runs['plate'] = {'id': 'run1', 'state': 'ready', 'revision_id': 'three'}
    page.wait_for_timeout(1150)
    assert page.locator('#geometry svg').count() == 0
    assert page.locator('#sliceRevision').is_disabled()
    assert not failures, failures
    for width, height in [(1440, 900), (390, 844)]:
        runs.clear()
        projects.pop('fresh', None)
        screen = browser.new_page(viewport={'width': width, 'height': height}, is_mobile=width < 600)
        errors = []
        screen.on('pageerror', lambda error: errors.append(str(error)))
        screen.route('**/api/**', respond)
        screen.goto('http://127.0.0.1:' + str(server.server_port) + '/index.html')
        screen.locator('#newProject').click()
        screen.locator('#message').fill('Make a guide with a through bore')
        screen.locator('#sendMessage').click()
        screen.get_by_text('Building and inspecting the model', exact=False).wait_for()
        progress = screen.locator('.preview-card #previewStatus')
        expect(progress).to_be_in_viewport()
        expect(progress).to_contain_text('attempt 1')
        runs['fresh'].update(phase='repairing', attempt=2)
        expect(progress).to_contain_text('Revising the build · attempt 2')
        assert calls[-1]['revision_id'] is None
        projects['fresh']['revisions'].append({**new_rev, 'id': 'base'})
        runs['fresh'] = {'id': 'run1', 'state': 'ready', 'revision_id': 'base'}
        screen.get_by_text('Revision ready for review.').wait_for()
        expect(progress).to_be_hidden()
        assert screen.locator('#revision').input_value() == 'base'
        assert screen.locator('#geometry svg').count() == 1
        screen.locator('#message').fill('Add two mounting holes')
        screen.locator('#sendMessage').click()
        screen.get_by_text('Building and inspecting the model', exact=False).wait_for()
        assert calls[-1]['revision_id'] == 'base'
        projects['fresh']['revisions'].append({**new_rev, 'id': 'changed'})
        runs['fresh'] = {'id': 'run1', 'state': 'ready', 'revision_id': 'changed'}
        screen.get_by_text('Revision ready for review.').wait_for()
        assert screen.locator('#revision').input_value() == 'changed'
        assert screen.locator('#prepareSlice').is_visible()
        screen.locator('#prepareSlice').click()
        assert screen.locator('#sliceSetup').is_visible()
        screen.locator('#viewAngle').select_option('top')
        assert screen.locator('#sliceSetup').is_visible()
        screen.locator('#profile').select_option('sample')
        slice_status = 'queued'
        screen.locator('#sliceRevision').click()
        screen.locator('#reviewCard').wait_for(state='visible')
        assert slice_calls[-1] == ('fresh', 'changed', {'profile_id': 'sample'})
        workspace = screen.locator('.preview-footer')
        review_status = screen.locator('#reviewContent .status')
        download = screen.get_by_role('link', name='Download G-code')
        for slice_status, message in [('queued', 'Slice queued.'), ('processing', 'Slice processing.'),
                                      ('ready', 'G-code ready.')]:
            expect(review_status).to_have_text(slice_status)
            expect(workspace.get_by_text(message, exact=True)).to_be_visible()
            if slice_status != 'ready':
                expect(download).to_be_hidden()
                expect(screen.get_by_role('button', name='Save to Printbuddy')).to_be_hidden()
        expect(workspace).not_to_contain_text('Slice queued.')
        expect(download).to_have_attribute('href', '/api/jobs/new-job/gcode')
        save = screen.get_by_role('button', name='Save to Printbuddy')
        save.click()
        expect(screen.get_by_role('alert')).to_have_text('Library unavailable')
        save.click()
        expect(screen.get_by_role('link', name='Open in Printbuddy')).to_have_attribute(
            'href', 'https://library.example/gcode-viewer?library_file=42')
        expect(save).to_be_hidden()
        screen.locator('#viewAngle').select_option('front')
        assert screen.locator('#reviewCard').is_visible()
        assert screen.evaluate('document.documentElement.scrollWidth <= document.documentElement.clientWidth')
        if width < 600:
            for button in screen.locator('button:visible').all():
                assert button.bounding_box()['width'] <= width
        screen.get_by_role('button', name='Back to design', exact=True).click()
        expect(workspace).not_to_contain_text('G-code ready.')
        assert not errors, errors
        screen.close()
    projects['unfinished'] = {'id': 'unfinished', 'messages': [], 'revisions': []}
    problem = browser.new_page(**playwright.devices['iPhone 13'])
    problem.route('**/api/**', respond)
    runs['unfinished'] = {'id': 'pending', 'state': 'queued'}
    problem.goto(f'http://127.0.0.1:{server.server_port}/index.html?design=unfinished')
    status = problem.locator('#previewStatus')
    expect(status).to_have_text('Waiting to start…')
    runs['unfinished'].update(state='needs_input', message='How wide is the opening?')
    expect(status).to_contain_text('Waiting for your answer')
    expect(problem.locator('#assistantNotice')).to_have_text('How wide is the opening?')
    problem.locator('#message').fill('Make the opening 8 mm wide')
    problem.locator('#sendMessage').click()
    expect(status).to_contain_text('Building')
    runs['unfinished'].update(state='failed', message='Cannot measure the opening.',
                              message_input='Make the opening 8 mm wide')
    for reload_page in (False, True):
        if reload_page:
            problem.reload()
        expect(status).to_have_text('Preview failed. Cannot measure the opening.')
        expect(status).to_be_visible()
        expect(problem.locator('#message')).to_have_value('Make the opening 8 mm wide')
        expect(problem.locator('#geometry svg')).to_have_count(0)
    problem.close()
    # A session can expire before project creation or before the assistant run starts.
    for with_revision in (False, True):
        runs.clear()
        recovery = browser.new_page(**playwright.devices['iPhone 13'])
        recovery.route('**/api/**', respond)
        url = f'http://127.0.0.1:{server.server_port}/index.html'
        if with_revision:
            url += '?design=plate&rev=one'
        recovery.goto(url)
        expect(recovery.locator('#assistantState')).to_contain_text('Ready')
        if with_revision:
            expect(recovery.locator('#revision')).to_have_value('one')
        draft = 'Widen the foot' if with_revision else 'Make a support foot'
        editor = recovery.locator('#message')
        editor.fill(draft)
        endpoint = '**/api/projects/plate/runs' if with_revision else '**/api/projects'
        def reject_submission(route):
            if route.request.method == 'POST':
                route.fulfill(status=401, json={'error': 'Sign in to Enmesh Studio'})
            else:
                route.fallback()
        recovery.route(endpoint, reject_submission)
        starting_calls = len(calls)
        recovery.locator('#sendMessage').click()
        login = recovery.get_by_role('link', name='Sign in again')
        expect(login).to_be_focused()
        expect(login).to_be_visible()
        expect(login).to_have_attribute('href', '/auth/login')
        expect(login).to_have_attribute('target', '_blank')
        expect(editor).to_have_value(draft)
        assert recovery.url == url
        assert len(calls) == starting_calls
        recovery.unroute(endpoint, reject_submission)
        recovery.locator('#sendMessage').click()
        expect(recovery.locator('#previewStatus')).to_contain_text('Building')
        assert len(calls) == starting_calls + 1
        assert calls[-1]['message'] == draft
        assert calls[-1]['revision_id'] == ('one' if with_revision else None)
        expect(login).to_be_hidden()
        recovery.close()
    runs.clear()
    narrow = browser.new_page(viewport={'width': 320, 'height': 700}, is_mobile=True)
    narrow.route('**/api/**', respond)
    narrow.on('pageerror', lambda error: failures.append(str(error)))
    previews = []
    held = []

    def preview(route):
        design = route.request.post_data_json
        previews.append(design)
        if len(previews) == 1:
            held.append(route)
            return
        if len(previews) == 2:
            route.fulfill(json={"busy": True})
            return
        if design.get('template') == 'window-v1' and design['variables']['Margin'] <= 4:
            route.fulfill(json={'error': 'Increase the edge margin.', 'invalid': True})
            return
        if design.get('template') == 'window-v1' and design['variables']['Margin'] == 7:
            route.fulfill(json={'error': 'Preview unavailable.'})
            return
        depth = design['variables'].get('thickness', design['variables'].get('Thickness', 4))
        route.fulfill(json={
            'mesh': {'points': [[-38, -21, depth], [38, -21, depth], [38, 21, depth], [-38, 21, depth]],
                     'faces': [[0, 1, 2], [0, 2, 3]]},
            'measurements': {'bbox_min_mm': [-38, -21, 0], 'bbox_max_mm': [38, 21, depth],
                             'bbox_mm': [76, 42, depth]}})

    narrow.route('**/api/manual/preview', preview)
    narrow.goto('http://127.0.0.1:' + str(server.server_port) + '/index.html')
    narrow.locator('#manualTab').click()
    with narrow.expect_request('**/api/manual/preview'):
        narrow.locator('#openManual').click()
    narrow.locator('#cadMore').click()
    held.pop().fulfill(json={'error': 'Stale result'})
    expect(narrow.locator('#cadSize3d')).to_have_text('76 × 42 × 5 mm')
    expect(narrow.locator('#cadPreviewStatus')).to_have_text('Live solid')
    assert len(previews) == 3
    assert previews[-1]['features'][0]['depth'] == 'thickness'
    assert previews[-1]['variables']['thickness'] == 5
    narrow.locator('#cadUndo').click()
    expect(narrow.locator('#cadSize3d')).to_have_text('76 × 42 × 4 mm')
    handle = narrow.locator('[data-grip=width]')
    handle.scroll_into_view_if_needed()
    box = handle.bounding_box()
    x, y = box['x'] + box['width']/2, box['y'] + box['height']/2
    narrow.mouse.move(x, y)
    narrow.mouse.down()
    narrow.mouse.move(x + 15, y, steps=4)
    narrow.mouse.up()
    assert float(narrow.get_by_label('width', exact=True).input_value()) > 76
    narrow.locator('#cadUndo').click()
    expect(narrow.get_by_label('width', exact=True)).to_have_value('76')
    narrow.get_by_role('combobox', name='Corners').select_option('fillet')
    narrow.get_by_role('button', name='Shell · open top').click()
    expect(narrow.locator('#cadDown')).to_be_disabled()
    narrow.locator('#cadCopy').click()
    expect(narrow.get_by_role('combobox', name='Method', exact=True)).to_be_enabled()
    expect(narrow.get_by_role('combobox', name='Plane', exact=True)).to_be_enabled()
    for _ in range(3):
        narrow.locator('#cadUndo').click()
    narrow.locator('#cadList button').nth(1).click()
    expect(narrow.locator('[data-grip=diameter]')).to_be_visible()
    assert narrow.locator('#cad').evaluate('(el) => el.scrollWidth <= el.clientWidth')
    narrow.get_by_text('Linear pattern', exact=True).click()
    narrow.locator('#cadPattern').click()
    expect(narrow.locator('#cadSketch circle')).to_have_count(4)
    narrow.locator('#cadUndo').click()
    narrow.get_by_role('button', name='Add counterbore').click()
    narrow.locator('#cadCount').fill('26')
    narrow.locator('#cadPattern').click()
    expect(narrow.locator('#cadMessage')).to_contain_text('256-command limit')
    narrow.locator('#cadUndo').click()
    narrow.locator('#cadList button').nth(2).click()
    narrow.get_by_text('Sketch constraints', exact=True).click()
    narrow.locator('#cadSource').select_option('1')
    narrow.locator('#cadRelation').select_option('flipx')
    narrow.locator('#cadRelate').click()
    expect(narrow.get_by_label('Center X', exact=True)).to_have_value('-F1.x')
    narrow.locator('#cadRelate').click()
    expect(narrow.locator('#cadMessage')).to_contain_text('Conflicting constraint')
    narrow.locator('#cadTemplate').select_option('fit')
    narrow.locator('#cadApply').click()
    expect(narrow.locator('#cadSketch circle')).to_have_count(4)
    narrow.locator('#cadList button').nth(1).click()
    expect(narrow.locator('#cadDiameter')).to_have_text('Ø 7.9 mm total')
    narrow.get_by_label('Fit preset').select_option('0.15')
    expect(narrow.locator('#cadDiameter')).to_have_text('Ø 8.15 mm total')
    narrow.locator('#cadUndo').click()
    expect(narrow.locator('#cadDiameter')).to_have_text('Ø 7.9 mm total')
    narrow.locator('#cadRedo').click()
    expect(narrow.locator('#cadDiameter')).to_have_text('Ø 8.15 mm total')
    narrow.locator('#cadTemplate').select_option('window-v1')
    narrow.locator('#cadApply').click()
    inputs = narrow.locator('#cadInputs')
    expect(narrow.locator('#cadEnvelope')).to_have_text('80 × 44 × 6')

    def suggest_external(route):
        data = route.request.post_data_json
        assert data["mode"] in ("prompt", "review")
        route.fulfill(json=suggest(data))

    narrow.route('**/api/manual/suggestions', suggest_external)
    narrow.locator('#cadSuggest').click()
    expect(narrow.locator('#suggestAsk')).to_be_hidden()
    for note, fields, valid in (('Hole 9 mm', ['Hole'], False),
                                ('Outside width 96 mm, margin 8 mm', ['OutsideX', 'Margin'], True)):
        narrow.locator('#suggestNote').fill(note)
        expect(narrow.locator('#suggestApply')).to_be_disabled()
        narrow.locator('#suggestCopy').click()
        expect(narrow.locator('#suggestPrompt')).to_be_visible()
        prompt = narrow.locator('#suggestPrompt').input_value()
        answer = json.loads(prompt.rsplit('other fields: ', 1)[1])
        narrow.locator('#suggestReply').fill(json.dumps(dict(answer, fields=fields)))
        narrow.locator('#suggestCheck').click()
        expect(narrow.locator('#suggestResult')).to_be_visible()
        if not valid:
            expect(narrow.locator('#suggestStatus')).to_contain_text('seat wider')
            expect(narrow.locator('#suggestApply')).to_be_disabled()
            narrow.locator('#suggestExternal summary').click()
    expect(narrow.locator('#suggestSize')).to_contain_text('96 × 44 × 6')
    expect(narrow.locator('#suggestRows')).to_contain_text('Spacing X')
    assert narrow.locator('#suggestDialog').evaluate('el => el.scrollWidth <= el.clientWidth')
    expect(inputs.get_by_label('Spacing X')).to_have_value('64')
    narrow.locator('#suggestApply').click()
    expect(inputs.get_by_label('Spacing X')).to_have_value('80')
    narrow.locator('#cadUndo').click()
    expect(inputs.get_by_label('Spacing X')).to_have_value('64')
    inputs.get_by_label('Spacing X').fill('80')
    expect(narrow.locator('#cadEnvelope')).to_have_text('96 × 44 × 6')
    inputs.get_by_label('Edge margin').fill('3')
    expect(narrow.locator('#cadSave')).to_be_disabled()
    expect(narrow.locator('#cadProblem')).to_contain_text('edge margin')
    expect(narrow.locator('#cadSave')).to_be_disabled()
    narrow.locator('#cadUndo').click()
    expect(inputs.get_by_label('Edge margin')).to_have_value('8')
    expect(narrow.locator('#cadSave')).to_be_enabled()
    assert previews[-1]['variables']['SpacingX'] == 80
    inputs.get_by_label('Edge margin').fill('7')
    expect(narrow.locator('#cadProblem')).to_contain_text('check the part on save')
    expect(narrow.locator('#cadSave')).to_be_enabled()
    narrow.locator('#cadUndo').click()
    expect(narrow.locator('#cadProblem')).to_be_empty()
    assert narrow.locator('#cad').evaluate('el => el.scrollWidth <= el.clientWidth')
    narrow.locator('#cadCustomize').click()
    expect(narrow.locator('#cadFields')).to_be_visible()
    expect(inputs).to_be_hidden()
    narrow.locator('#cadUndo').click()
    expect(inputs.get_by_label('Spacing X')).to_have_value('80')
    narrow.locator('#cadClose').click()
    narrow.locator('#designHistory summary').click()
    narrow.locator('#projects button[data-project="plate"]').click()
    narrow.locator('#prepareSlice').click()
    narrow.locator('#profile').select_option('long')
    assert narrow.evaluate('document.documentElement.scrollWidth <= document.documentElement.clientWidth')
    assert narrow.locator('#viewAngle').evaluate('(el) => parseFloat(getComputedStyle(el).paddingRight) >= 32')
    assert narrow.locator('#profile').evaluate('(el) => parseFloat(getComputedStyle(el).paddingRight) >= 32')
    narrow.get_by_role('button', name='Settings', exact=True).click()
    narrow.get_by_role('button', name='Add profile').click()
    assert narrow.evaluate('document.documentElement.scrollWidth <= document.documentElement.clientWidth')
    assert narrow.locator('#workspaceSettings').evaluate('(el) => el.scrollWidth <= el.clientWidth')
    narrow.get_by_role('button', name='Close settings').click()

    # A reply for an older note must never enable Apply, even if the dialog stays open.
    pending = []
    narrow.route('**/api/assistant', lambda route: route.fulfill(
        json={'configured': True, 'provider': 'ollama', 'model': 'fixture'}))
    narrow.route('**/api/manual/suggestions', lambda route: pending.append(route))
    narrow.goto(f'http://127.0.0.1:{server.server_port}/index.html')
    expect(narrow.locator('#assistantState')).to_contain_text('fixture')
    narrow.locator('#manualTab').click()
    narrow.locator('#openManual').click()
    narrow.locator('#cadTemplate').select_option('window-v1')
    narrow.locator('#cadApply').click()
    narrow.locator('#cadSuggest').click()
    expect(narrow.locator('#suggestNotice')).to_contain_text('ollama · fixture')
    narrow.locator('#suggestNote').fill('Hole spacing X 80 mm')
    assert not pending
    with narrow.expect_request('**/api/manual/suggestions'):
        narrow.locator('#suggestAsk').click()
    expect(narrow.locator('#suggestAsk')).to_be_disabled()
    narrow.locator('#suggestNote').fill('Hole spacing X 90 mm')
    body = pending[0].request.post_data_json
    assert (body['mode'], body['provider'], body['model']) == ('ask', 'ollama', 'fixture')
    pending[0].fulfill(json={'fields': ['SpacingX'], 'values_mm': [80], 'size_mm': [96, 44, 6],
                             'inputs': dict(body['inputs'], SpacingX=80)})
    expect(narrow.locator('#suggestAsk')).to_be_enabled()
    expect(narrow.locator('#suggestApply')).to_be_disabled()
    expect(narrow.locator('#suggestResult')).to_be_hidden()
    expect(inputs.get_by_label('Spacing X')).to_have_value('64')
    assert not failures, failures
    narrow.close()
    projects['block'] = {'id': 'block', 'messages': [], 'revisions': [{
        'id': 'original', 'measurements': plate, 'manual': {'variables': {'BlockLength': 20}, 'features': []},
        'source_sha256': 'a' * 64, 'step_sha256': 'b' * 64, 'mesh_sha256': 'c' * 64}]}
    draft = browser.new_page(viewport={'width': 390, 'height': 844}, is_mobile=True)
    draft.route('**/api/**', respond)
    spacing = {'kind': 'spacing', 'first': 2, 'second': 3, 'target_mm': 17}
    def check_draft(route):
        body = route.request.post_data_json
        assert body['revision_id'] == 'original'
        if 'dimension' in body:
            route.fulfill(json={'prompt': 'Share BlockLength', 'holes': [
                {'feature': i, 'plane': 'XY', 'offset': 0, 'x': x, 'y': 0} for i, x in [(2, -6), (3, 6)]]})
        else:
            result = {}
            if 'constraint' in body:
                assert body['constraint'] == spacing
                result['constraint_result'] = {'label': 'Holes 2 and 3', 'target_mm': 17, 'actual_mm': 17}
            route.fulfill(json={'dimension': 'BlockLength', 'before_mm': 20, 'value_mm': 25,
                                'before_size_mm': [20, 10, 3], 'size_mm': [25, 10, 3],
                                'volume_mm3': 750, 'review_token': 'fixture', **result})
    draft.route('**/api/projects/block/drafts/review', check_draft)
    previous_calls = len(calls)
    draft.goto(f'http://127.0.0.1:{server.server_port}/index.html?design=block&rev=original')
    expect(draft.locator('#openFit')).to_be_visible()
    controls = draft.locator('#revisionTools > *')
    for width, columns in [(390, 2), (1366, 4), (320, 2)]:
        draft.set_viewport_size({'width': width, 'height': 844})
        boxes = [control.bounding_box() for control in controls.all()]
        assert len(boxes) == 4
        assert len({box['y'] for box in boxes}) == 4 // columns
        for index, box in enumerate(boxes):
            assert box['x'] >= 0 and box['x'] + box['width'] <= width
            if index % columns:
                prev = boxes[index - 1]
                assert box['x'] - prev['x'] - prev['width'] >= 8
    draft.set_viewport_size({'width': 390, 'height': 844})
    draft.locator('#downloads summary').click()
    for element, suffix in [('downloadStl', 'stl'), ('downloadStep', 'step'), ('downloadModel', 'model')]:
        link = draft.locator('#' + element)
        expect(link).to_be_visible()
        expect(link).to_have_attribute('href', '/api/projects/block/revisions/original/' + suffix)
    assert draft.locator('.preview-footer').evaluate('el => el.scrollWidth <= el.clientWidth')
    draft.locator('#moreActions summary').click()
    expect(draft.locator('#adaptRevision')).to_be_visible()
    expect(draft.locator('#saveManyfold')).to_be_hidden()
    expect(draft.locator('#saveEnmeshHub')).to_be_hidden()
    draft.keyboard.press('Escape')
    draft.locator('#openDraft').click()
    expect(draft.locator('#draftPrompt')).to_have_value('Share BlockLength')
    expect(draft.locator('#draftSave')).to_be_disabled()
    draft.locator('#draftInput').fill('{"dimension":"BlockLength","ref":"sample","value_mm":25,"size_mm":[25,10,3]}')
    draft.locator('#draftCheck').click()
    expect(draft.locator('#draftSave')).to_be_enabled()
    expect(draft.locator('#draftRows .changed')).to_have_count(2)
    expect(draft.locator('#draftVerified')).to_contain_text('reply only')
    assert draft.locator('#draftDialog').evaluate('el => el.scrollWidth <= el.clientWidth')
    draft.locator('#draftEdit').click()
    draft.locator('#draftKind').select_option('spacing')
    draft.locator('#draftTarget').fill('17')
    draft.locator('#draftFirst').select_option('2')
    draft.locator('#draftSecond').select_option('2')
    draft.locator('#draftCheck').click()
    expect(draft.locator('#draftStatus')).to_contain_text('different holes')
    expect(draft.locator('#draftSave')).to_be_disabled()
    draft.locator('#draftSecond').select_option('3')
    assert draft.locator('#draftDialog').evaluate('el => el.scrollWidth <= el.clientWidth')
    draft.locator('#draftCheck').click()
    expect(draft.locator('#draftVerified')).to_contain_text('Target 17 mm')
    expect(draft.locator('#draftSave')).to_be_enabled()
    draft.locator('#draftEdit').click()
    draft.locator('#draftTarget').fill('16')
    expect(draft.locator('#draftSave')).to_be_disabled()
    draft.locator('#draftDismiss').click()
    draft.locator('#openDraft').click()
    expect(draft.locator('#draftInput')).to_have_value('')
    expect(draft.locator('#draftKind')).to_have_value('')
    expect(draft.locator('#draftTarget')).to_have_value('')
    assert len(calls) == previous_calls
    draft.close()
    del projects['block']
    manual = browser.new_page(viewport={'width': 390, 'height': 844}, is_mobile=True)
    manual.route('**/api/**', respond)
    manual.add_init_script('window.open = () => null')
    manual.goto(f'http://127.0.0.1:{server.server_port}/index.html?design=cup&rev=two')
    manual.locator('#moreActions summary').click()
    manual.get_by_role('button', name='Edit a copy in your CAD tool').click()
    expect(manual.locator('#openDesktop')).to_be_hidden()
    expect(manual.get_by_role('link', name='Continue to your CAD tool')).to_have_attribute(
        'href', 'https://desktop.example')
    projects['cup']['revisions'].append({**new_rev, 'id': 'edited', 'origin': 'desktop', 'parent_id': 'two'})
    manual.locator('#editFile').set_input_files({'name':'edit.sc','mimeType':'application/octet-stream','buffer':b'changed'})
    expect(manual.locator('#revision')).to_have_value('edited', timeout=10000)
    expect(manual.locator('#sourceName')).to_contain_text('CAD edit')
    manual.locator('#revision').select_option('two')
    manual.evaluate("window.dispatchEvent(new Event('focus'))")
    expect(manual.locator('#sourceName')).to_have_text('Revision 1')
    manual.reload()
    manual.get_by_role('button', name='Recover edit').click()
    expect(manual.locator('#revision')).to_have_value('edited')
    manual.get_by_role('button', name='Close edit').click()
    expect(manual.locator('#editActions')).to_be_hidden()
    manual.close()

    desktop_url[0] = 'local'
    desktop_status.update(state='open', revision_id=None)
    local_edit = browser.new_page()
    local_failures = []
    local_edit.on('pageerror', lambda error: local_failures.append(str(error)))
    local_edit.on('console', lambda message: local_failures.append(message.text) if message.type == 'error' else None)
    local_edit.on('requestfailed', lambda request: local_failures.append(request.url))
    local_edit.on('response', lambda response: local_failures.append(f'{response.status} {response.url}')
                  if response.status >= 400 else None)
    local_edit.route('**/api/**', respond)
    local_edit.route('**/api/session', lambda route: route.fulfill(
        json={'role': 'maker', 'desktop': 'local', 'enmesh_hub': True, 'manyfold': True}))
    local_edit.route('**/api/projects/cup/revisions/two/enmesh-hub', lambda route: route.fulfill(
        json={'url': 'https://hub.example/cup'}))
    local_edit.goto(f'http://127.0.0.1:{server.server_port}/index.html?design=cup&rev=two')
    local_edit.locator('#moreActions summary').click()
    expect(local_edit.locator('#saveManyfold')).to_be_enabled()
    local_edit.locator('#saveEnmeshHub').click()
    expect(local_edit.locator('#enmeshHubModel')).to_be_visible()
    expect(local_edit.locator('#enmeshHubModel')).to_have_attribute('href', 'https://hub.example/cup')
    local_edit.locator('#moreActions summary').click()
    with local_edit.expect_download() as download_info:
        local_edit.get_by_role('button', name='Edit a copy in your CAD tool').click()
    assert download_info.value.suggested_filename == 'working-copy.sc'
    expect(local_edit.locator('#desktopNotice')).to_contain_text('Save edited revision')
    local_edit.locator('#newProject').click()
    expect(local_edit.locator('#enmeshHubModel')).to_be_hidden()
    assert not local_failures, local_failures
    local_edit.close()

    check_recovery(browser, f'http://127.0.0.1:{server.server_port}/index.html', respond)
    session_role[0] = 'viewer'
    viewer = browser.new_page(viewport={'width': 1024, 'height': 768})
    viewer.route('**/api/**', respond)
    viewer.route('**/api/session', lambda route: route.fulfill(
        json={'role': 'viewer', 'hub_public_origin': 'https://hub.example.org'}))
    viewer.goto('http://127.0.0.1:' + str(server.server_port) + '/index.html')
    expect(viewer.locator('#openHub')).to_have_attribute('href', 'https://hub.example.org')
    expect(viewer.locator('#manualTab')).to_be_hidden()
    viewer.locator('#designHistory summary').click()
    viewer.locator('#projects button[data-project="plate"]').click()
    viewer.locator('#geometry svg').wait_for()
    assert viewer.locator('#newProject').is_hidden()
    assert viewer.locator('#prepareSlice').is_hidden()
    assert viewer.locator('#sliceRevision').is_hidden()
    expect(viewer.locator('#moreActions')).to_be_hidden()
    expect(viewer.locator('#openFit')).to_be_hidden()
    viewer.locator('#downloads summary').click()
    expect(viewer.locator('#downloadModel')).to_be_visible()
    viewer.close()
    browser.close()
server.shutdown()
print('Workspace describe, revise, slice and source switching passed')

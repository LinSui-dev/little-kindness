import io
import secrets
from contextlib import closing

import pytest
from openpyxl import load_workbook

ADMIN = '/api/v1/admin'
PUBLIC = '/api/v1/public'


def bearer(token):
    return {'Authorization': 'Bearer ' + token}


def test_public_does_not_expose_admin_or_inventory(database, pool, api_clients):
    _, public = api_clients
    assert public.get(ADMIN + '/config').status_code == 404
    activity = public.get(PUBLIC + '/activity')
    assert activity.status_code == 200
    assert not {'available', 'hidden', 'reserve', 'token_hash'} & activity.json()['data'].keys()
    assert activity.headers['cache-control'] == 'no-store'


def test_home_bootstrap_escapes_html_and_reflects_activity(database, pool, api_clients):
    import json
    import re
    _, public = api_clients
    malicious = '</script><script>alert(1)</script>'
    with database.write() as c:
        database.run(c, 'UPDATE activity_config SET description=? WHERE id=1', (malicious,))
    response = public.get('/')
    assert response.status_code == 200
    assert response.headers['cache-control'] == 'no-cache'
    payload = re.search(r'<script id="activity-bootstrap" type="application/json">(.*?)</script>', response.text).group(1)
    assert '<' not in payload
    assert json.loads(payload) == public.get(PUBLIC + '/activity').json()['data']
    assert malicious not in response.text


def test_admin_rejects_forged_host_and_origin(database, api_clients):
    admin, _ = api_clients
    assert admin.get(ADMIN + '/config', headers={'Host': 'attacker.example'}).status_code == 403
    assert admin.get(ADMIN + '/config', headers={'Origin': 'https://attacker.example'}).status_code == 403


def test_csrf_required_and_session_stable_across_tabs(database, api_clients):
    admin, _ = api_clients
    first = admin.get(ADMIN + '/session')
    second = admin.get(ADMIN + '/session')
    assert first.json()['data']['csrfToken'] == second.json()['data']['csrfToken']
    assert 'HttpOnly' in first.headers['set-cookie']
    assert 'SameSite=strict' in first.headers['set-cookie']
    response = admin.post(ADMIN + '/blessings', json={'content': '愿你拥有温暖而明亮的一天。'}, headers={'X-CSRF-Token': 'wrong'})
    assert response.status_code == 403
    assert admin.get(ADMIN + '/blessings').json()['data']['total'] == 0


def test_api_submit_draw_retry_and_restore(database, pool, request_factory, api_clients):
    _, public = api_clients
    body, token = request_factory()
    headers = {**bearer(token), 'Origin': 'http://127.0.0.1:8000'}
    pending = public.post(PUBLIC + '/participations', json=body, headers=headers)
    assert pending.status_code == 200
    assert pending.json()['data']['status'] == 'PENDING'
    first = public.post(PUBLIC + '/participations/draw', headers=headers)
    assert first.status_code == 200
    assert first.json()['data']['status'] == 'COMPLETED'
    assert public.get(PUBLIC + '/participations/current', headers=headers).json() == first.json()
    assert public.post(PUBLIC + '/participations/draw', headers=headers).json() == first.json()


@pytest.mark.parametrize('value', ['', 'Bearer tiny', 'Basic wrong'])
def test_invalid_credentials_are_rejected(database, api_clients, value):
    _, public = api_clients
    assert public.get(PUBLIC + '/participations/current', headers={'Authorization': value}).status_code == 401


def test_unknown_token_is_explicitly_not_found(database, api_clients):
    _, public = api_clients
    response = public.get(PUBLIC + '/participations/current', headers=bearer(secrets.token_urlsafe(32)))
    assert response.status_code == 404
    assert response.json()['code'] == 'NOT_FOUND'


def test_rate_limit_is_retryable(database, api_clients):
    _, public = api_clients
    headers = bearer(secrets.token_urlsafe(32))
    responses = [public.get(PUBLIC + '/participations/current', headers=headers) for _ in range(6)]
    assert [r.status_code for r in responses[:5]] == [404] * 5
    assert responses[-1].status_code == 429
    assert responses[-1].headers['retry-after'] == '2'


def test_public_rejects_cross_origin_post(database, pool, request_factory, api_clients):
    _, public = api_clients
    body, token = request_factory()
    response = public.post(PUBLIC + '/participations', json=body, headers={**bearer(token), 'Origin': 'https://attacker.example'})
    assert response.status_code == 403
    with database.read() as c:
        assert database.run(c, 'SELECT COUNT(*) FROM participations').scalar_one() == 0


def test_oversized_request_is_rejected_before_creating_records(database, pool, api_clients):
    _, public = api_clients
    response = public.post(PUBLIC + '/participations', content=b'x' * 17000, headers=bearer(secrets.token_urlsafe(32)))
    assert response.status_code == 413


@pytest.mark.parametrize('url', ['http://example.com', 'https://[broken', 'https://example.com:bad', 'https://example.com/?secret=x', 'https://user:pass@example.com', 'https://exa mple.com'])
def test_invalid_public_url_cannot_change_configuration(database, api_clients, url):
    admin, _ = api_clients
    before = admin.get(ADMIN + '/config').json()['data']['public_url']
    response = admin.patch(ADMIN + '/config', json={'public_url': url})
    assert response.status_code == 422
    assert admin.get(ADMIN + '/config').json()['data']['public_url'] == before


def test_user_text_is_immutable_but_type_edit_survives_config_changes(database, pool, request_factory, api_clients):
    admin, public = api_clients
    body, token = request_factory()
    assert public.post(PUBLIC + '/participations', json=body, headers=bearer(token)).status_code == 200
    row = admin.get(ADMIN + '/blessings?source=USER').json()['data']['items'][0]
    assert admin.patch(ADMIN + f'/blessings/{row["id"]}', json={'content': '不应被写入的新内容'}).status_code == 409
    assert admin.patch(ADMIN + '/config', json={'min_length': 100}).status_code == 200
    assert admin.patch(ADMIN + f'/blessings/{row["id"]}', json={'rarity': 'HIDDEN'}).status_code == 200
    after = admin.get(ADMIN + '/blessings?source=USER').json()['data']['items'][0]
    assert after['content'] == row['content']
    assert after['rarity'] == 'HIDDEN'


def test_partial_import_and_commit_retry_via_api(database, api_clients):
    admin, _ = api_clients
    preview = admin.post(ADMIN + '/imports/text/preview', json={'text': '愿你每天都能收获温暖与善意。\n短\n愿你每天都能收获温暖与善意。', 'rarity': 'HIDDEN'}).json()['data']
    assert (preview['valid'], preview['invalid']) == (2, 1)
    body = {'batchId': preview['batchId']}
    assert admin.post(ADMIN + '/imports/commit', json=body).json()['data']['imported'] == 2
    assert admin.post(ADMIN + '/imports/commit', json=body).json()['data']['alreadyCommitted']
    assert admin.get(ADMIN + '/blessings').json()['data']['total'] == 2


def test_excel_export_does_not_execute_formula(database, api_clients):
    admin, _ = api_clients
    response = admin.post(ADMIN + '/blessings', json={'content': '=SUM(1,2)', 'author': '+test'})
    assert response.status_code == 200
    exported = admin.get(ADMIN + '/exports/all')
    assert exported.status_code == 200
    book = load_workbook(io.BytesIO(exported.content), data_only=False)
    try:
        assert book.active['B2'].value == "'=SUM(1,2)"
        assert book.active['B2'].data_type == 's'
        assert book.active['C2'].value == "'+test"
    finally:
        book.close()


def test_template_can_be_previewed_and_qr_is_png(database, api_clients):
    admin, _ = api_clients
    template = admin.get(ADMIN + '/imports/template')
    preview = admin.post(ADMIN + '/imports/excel/preview', files={'file': ('template.xlsx', template.content, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')})
    assert preview.status_code == 200
    assert preview.json()['data']['valid'] == 2
    assert admin.patch(ADMIN + '/config', json={'public_url': 'https://example.com'}).status_code == 200
    assert admin.get(ADMIN + '/qrcode').content.startswith(b'\x89PNG\r\n\x1a\n')


def test_unknown_extra_fields_do_not_bypass_validation(database, pool, request_factory, api_clients):
    _, public = api_clients
    body, token = request_factory()
    response = public.post(PUBLIC + '/participations', json={**body, 'rarity': 'HIDDEN'}, headers=bearer(token))
    assert response.status_code == 422
    assert 'token' not in response.text

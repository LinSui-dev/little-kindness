from uuid import UUID
import json

from fastapi import Depends
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field

from . import services as s
from .database import ROOT, config, read, many, stock
from .web import create_app, mount_frontend, ok, token

app = create_app()
PREFIX = '/api/v1/public'


class SubmitRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    activityId: UUID
    requestId: UUID
    content: str = Field(min_length=1, max_length=4000)
    anonymous: bool = True
    author: str = Field(default='', max_length=200)


@app.get(PREFIX + '/activity')
def activity():
    with read() as c:
        cfg = config(c)
        accepts = cfg['status'] == 'RUNNING' and stock(c)['reserve'] >= 1
        return ok(dict(activityId=cfg['activity_id'], activityName=cfg['activity_name'],
                       description=cfg['description'], organizer=cfg['organizer'], status=cfg['status'],
                       acceptsSubmissions=accepts, minLength=cfg['min_length'], maxLength=cfg['max_length'],
                       maxAuthorLength=cfg['max_author_length'], cardFooter=cfg['card_footer'],
                       filterWords=[r['word'] for r in many(c, 'SELECT word FROM sensitive_words WHERE enabled=1')]))


@app.post(PREFIX + '/participations')
def submit(body: SubmitRequest, credential=Depends(token)):
    return ok(s.submit(body.model_dump(mode='json'), credential))


@app.get(PREFIX + '/participations/current')
def current(credential=Depends(token)):
    with read() as c:
        return ok(s.participation_result(c, s.participation(c, credential)))


@app.post(PREFIX + '/participations/draw')
def draw(credential=Depends(token)):
    return ok(s.draw(credential))


@app.get(PREFIX + '/participations/result')
def result(credential=Depends(token)):
    with read() as c:
        p = s.participation(c, credential)
        if p['status'] != 'COMPLETED':
            s.fail('REQUEST_CONFLICT', '请先开启盲盒。')
        return ok(s.participation_result(c, p))


@app.get('/')
def home():
    template = ROOT / 'frontend' / 'user' / 'dist' / 'index.html'
    if not template.is_file():
        from .web import error
        return error('NOT_BUILT', 'Frontend has not been built.', 503)
    # Escape HTML delimiters so administrator-supplied text cannot close the data element.
    payload = json.dumps(activity()['data'], ensure_ascii=True).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')
    html = template.read_text(encoding='utf-8').replace('</head>', '<script id="activity-bootstrap" type="application/json">' + payload + '</script></head>')
    return HTMLResponse(html)


mount_frontend(app, 'user')

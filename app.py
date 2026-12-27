import json
import os
import secrets
import sqlite3
import shutil
import threading
import time
from collections import deque
from datetime import datetime,timedelta
from pathlib import Path

from engine.store import Store,now
from engine import ROOT
from engine.browser_camera import BrowserCamera,MAX_BYTES
from engine.stream import Monitor,validate
from engine.evidence import digest
from engine.report import report
import psutil
from flask import Flask,Response,abort,g,jsonify,render_template,request,send_file,session
from werkzeug.security import check_password_hash,generate_password_hash
from werkzeug.utils import secure_filename

app = Flask(__name__)
private_host = os.getenv('THREATLENS_PRIVATE_HOST')
if private_host and not private_host.endswith('.ts.net'):
    raise RuntimeError('Expected the full Tailscale hostname without https://')
host = os.environ.get('RENDER_EXTERNAL_HOSTNAME')
hosted = bool(host or os.environ.get('RENDER') or os.environ.get('THREATLENS_HOSTED'))
if hosted and not host:
    raise RuntimeError('Set RENDER_EXTERNAL_HOSTNAME to the public hostname')
app.config.update(SECRET_KEY=secrets.token_hex(32),SESSION_COOKIE_SAMESITE='Strict',
                  SESSION_COOKIE_SECURE=hosted or bool(private_host),
                  MAX_CONTENT_LENGTH=4*1024**3,TRUSTED_HOSTS=[host or private_host] if hosted or private_host else ['127.0.0.1','localhost'],
                  PERMANENT_SESSION_LIFETIME=timedelta(hours=8))
db = Store()
monitor = Monitor(db)
lock = threading.RLock()
attempts = deque()
statuses = ['Pending confirmation','Possible incident','Confirmed by operator',
            'Dismissed by operator','Needs further review']


@app.before_request
def guard():
    if request.method=='POST' and request.headers.get('X-ThreatLens')!='local':
        abort(403)
    if request.endpoint in ('index','static','login','setup','health'):
        return
    rows = db.sql('select name,role from users where name=? and enabled=1',session.get('user'))
    if not rows:
        abort(401)
    g.user = rows[0]['name']
    g.admin = rows[0]['role']=='Admin'


@app.after_request
def headers(response):
    response.headers['Permissions-Policy']='camera=(self), microphone=()'
    response.headers['Cache-Control']='no-store'
    response.headers['X-Frame-Options']='DENY'
    response.headers['X-Content-Type-Options']='nosniff'
    response.headers['Content-Security-Policy']="default-src 'self'; img-src 'self' blob:; media-src 'self' blob:; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'"
    if request.path=='/static/detect-worker.js':
        response.headers['Content-Security-Policy']="default-src 'self'; script-src 'self' 'wasm-unsafe-eval'"
    if request.path.startswith('/static/ort/') or request.endpoint=='preview_model':
        response.headers['Cache-Control']='private, max-age=86400'
    return response


@app.errorhandler(ValueError)
@app.errorhandler(OSError)
def fail(e):
    return jsonify(error=str(e)),400


@app.errorhandler(sqlite3.Error)
def database_failure(e):
    app.logger.error('Database failure: %s', e)
    return jsonify(error='Database unavailable. Check storage permissions and free space.'),503


def admin():
    if not g.admin:
        abort(403)


@app.get('/')
def index():
    return render_template('index.html')


@app.get('/setup')
def setup():
    return dict(first=not (hosted or private_host) and not db.sql('select 1 from users limit 1'),
                hosted=hosted or bool(private_host),user=session.get('user'))


@app.get('/healthz')
def health():
    db.sql('select 1')
    return dict(ok=True)


def create_user(name,password,role):
    if not name or len(name)>40 or len(password)<8 or len(password)>256 or role not in ('Admin','Operator'):
        raise ValueError('Use a name up to 40 characters and a password of 8 to 256 characters.')
    if db.sql('select 1 from users where name=?',name):
        raise ValueError('Name already exists')
    db.sql('insert into users values(?,?,?,1)',name,generate_password_hash(password),role)


if private_host and not db.sql('select 1 from users limit 1'):
    raise RuntimeError('Create an administrator on localhost before enabling private access.')
if hosted and not db.sql('select 1 from users limit 1'):
    create_user(os.environ['THREATLENS_ADMIN'].strip(),os.environ['THREATLENS_PASSWORD'],'Admin')
    db.log('system','Provisioned hosted administrator')


@app.post('/login')
def login():
    name,password = request.form['name'].strip(),request.form['password']
    with lock:
        while attempts and time.monotonic()-attempts[0]>60:
            attempts.popleft()
        if len(attempts)>=8:
            raise ValueError('Too many attempts. Wait one minute.')
        if not (hosted or private_host) and not db.sql('select 1 from users limit 1'):
            create_user(name,password,'Admin')
            db.log(name,'First administrator created')
        rows = db.sql('select * from users where name=? and enabled=1',name)
        if not rows or not check_password_hash(rows[0]['password'],password):
            attempts.append(time.monotonic())
            db.log(name[:40],'Login failed')
            raise ValueError('Invalid login')
        session.clear()
        session.permanent=True
        session['user']=name
        session['capture']=secrets.token_hex(24)
        db.log(name,'Signed in')
    return dict(ok=True)


@app.post('/logout')
def logout():
    owner = session.get('capture')
    session.clear()
    db.log(g.user,'Signed out')
    with monitor.control:
        if not monitor.browser or monitor.browser.owner==owner:
            monitor.stop()
    return dict(ok=True)


@app.route('/operators',methods=['GET','POST'])
def operators():
    admin()
    if request.method=='POST':
        data = request.form
        name = data['name'].strip()
        with lock:
            if 'enabled' in data:
                if name==g.user:
                    raise ValueError('Cannot disable your own account')
                old = db.sql('select enabled from users where name=?',name)[0]['enabled']
                value = int(data['enabled']=='1')
                db.sql('update users set enabled=? where name=?',value,name)
                db.log(g.user,'Account '+name,before=old,after=value)
            else:
                create_user(name,data['password'],data['role'])
                db.log(g.user,'Created '+name,after=data['role'])
    return dict(users=db.sql('select name,role,enabled from users'),
                audit=db.sql('select * from audit order by rowid desc limit 200'))


@app.post('/control/<action>')
def control(action):
    with monitor.control:
        if action=='camera' and (hosted or private_host):
            raise ValueError('Choose a browser camera on this device.')
        if action=='browser':
            label = {'user':'Front','environment':'Rear','device':'Selected'}.get(request.json.get('facing'),'Default')
            camera = BrowserCamera(session['capture'],f'Browser · {label} · {g.user}')
            monitor.start(True,browser=camera)
            db.log(g.user,'Browser camera started',after=monitor.state['source'])
            return dict(key=camera.key,run=monitor.state['run'])
        if action=='recording':
            name = request.json['name']
            path = db.root/'recordings'/name
            if path.name!=name or not path.is_file() or path.is_symlink():
                abort(404)
            monitor.start(False,path)
        elif action=='stop':
            monitor.stop()
        elif action=='upload':
            f = request.files['video']
            name = secure_filename(f.filename)
            if Path(name).suffix.lower() not in ('.mp4','.mov','.avi','.mkv','.m4v','.webm','.wmv','.mpeg','.mpg'):
                raise ValueError('Choose a supported video file')
            path = db.root/'recordings'/(secrets.token_hex(6)+'-'+name[-128:])
            with path.open('xb') as out:
                f.save(out)
            monitor.start(False,path)
        elif action in ('camera','play'):
            monitor.start(action=='camera')
        elif action in ('pause','seek'):
            s = monitor.state
            if s['live'] or s['status'] not in ('Running','Paused'):
                raise ValueError('Start a recorded video first')
            if action=='pause':
                monitor.paused = not monitor.paused
            else:
                target = float(request.json['time'])
                if not 0<=target<s['duration']:
                    raise ValueError('Outside video duration')
                monitor.seek = target
        else:
            abort(404)
        db.log(g.user,action,after=monitor.state['source'])
        return dict(ok=True,run=monitor.state.get('run'))


@app.post('/camera/frame')
def browser_frame():
    camera = monitor.browser
    if not camera or camera.owner!=session.get('capture') or not secrets.compare_digest(
            request.headers.get('X-Camera-Key',''),camera.key):
        abort(409)
    if request.mimetype!='image/jpeg':
        abort(415)
    if not request.content_length or request.content_length>MAX_BYTES:
        abort(413)
    if time.monotonic()-camera.last<.065 and camera.shape:
        return '',204
    camera.push(request.get_data(cache=False))
    return '',204


@app.get('/camera/preview')
def preview():
    last=request.args.get('after',-1,type=int)
    run=request.args.get('run')
    with monitor.preview_changed:
        if last==monitor.sequence and monitor.state['status']=='Running':
            monitor.preview_changed.wait_for(lambda: monitor.sequence!=last or
                monitor.state['status']!='Running',timeout=.8)
        pair=monitor.jpeg
        sequence=monitor.sequence
    if not pair or last==sequence or (run and run!=monitor.state.get('run')):
        return '',204
    return Response(pair[0 if pair[2] or (g.admin and not monitor.config['blur']) else 1],
                    mimetype='image/jpeg',headers={'X-Preview-Sequence':str(sequence)})


@app.get('/preview-model.onnx')
def preview_model():
    admin()
    return send_file(ROOT/'yolov8n.onnx',mimetype='application/octet-stream',conditional=True)


@app.post('/source-view')
def source_view():
    admin()
    if request.json.get('run')!=monitor.state.get('run') or not monitor.state.get('run'):
        abort(409)
    db.log(g.user,'Local unmasked preview',after=monitor.state['source'])
    return dict(ok=True)


@app.post('/photo-check')
def photo_check():
    from engine.weapons import Weapons
    if request.mimetype!='image/jpeg' or not request.content_length or request.content_length>MAX_BYTES:
        raise ValueError('Use a JPEG frame up to 1 MiB')
    reader=BrowserCamera(None,'Photo check')
    reader.push(request.get_data(cache=False))
    ok,frame=reader.read()
    if not ok:
        raise ValueError('Unreadable photo')
    threshold=monitor.config['weapon']
    detections=Weapons().predict(frame,threshold)
    db.log(g.user,'Photo check',after=len(detections))
    return dict(objects=detections,threshold=threshold)


@app.get('/recordings')
def recordings():
    return jsonify([p.name for p in (db.root/'recordings').iterdir() if p.is_file()])


@app.post('/settings')
def settings():
    data = request.json
    if set(data)-{'overlay','boxes','labels','ids'}:
        admin()
    with monitor.control:
        old = monitor.config
        c = validate(old | data)
        restart = any(old[k]!=c[k] for k in data if k not in ('overlay','boxes','labels','ids','blur','retention'))
        if restart and monitor.state['status'] in ('Connecting','Running','Paused','Connected'):
            monitor.stop()
        db.sql('insert or replace into settings values(1,?)',json.dumps(c))
        db.log(g.user,'Settings',before={k:old[k] for k in data},after=data)
        monitor.config = c
    return dict(config=c)


@app.get('/video_feed')
def feed():
    user = g.user
    current = monitor.state.get('run')
    def frames():
        previous = None
        checked = 0
        while current == monitor.state.get('run'):
            if time.monotonic()-checked>1:
                if not db.sql('select 1 from users where name=? and enabled=1',user):
                    break
                checked = time.monotonic()

            frame = monitor.jpeg
            if frame and frame is not previous:
                previous = frame
                yield b'--frame\r\nContent-Type: image/jpeg\r\n\r\n'+frame[0 if frame[2] or (is_admin and not monitor.config['blur']) else 1]+b'\r\n'
            if monitor.state['status'] in ('Stopped','Ended','Error'):
                break
            time.sleep(.025)
    is_admin = g.admin
    return Response(frames(),mimetype='multipart/x-mixed-replace; boundary=frame')


@app.get('/api/status')
def status():
    monitor.last_seen = time.monotonic()
    totals = db.sql("""select count(*) total,count(*) filter(where severity='Critical') critical,
        count(*) filter(where status not like '%by operator') active from incidents""")[0]
    return dict(user=g.user,admin=g.admin,state=monitor.state.copy(),config=monitor.config,
                totals=totals,ready=monitor.jpeg is not None,recording=bool(monitor.file),
                weapon_available=(ROOT/'tinylens.onnx').is_file(),
                cpu=psutil.cpu_percent(),ram=psutil.virtual_memory().percent,
                free=round(shutil.disk_usage(db.root).free/1024**3,2),
                usage=db.sql('select coalesce(sum(size),0) n from files')[0]['n'],
                system=db.sql("select time,after from audit where actor='system' order by rowid desc limit 12"),
                statuses=statuses)


def filtered():
    conditions,args = ['1'],[]
    for field in ('severity','category','status','source'):
        if request.args.get(field):
            conditions.append(field+'=?')
            args.append(request.args[field])
    if request.args.get('date'):
        conditions.append('substr(time,1,10)=?')
        args.append(request.args['date'])
    if request.args.get('q'):
        conditions.append("(category||source||id||notes) like ?")
        args.append('%'+request.args['q']+'%')
    return ' and '.join(conditions),args


@app.get('/api/events')
def events():
    where,args = filtered()
    limit = min(200,max(1,int(request.args.get('limit',40))))
    offset = max(0,int(request.args.get('offset',0)))
    rows = db.sql(f"""select id,time,category,severity,source,status,position,collection,
        exists(select 1 from files where incident=id and name='privacy.jpg') thumb
        from incidents where {where} order by rowid desc limit ? offset ?""",*args,limit,offset)
    options = {k:[r[k] for r in db.sql(f'select distinct {k} from incidents')]
               for k in ('severity','source','category','status')}
    return dict(rows=rows,options=options)


@app.post('/export')
def export():
    admin()
    where,args = filtered()
    rows = db.sql('select * from incidents where '+where,*args)
    db.log(g.user,'Export incident JSON',after=len(rows))
    return Response(json.dumps(rows,indent=2),mimetype='application/json',
                    headers={'Content-Disposition':'attachment; filename=incidents.json'})


@app.route('/incident/<key>',methods=['GET','POST'])
def incident(key):
    row = db.incident(key)
    if request.method=='POST':
        value = request.json['status']
        if value not in statuses:
            abort(400)
        notes = request.json['notes'][:3000]
        db.sql('update incidents set status=?,notes=? where id=?',value,notes,key)
        db.log(g.user,'Review',key,(row['status'],row['notes']),(value,notes))
        row = db.incident(key)
    row['files'] = [f for f in row['files'] if g.admin or not f['private']]
    row['history'] = db.sql("select time,actor,after from audit where incident=? and action='Review'",key)
    return row


@app.post('/report/<key>')
def pdf(key):
    row = db.incident(key)
    if row['collection']=='Collecting':
        raise ValueError('Wait for evidence collection to finish')
    db.log(g.user,'Generate report',key)
    return dict(name=report(db,row,g.user))


@app.get('/file/<key>/<name>')
def evidence(key,name):
    files = db.sql('select * from files where incident=? and name=?',key,name)
    if not files:
        abort(404)
    f = files[0]
    if f['private']:
        admin()
    path = db.root/f['path']
    download = 'download' in request.args
    if download:
        admin()
    db.log(g.user,'Export' if download else 'Access',key,after=name)
    return send_file(path,as_attachment=download,conditional=True)


@app.post('/verify/<key>')
def verify(key):
    db.log(g.user,'Verify hashes',key)
    return {f['name']: (db.root/f['path']).is_file() and digest(db.root/f['path'])==f['hash']
            for f in db.incident(key)['files'] if g.admin or not f['private']}


@app.post('/cleanup/<key>')
def cleanup(key):
    admin()
    row = db.incident(key)
    if request.json.get('confirm')!=key or row['collection']=='Collecting' or (
            datetime.now().astimezone()-datetime.fromisoformat(row['time'])).days<monitor.config['retention']:
        raise ValueError('Check the retention period and type the full incident ID.')
    for f in row['files']:
        path = (db.root/f['path']).resolve()
        if path.parent.name!=key or not path.is_relative_to(db.root):
            abort(403)
        db.log(g.user,'Remove evidence',key,f['name'],f['hash'])
        path.unlink(missing_ok=True)
        db.sql('delete from files where incident=? and name=?',key,f['name'])
    db.sql("update incidents set collection='Removed by admin' where id=?",key)
    return dict(ok=True)


@app.get('/analytics')
def analytics():
    where,args = filtered()
    samples,params = ['1'],[]
    for param,column in [('source','source'),('date','substr(time,1,10)'),('from','substr(time,12,5)'),('to','substr(time,12,5)')]:
        if request.args.get(param):
            samples.append(column+{'from':'>=','to':'<='}.get(param,'=')+'?')
            params.append(request.args[param])
    return dict(groups={k:db.sql(f'select {k} label,count(*) n from incidents where {where} group by 1 order by 1',*args)
                        for k in ('category','severity','status','substr(time,1,10)')},
                sources=db.sql('select distinct source from samples'),
                samples=db.sql('select * from samples where '+' and '.join(samples)+' order by rowid desc limit 1500',*params)[::-1],
                connections=db.sql("select time,after from audit where actor='system' and (after like '% connected' or after like '% released') order by rowid desc limit 20"))


if __name__=='__main__':
    try:
        app.run(host='127.0.0.1',port=5000,debug=False,threaded=True)
    finally:
        monitor.stop()




from uuid import uuid4
from xml.sax.saxutils import escape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.colors import HexColor
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Image
from .store import now
from .evidence import register,digest


def report(db,event,actor):
    preview = next((db.root/f['path'] for f in event['files'] if f['name']=='privacy.jpg'
                    and (db.root/f['path']).is_file() and digest(db.root/f['path'])==f['hash']),None)
    folder = db.root/'reports'/event['id']
    folder.mkdir(parents=True,exist_ok=True)
    path = folder/f'report-{uuid4().hex[:10]}.pdf'
    styles = getSampleStyleSheet()
    styles['Heading2'].textColor = HexColor('#12645e')
    story = []
    def line(s,style='BodyText'):
        story.append(Paragraph(escape(str(s)),styles[style]))
    line('ThreatLens   /   Incident review','Heading1')
    line(event['category']+'   |   '+event['severity'],'Heading2')
    line('Incident '+event['id'])
    line(f"{event['time']}   /   {event['source']}   /   {event['position']:.2f} s")
    line('Review status - '+event['status'])
    line('Machine predictions are possible incidents pending human verification.')
    d = event['detail']
    line(d['reason'])
    line(f"Track {d['track'] or 'N/A'}   /   {d['confirmation_frames']} observations over {d['confirmation_seconds']} seconds")
    line('Models and checkpoint versions - '+str(d['models']))
    if d['confidence'] is not None:
        line(f"Object confidence {d['confidence']:.1%} (not event probability)")
    line('Operator notes - '+(event['notes'] or 'None'))
    story.append(Spacer(1,10))
    if preview:
        story.append(Image(str(preview),width=270,height=145,kind='proportional',hAlign='LEFT'))
    line('Evidence manifest   /   SHA-256','Heading2')
    line(event['collection']+'. Hashes help detect changes and do not establish authenticity.')
    for f in event['files']:
        if not f['name'].endswith('.pdf'):
            line(f['name']+'    '+f['hash'],'Code')
    line('Generated '+now()+' by '+actor)
    def page(canvas,doc):
        canvas.setFillColor(HexColor('#12645e'))
        canvas.rect(0,doc.pagesize[1]-10,doc.pagesize[0],10,fill=1,stroke=0)
        canvas.drawString(45,28,'ThreatLens     /     Local operations')
        canvas.drawRightString(doc.pagesize[0]-45,28,str(doc.page))
    SimpleDocTemplate(str(path),leftMargin=45,rightMargin=45,topMargin=40,bottomMargin=50).build(
        story,onFirstPage=page,onLaterPages=page)
    register(db,event['id'],path,False)
    return path.name

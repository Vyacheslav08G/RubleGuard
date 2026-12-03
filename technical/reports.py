"""Create a PDF from a server-verified DSL, not untrusted client verdicts."""
from io import BytesIO
from technical.engine import verify
from technical.audit import audit

def pdf(contract):
 from reportlab.lib import colors
 from reportlab.lib.pagesizes import A4
 from reportlab.pdfgen import canvas
 from reportlab.lib.utils import simpleSplit
 v=verify(contract);stream=BytesIO();c=canvas.Canvas(stream,pagesize=A4);w,h=A4
 c.setTitle('RubleGuard / Contract audit');c.setFillColor(colors.HexColor('#08774B'));c.rect(0,h-120,w,120,fill=1,stroke=0);c.setFillColor(colors.white);c.setFont('Helvetica-Bold',24);c.drawString(42,h-52,'RubleGuard');c.setFont('Helvetica',13);c.drawString(42,h-78,'Contract audit / Sandbox only');c.setFillColor(colors.HexColor('#183527'));y=h-160
 lines=[('Verdict: '+('PASS' if v['ok'] else 'REJECTED'),True)]
 if v['ok']:
  lines.extend([(f"Type: {contract['kind']}   |   Amount: {contract['amount']/100:,.2f} RUB   |   Deadline: {contract['deadline']} days",False),('Execution traces',True)])
  result=audit(contract)
  for name,t in zip(("Successful delivery", "Deadline expiry", "Wrong actor, then timeout", "Repeated payment attempt", "Deadline boundary", "Dispute, then deadline refund"),result['traces'],strict=True):lines.append((f"{name}: {t['final']}",False))
  lines.append(("SHA-256: "+result['fingerprint'],False))
 else:lines.append(('Invalid or unsafe DSL. Review the verifier output in Studio.',False))
 lines.extend([('Scope',True),('Finite-state sandbox model only. No real money, legal approval, regulatory certification or banking integration.',False)])
 for text,bold in lines:
  c.setFont('Helvetica-Bold' if bold else 'Helvetica',15 if bold else 11)
  for line in simpleSplit(text,'Helvetica-Bold' if bold else 'Helvetica',15 if bold else 11,w-84):c.drawString(42,y,line);y-=22
  y-=8
 c.setStrokeColor(colors.HexColor('#D5E9DD'));c.line(42,55,w-42,55);c.setFont('Helvetica',9);c.drawString(42,40,'RubleGuard / Server-generated verification report');c.showPage();c.save();return stream.getvalue()

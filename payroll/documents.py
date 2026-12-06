from io import BytesIO
from reportlab.pdfgen import canvas
from payroll.domain import Result

def payslip_preview(result: Result):
    stream=BytesIO(); c=canvas.Canvas(stream)
    def heading():
        c.setFont('Helvetica-Bold',15); c.drawString(45,790,'PAYSLIP PREVIEW - NOT PAYABLE'); c.setFont('Helvetica',10)
        c.drawString(45,770,'Currency: '+result.currency+' | Statutory calculation incomplete')
        return 740
    y=heading()
    for line in result.lines:
        if y<70: c.showPage(); y=heading()
        c.drawString(45,y,f'{line.kind} / {line.code}'); c.drawRightString(545,y,str(line.amount)); y-=18
    if y<140: c.showPage(); y=heading()
    for k in ('gross','deductions','net','employer_cost'):
        c.drawString(45,y,k); c.drawRightString(545,y,str(getattr(result,k))); y-=18
    c.save(); return stream.getvalue()

"""Word/PowerPoint COM으로 PDF 변환 + 페이지 PNG 미리보기 (PyMuPDF).
사용: python tools/to_pdf.py <파일.docx|pptx> [미리보기 폴더]"""
import sys, os
import win32com.client as w32

src = os.path.abspath(sys.argv[1]); pdf = os.path.splitext(src)[0] + ".pdf"
if src.lower().endswith(".docx"):
    app = w32.DispatchEx("Word.Application"); app.Visible = False
    d = app.Documents.Open(src, ReadOnly=True); d.ExportAsFixedFormat(pdf, 17); d.Close(False); app.Quit()
else:
    app = w32.DispatchEx("PowerPoint.Application")
    p = app.Presentations.Open(src, ReadOnly=True, WithWindow=False); p.SaveAs(pdf, 32); p.Close(); app.Quit()
print("pdf", pdf)
if len(sys.argv) > 2:
    import pymupdf
    out = sys.argv[2]; os.makedirs(out, exist_ok=True)
    doc = pymupdf.open(pdf)
    for i, pg in enumerate(doc):
        pg.get_pixmap(dpi=60).save(os.path.join(out, f"p{i + 1:02d}.png"))
    print("pages", len(doc))

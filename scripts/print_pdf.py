"""Print the generated HTML locally to an A4 manuscript with embedded graphics."""
from pathlib import Path
from html import escape

import matplotlib
import pymupdf as fitz

ROOT = Path(__file__).resolve().parents[1]
PAPER = ROOT / 'paper'


def main():
    html = (PAPER / 'manuscript.html').read_text(encoding='utf-8').replace('../figures/','figures/')
    notice = (ROOT / 'third_party' / 'DejaVu-LICENSE.txt').read_text(encoding='utf-8')
    notice_html = '<p>' + '</p><p>'.join(escape(' '.join(block.split()))
                                        for block in notice.strip().split('\n\n')) + '</p>'
    html = html.replace('</body>', '<section class="font-notice"><h2>Embedded font notice</h2>'
                        '<p>The embedded DejaVu font subsets are distributed under their own terms.</p>'
                        f'{notice_html}</section></body>')
    archive = fitz.Archive(str(ROOT))
    archive.add(str(Path(matplotlib.get_data_path()) / 'fonts' / 'ttf'), 'fonts')
    story = fitz.Story(html=html, archive=archive, user_css='''
        @font-face { font-family: "DejaVuSerif"; src: url("fonts/DejaVuSerif.ttf"); }
        @font-face { font-family: "DejaVuSans"; src: url("fonts/DejaVuSans.ttf"); }
        @font-face { font-family: "DejaVuSans"; font-weight: bold; src: url("fonts/DejaVuSans-Bold.ttf"); }
        body { font-family: "DejaVuSerif"; font-size: 9.8pt; line-height: 1.32; color: #172b3a }
        h1, h2, h3, .author, .eyebrow, .edition, figcaption { font-family: "DejaVuSans"; }
        h1 { font-size: 29pt; line-height: 1.06; margin: 8pt 0 10pt }
        h2 { font-size: 14pt; color: #134665; margin: 9pt 0 3pt }
        h3 { font-size: 10.6pt; margin: 8pt 0 3pt }
        p { margin: 4pt 0 5pt }
        .subtitle { font-family: "DejaVuSerif"; font-size: 13pt }
        .eyebrow, .edition, figcaption { font-size: 8.5pt; color: #236489 }
        figure { margin: 4pt 0; }
        img { width: 430pt; }
        .featured img { width: 482pt; }
        .bibliography { page-break-before: always; }
        .bibliography ol { margin: 3pt 0 0; }
        .bibliography li { font-size: 8.5pt; margin: 0 0 4pt; line-height: 1.25; }
        .font-notice { page-break-before: always; }
        .font-notice p { font-family: "DejaVuSans"; font-size: 8pt; line-height: 1.22; margin: 0 0 4pt; }
    ''')
    page = fitz.paper_rect('a4')
    box = fitz.Rect(54, 49, page.width - 54, page.height - 50)
    footer_font = str(Path(matplotlib.get_data_path()) / 'fonts' / 'ttf' / 'DejaVuSans.ttf')
    with story.write_with_links(lambda *_: (page, box, None)) as pdf:
        for index,p in enumerate(pdf,1):
            p.draw_line((54, p.rect.height-37),(p.rect.width-54,p.rect.height-37),color=(.65,.74,.79),width=.5)
            p.insert_text((54,p.rect.height-24),'SOIS  /  v1.0.0-research',
                          fontname='DejaVuFooter',fontfile=footer_font,fontsize=8,color=(.2,.32,.39))
            p.insert_text((p.rect.width-70,p.rect.height-24),str(index),
                          fontname='DejaVuFooter',fontfile=footer_font,fontsize=8,color=(.2,.32,.39))
        pdf.set_metadata({'title':'When Reusable Computational Abstractions Do Not Pay Off',
                          'author':'Ryan Lupardus','subject':'SOIS experimental research report',
                          'creator':'SOIS publication tools'})
        pdf.subset_fonts(fallback=False)
        pdf.save(PAPER / 'manuscript.pdf',garbage=4,deflate=True,no_new_id=True)
        print(f'Rendered {len(pdf)} pages')


if __name__=='__main__':
    main()

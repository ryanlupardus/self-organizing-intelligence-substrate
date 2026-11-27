"""Render editable TeX and print-ready HTML from the manuscript Markdown."""
from html import escape
import json
from pathlib import Path
import re

PAPER = Path(__file__).resolve().parents[1] / 'paper'
LINK = re.compile(r'\[([^]]+)\]\(((?:[^()\s]+|\([^()]*\))+)\)')
IMAGE = re.compile(r'^!\[([^]]+)\]\(([^)]+)\)$')
REFERENCE = re.compile(r'^\d+\. ')
REFERENCE_ANCHOR = re.compile(r'^<a id="ref-([\w-]+)"></a> ')
TEX = {'&':r'\&','%':r'\%','$':r'\$','#':r'\#','_':r'\_','{':r'\{','}':r'\}',
       '\\':r'\textbackslash{}','~':r'\textasciitilde{}','^':r'\textasciicircum{}','·':r'\textperiodcentered{}',
       '’':"'", '–':'--','−':'-','×':r'\texttimes{}','µ':r'\textmu{}'}


def tex(text):
    return ''.join(TEX.get(char,char) for char in text)


def inline(text, renderer):
    result, start = [], 0
    for match in LINK.finditer(text):
        label, url = match.groups()
        if url.startswith('#ref-'):
            label = f'[{label}]'
        if renderer == escape:
            link = f'<a href="{escape(url,quote=True)}">{escape(label)}</a>'
        elif url.startswith('#ref-'):
            link = r'\cite{' + url.removeprefix('#ref-') + '}'
        else:
            link = r'\href{'+url.replace('%',r'\%')+'}{'+tex(label)+'}'
        result += [renderer(text[start:match.start()]),link]
        start = match.end()
    return ''.join(result + [renderer(text[start:])])


def build():
    markdown = (PAPER/'manuscript.md').read_text(encoding='utf-8-sig').strip().split('\n\n')
    title = markdown.pop(0).removeprefix('# ')
    subtitle, author, affiliation, edition = [line.strip() for line in markdown.pop(0).splitlines()]
    subtitle = subtitle.strip('* ')
    reference_keys = list(dict.fromkeys(re.findall(r'\(#ref-([\w-]+)\)', '\n'.join(markdown))))
    references = json.loads((PAPER/'references.json').read_bytes())
    rendered = [f'<header><p class="eyebrow">SOIS · Research report</p><h1>{escape(title)}</h1>'
                f'<p class="subtitle">{escape(subtitle)}</p><p class="author">{escape(author)}<br>'
                f'{inline(affiliation,escape)}</p><p class="edition">{escape(edition)}</p></header>']
    latex = [r'\documentclass[11pt,a4paper]{article}',r'\usepackage[T1]{fontenc}',r'\usepackage{textcomp,lmodern,graphicx}',
             r'\usepackage[margin=0.88in]{geometry}',r'\usepackage[hidelinks]{hyperref}',
             r'\setlength{\parskip}{6pt}\setlength{\parindent}{0pt}',r'\title{'+tex(title)+r'\\\large '+tex(subtitle)+'}',
             r'\author{'+tex(author)+r'\\'+inline(affiliation,tex)+'}',r'\date{'+tex(edition)+'}',
             r'\begin{document}',r'\maketitle']
    reference_count = 0
    for block in markdown:
        first, _, body = block.partition('\n')
        if first == '## References':
            rendered.append('<section class="bibliography"><h2>References</h2><ol>')
            latex.append(r'\begin{thebibliography}{99}')
            continue
        if match := REFERENCE.match(first):
            key = reference_keys[reference_count]
            record = references[key]
            anchor = REFERENCE_ANCHOR.match(first[match.end():])
            if not anchor or anchor[1] != key:
                raise ValueError(f'Markdown reference anchor differs from citation: {key}')
            author_line = ', '.join(record['authors'])
            year = record['date'][0] if record['date'] else 'n.d.'
            link_text = record.get('doi', record['url'])
            locator = 'https://doi.org/' + record['doi'] if 'doi' in record else record['url']
            expected = f'{author_line}. ({year}). {record["title"]}. {record["venue"]}. [{link_text}]({locator})'
            if first[match.end() + anchor.end():] != expected:
                raise ValueError(f'Markdown bibliography differs from verified record: {key}')
            rendered.append(f'<li id="ref-{key}">{escape(author_line)} ({year}). {escape(record["title"])}. '
                            f'<em>{escape(record["venue"])}</em>. {inline(f"[{link_text}]({locator})",escape)}</li>')
            latex.append(r'\bibitem{'+key+'} '+tex(f'{author_line} ({year}). {record["title"]}. ')+
                         r'\emph{'+tex(record["venue"])+'}. '+inline(f'[{link_text}]({locator})',tex))
            reference_count += 1
            continue
        if first.startswith('## '):
            heading = first[3:]; rendered.append(f'<h2>{escape(heading)}</h2>')
            latex.append(r'\section*{'+tex(heading)+'}')
        elif first.startswith('### '):
            heading = first[4:]; rendered.append(f'<h3>{escape(heading)}</h3>')
            latex.append(r'\subsection*{'+tex(heading)+'}')
        else:
            body = block
        if image := IMAGE.fullmatch(body.strip()):
            caption, src = image.groups()
            figure_class = ' class="featured"' if Path(src).stem in {'decision','progression'} else ''
            rendered.append(f'<figure{figure_class}><img src="{escape(src,quote=True)}" alt="{escape(caption,quote=True)}">'
                            f'<figcaption>{escape(caption)}</figcaption></figure>')
            latex.append(r'\begin{figure}[htbp]\centering\includegraphics[width=\linewidth]{'+src.replace('.png','.pdf')+
                         r'}\caption{'+tex(caption)+r'}\end{figure}')
        elif body.strip():
            rendered.append('<p>'+inline(body,escape)+'</p>')
            latex.append(inline(body,tex)+'\n')
    if reference_count != len(reference_keys):
        raise ValueError('In-text citations and bibliography differ')
    rendered.append('</ol></section>')
    latex.extend([r'\end{thebibliography}', r'\end{document}'])
    (PAPER/'manuscript.tex').write_text('\n'.join(latex)+'\n',encoding='utf-8')
    css = '''@page{size:A4;margin:17mm 18mm}body{font:11pt/1.5 Georgia,serif;color:#172b3a;margin:auto;max-width:45em}
    header{border-top:5px solid #236489;border-bottom:1px solid #a6bdc9;margin-bottom:22px;padding:14px 0 15px}
    h1{font:700 32pt/1.06 Georgia,serif;letter-spacing:-.6pt;margin:10pt 0}.eyebrow{font:700 9pt Arial,sans-serif;color:#236489;letter-spacing:1pt}
    .subtitle{font:15pt Georgia,serif}.edition,figcaption{font:9pt/1.4 Arial,sans-serif;color:#365163}
    h2{font:700 16pt/1.2 Arial,sans-serif;margin:1.25em 0 .35em;break-after:avoid;color:#134665}
    h3{font:700 11pt Arial,sans-serif;break-after:avoid;margin:1.1em 0 .3em}p{margin:.6em 0;orphans:3;widows:3}
    figure{margin:1em 0;break-inside:avoid}img{display:block;max-width:100%;max-height:91mm;margin:0 auto 5px}
    .featured img{max-height:125mm}.bibliography li{margin:0 0 .35em}a{color:#235576;text-decoration:none}'''
    (PAPER/'manuscript.html').write_text('<!doctype html><html lang="en"><meta charset="utf-8"><title>'+escape(title)+
                                         '</title><style>'+css+'</style><body>'+'\n'.join(rendered)+'</body></html>\n',encoding='utf-8')


if __name__ == '__main__':
    build()

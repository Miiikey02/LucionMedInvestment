"""Add head companies to the report .docx without touching existing content.

For each track chapter (第四章 to 第十九章, in track rank order) it
  1. appends rows to the 头部企业概览 table (N.3) and the 团队与已进入机构 table (N.4),
     cloning the chapter's last existing row so fonts, widths and cell settings stay identical;
  2. inserts each company's 逐家分析 (bold blue heading plus body paragraphs) at the end of N.5,
     cloning an existing company heading and body paragraph of that chapter;
  3. optionally replaces text snippets (company counts) and appends companies to table 3A rows.

Usage: python3 tools/expand_report.py <in.docx> <companies.json> <out.docx> [--replace replacements.json] [--table3a table3a.json]
companies.json = {"companies":[{"name","track","overview":{tech,financing,bd,model},
                                 "team":{core_team,investors,assessment},"analysis":[p1,p2,...]}]}
The table of contents is handled separately by tools/toc_field.py.
"""
import json, re, sys, zipfile, shutil, os
from xml.sax.saxutils import escape

CHAPTERS = ['第四章', '第五章', '第六章', '第七章', '第八章', '第九章', '第十章', '第十一章', '第十二章',
            '第十三章', '第十四章', '第十五章', '第十六章', '第十七章', '第十八章', '第十九章']


def para_bounds(x, i):
    s = max(x.rfind('<w:p>', 0, i), x.rfind('<w:p ', 0, i))
    return s, x.find('</w:p>', i) + 6


def body_heading(x, text, start=0):
    """Position of the body heading paragraph whose only text is `text` (skips TOC lines, which carry a tab + page)."""
    pos = start
    while True:
        i = x.find('<w:t>' + text + '</w:t>', pos)
        if i < 0:
            raise KeyError(text)
        s, e = para_bounds(x, i)
        if '<w:tab/>' not in x[s:e] and 'w:leader="dot"' not in x[s:e]:
            return s, e
        pos = e


def set_cell_texts(row, texts):
    cells = re.findall(r'<w:tc>.*?</w:tc>', row, re.S)
    assert len(cells) == len(texts), (len(cells), len(texts))
    out = row
    for cell, txt in zip(cells, texts):
        new = re.sub(r'<w:t(?: [^>]*)?>[^<]*</w:t>', '<w:t xml:space="preserve">' + escape(txt) + '</w:t>', cell, count=1)
        # drop any further text runs in the template cell
        first = new.find('</w:t>') + 6
        new = new[:first] + re.sub(r'<w:r>(?:(?!</w:r>).)*?<w:t[^>]*>[^<]*</w:t></w:r>', '', new[first:], flags=re.S)
        out = out.replace(cell, new, 1)
    return out


def with_text(par, txt):
    new = re.sub(r'<w:t(?: [^>]*)?>[^<]*</w:t>', '<w:t xml:space="preserve">' + escape(txt) + '</w:t>', par, count=1)
    first = new.find('</w:t>') + 6
    return new[:first] + re.sub(r'<w:r>(?:(?!</w:r>).)*?<w:t[^>]*>[^<]*</w:t></w:r>', '', new[first:], flags=re.S)


def append_rows(x, tbl_start, rows_texts):
    t1 = x.find('</w:tbl>', tbl_start)
    tbl = x[tbl_start:t1]
    rows = re.findall(r'<w:tr[ >].*?</w:tr>', tbl, re.S)
    template = rows[-1]
    new_rows = ''.join(set_cell_texts(template, r) for r in rows_texts)
    return x[:t1] + new_rows + x[t1:]


def main():
    src, comp_path, out = sys.argv[1:4]
    opts = dict(zip(sys.argv[4::2], sys.argv[5::2]))
    companies = json.load(open(comp_path))['companies']
    tracks = json.load(open(os.path.join(os.path.dirname(__file__), '..', 'site', 'api', 'tracks.json')))['items']
    chapter_of = {t['name']: CHAPTERS[i] for i, t in enumerate(tracks)}
    num_of = {t['name']: i + 4 for i, t in enumerate(tracks)}

    tmp = out + '.dir'
    shutil.rmtree(tmp, ignore_errors=True)
    zipfile.ZipFile(src).extractall(tmp)
    p = os.path.join(tmp, 'word', 'document.xml')
    x = open(p, encoding='utf8').read()

    by_track = {}
    for c in companies:
        by_track.setdefault(c['track'], []).append(c)

    for track, cs in by_track.items():
        n = num_of[track]
        # chapter body bounds
        cs_, _ = body_heading(x, f'{chapter_of[track]} {track}')
        # tables: first table after N.3 and after N.4
        _, h3 = body_heading(x, f'{n}.3 头部企业概览', cs_)
        x = append_rows(x, x.find('<w:tbl>', h3), [[c.get('table_name', c['name']), c['overview']['tech'], c['overview']['financing'],
                                                    c['overview']['bd'], c['overview']['model']] for c in cs])
        _, h4 = body_heading(x, f'{n}.4 团队与已进入机构', cs_)
        x = append_rows(x, x.find('<w:tbl>', h4), [[c.get('table_name', c['name']), c['team']['core_team'], c['team']['investors'],
                                                    c['team']['assessment']] for c in cs])
        # analysis: clone first company heading + following body paragraph inside N.5
        _, h5 = body_heading(x, f'{n}.5 逐家分析', cs_)
        s6, _ = body_heading(x, f'{n}.6 投资判断', h5)
        hs, he = para_bounds(x, x.find('<w:outlineLvl w:val="2"/>', h5))
        head_tpl = x[hs:he]
        bs, be = para_bounds(x, he + 10)
        body_tpl = x[bs:be]
        block = ''.join(with_text(head_tpl, c['name']) + ''.join(with_text(body_tpl, para) for para in c['analysis']) for c in cs)
        x = x[:s6] + block + x[s6:]

    if opts.get('--replace'):
        for old, new in json.load(open(opts['--replace'])).items():
            cnt = x.count(old)
            assert cnt >= 1, 'not found: ' + old
            x = x.replace(old, new)
    if opts.get('--table3a'):
        # {"institution row first-cell text": "text to append to the 已进入的本报告企业 cell"}
        for inst, extra in json.load(open(opts['--table3a'])).items():
            i = x.find('<w:t>' + inst + '</w:t>')
            assert i > 0, 'table 3A row not found: ' + inst
            row_s = x.rfind('<w:tr', 0, i); row_e = x.find('</w:tr>', i)
            row = x[row_s:row_e]
            cells = re.findall(r'<w:tc>.*?</w:tc>', row, re.S)
            m = re.search(r'(<w:t(?: [^>]*)?>)([^<]*)(</w:t>)', cells[2])
            newcell = cells[2].replace(m.group(0), m.group(1) + m.group(2) + escape(extra) + m.group(3), 1)
            x = x[:row_s] + row.replace(cells[2], newcell, 1) + x[row_e:]

    open(p, 'w', encoding='utf8').write(x)
    if os.path.exists(out):
        os.remove(out)
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        for root, _, files in os.walk(tmp):
            for f in files:
                full = os.path.join(root, f)
                z.write(full, os.path.relpath(full, tmp))
    shutil.rmtree(tmp)
    print('wrote', out, sum(len(v) for v in by_track.values()), 'companies')


if __name__ == '__main__':
    main()

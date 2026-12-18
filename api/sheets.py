"""Value-only downloads. No temporary files or URL/formula inference."""
import base64
import csv
import io
import re
import unicodedata
from decimal import Decimal

import xlsxwriter

from .grading import NUMERIC, STATUS
from .store import require


def csv_text(v):
    if isinstance(v,Decimal):return str(v)
    # Normalise only the detection copy. Preserve original Unicode and whitespace.
    check=unicodedata.normalize('NFKC',v)
    check=''.join(c for c in check if not c.isspace() and unicodedata.category(c)!='Cf')
    if check.startswith(('=','+','-','@','−',"'")) or v.startswith(('\t','\r','\n')) or (
            check and (check[0].isdigit() or ':' in check or '@' in check or check.lower().startswith('www.'))):
        return "'"+v
    return v


def matrix(v):
    periods={t['id']:t['name'] for t in v['terms']}
    columns=[(g,f) for g in v['groups'] for f in g['fields']]
    heads=['Student']*3
    labels=['Surname','First name','Identifier']
    for g,f in columns:
        heads.append(periods[g['term']]+' · '+g['name'])
        labels.append(f['name']+(' / '+f['maximum'] if f['kind'] in NUMERIC else ''))
    if v['report']:
        labels+=['Earned','Possible','Result %','Calculated grade','Override','Final grade','Status']
        heads+=[v['name']]*7
    yield heads
    yield labels
    for r in v['rows']:
        line=[r['surname'],r['first'],r['identifier']]
        for g,f in columns:
            x=r['cells'].get(f['id'],'')
            if g['term'] not in r['terms']:x='N/A'
            elif x in STATUS and x:x=STATUS[x]
            elif x and f['kind'] in (*NUMERIC,'Auto %'):x=Decimal(x)
            elif x.startswith('::'):x=x[1:]
            elif x in STATUS.values():x='Text · '+x
            line.append(x)
        if v['report']:
            out=v['results'][r['id']]
            override=v['report']['overrides'].get(r['id'],'')
            line.extend(Decimal(out[k]) if out.get(k) else '' for k in ['earned','possible','percent'])
            line.extend([out['grade'],override,override or out['grade'],out['reason']])
        yield line


def check_excel(value):
    # XlsxWriter 3.3.6 emits .16G. Also require a lossless 15-significant-
    # digit Excel round trip and a matching binary64 reader representation.
    require(value.is_finite() and Decimal(format(value,'.15g'))==value
            and Decimal(format(value,'.16G'))==value and Decimal(str(float(value)))==value,
            422,'XLSX export stopped. Excel cannot preserve a mark, total or percentage '
                'at its required precision. Use CSV in a decimal-aware reader. No values were changed.')


def download(v,kind):
    title=' · '.join([v['course']['name'],v['terms'][0]['yearName'],v['name']])
    filename='-'.join(re.sub(r'[^\w-]+','_',x)[:45] for x in title.split(' · '))[:155]+'.'+kind
    rows=list(matrix(v))
    require(sum(len(str(x)) for row in rows for x in row)<=4000000,413,'Reduce export size.')
    if kind=='csv':
        out=io.StringIO(newline='')
        writer=csv.writer(out,quoting=csv.QUOTE_ALL)
        writer.writerows([csv_text(x) for x in row] for row in rows)
        raw=out.getvalue().encode('utf-8-sig')
    else:
        for row in rows:
            for value in row:
                if isinstance(value,Decimal):
                    check_excel(value)
        out=io.BytesIO()
        with xlsxwriter.Workbook(out,{'in_memory':True,'strings_to_urls':False,
                   'strings_to_formulas':False,'strings_to_numbers':False}) as book:
            sheet=book.add_worksheet('Markbook')
            sheet.freeze_panes(3,3)
            sheet.hide_gridlines(2)
            styles=[book.add_format(dict(bold=True,bg_color=bg,font_color=fg,valign='vcenter',
                    text_wrap=True)) for bg,fg in [('#191A1C','#EDEEF0'),('#216E6B','#FFFFFF'),('#D9EFEE','#191A1C')]]
            sheet.set_column(0,len(rows[0])-1,22)
            sheet.merge_range(0,0,0,len(rows[0])-1,'',styles[0])
            sheet.write_string(0,0,title,styles[0])
            sheet.set_row(0,32)
            sheet.set_row(1,38)
            sheet.set_row(2,32)
            for i,row in enumerate(rows,1):
                for j,x in enumerate(row):
                    if isinstance(x,Decimal):sheet.write_number(i,j,x)
                    elif x:sheet.write_string(i,j,x,styles[i] if i<3 else None)
            sheet.autofilter(2,0,len(rows),len(rows[0])-1)
        raw=out.getvalue()
    return dict(filename=filename,content=base64.b64encode(raw).decode('ascii'))

"""Exact decimal input, rational intermediates and one explicit rounding step."""
from fractions import Fraction
from decimal import Decimal
from typing import Literal
import re

from pydantic import Field
from .calendar import Model
from .store import require

STATUS = {':A': 'Absent', ':E': 'Exempt', ':N': 'N/A', '': 'Blank'}
NUMERIC = ('Marks', 'Percent')


class Boundary(Model):
    grade: str = Field(min_length=1, max_length=32)
    floor: str


class Policy(Model):
    method: Literal['Points','Weighted','Equal terms','Custom terms']
    missing: Literal['Exclude','Incomplete']
    places: int = Field(default=0, ge=0, le=4)
    rounding: Literal['Half up','Half even']
    scale: list[Boundary] = Field(max_length=30)


def number(text):
    require(re.fullmatch(r'-?[0-9]{1,7}(?:\.[0-9]{1,6})?',text),422,
            'Use up to seven whole digits and six decimal places.')
    return Fraction(Decimal(text))


def positive(text):
    x=number(text)
    require(x>0,422,'Maxima and weights must be positive.')
    return x


def check_scale(scale):
    floors=[number(b['floor']) for b in scale]
    labels=[b['grade'].casefold() for b in scale]
    require(not scale or (floors==sorted(set(floors),reverse=True) and floors[-1]==0
            and floors[0]<=100 and len(set(labels))==len(labels)),422,
            'Use unique grades with descending thresholds from at most 100 down to 0.')


def rounded(v,places=2,mode='Half up'):
    q,r=divmod(abs(v.numerator)*10**places,v.denominator)
    if 2*r>v.denominator or (2*r==v.denominator and (mode=='Half up' or q%2)):
        q+=1
    return str(Decimal(-q if v<0 else q).scaleb(-places))


def grade(scale,percent):
    if not scale:
        return ''
    return next((b['grade'] for b in scale if percent>=number(b['floor'])),scale[-1]['grade'])


def results(groups,rows,report):
    policy=report['policy']
    method=policy['method']
    chosen={g['id']:g for g in groups if g['id'] in report['selected']}
    invalid=len(chosen)!=len(report['selected']) or any(g['archived'] or not g['source'] for g in chosen.values())
    output={}
    for row in rows:
        parts=[]
        missing=False
        for g in chosen.values():
            if invalid or g['term'] not in row['terms']:
                continue
            f=next(f for f in g['fields'] if f['id']==g['source'])
            v=row['cells'].get(f['id'],'')
            if v in STATUS:
                missing |= v in ('',':A')
                continue
            parts.append(dict(id=g['id'],term=g['term'],earned=v,possible=f['maximum'],weight=g['weight']))
        out=output[row['id']]=dict(parts=parts,percent='',grade='',reason='')
        if invalid:
            out['reason']='Review archived or changed selections'
        elif missing and policy['missing']=='Incomplete':
            out['reason']='Incomplete'
        elif not parts:
            out['reason']='No contributing marks'
        else:
            def totals(items):
                return sum(number(p['earned']) for p in items),sum(positive(p['possible']) for p in items)
            if method=='Points':
                earned,possible=totals(parts)
                ratio=earned/possible
                out.update(earned=format(Decimal(rounded(earned,6)).normalize(),'f'),
                           possible=format(Decimal(rounded(possible,6)).normalize(),'f'))
            else:
                if method=='Weighted':
                    pairs=[(number(p['earned'])/positive(p['possible']),positive(p['weight'])) for p in parts]
                else:
                    pairs=[]
                    for t in report['terms']:
                        earned,possible=totals([p for p in parts if p['term']==t])
                        if possible:
                            weight=positive(report['weights'][t]) if method=='Custom terms' else 1
                            pairs.append((earned/possible,weight))
                ratio=sum(v*w for v,w in pairs)/sum(w for _,w in pairs)
            out['percent']=rounded(ratio*100,policy['places'],policy['rounding'])
            out['grade']=grade(policy['scale'],Fraction(out['percent']))
    return output

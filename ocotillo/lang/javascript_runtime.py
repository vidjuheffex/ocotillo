"""Small JS runtime fragments. Emit only dependencies of referenced operations."""

import re

from ocotillo.lang.javascript_dynamic import CONTROL
from ocotillo.lang.javascript_numbers import NUMBERS, NUMERIC

HELPERS = {
    "numbers": NUMBERS,
    "control": CONTROL,
    "mapcps": """(collect,k,f,...lists)=>{
    const arrays=lists.map($array), n=Math.min(...arrays.map(a=>a.length));
    function next(i,rev) {
        if (i===n) return new $bounce(k,[collect ? $list($array(rev).reverse()) : undefined]);
        const resume=x=>next(i+1,collect ? new $pair(x,rev) : rev);
        return new $bounce(f,[resume,...arrays.map(a=>a[i])]);
    }
    return next(0,null);
}""",
    "bounce": "class { constructor(f, args) { this.f=f; this.args=args; } }",
    "call": """(f,...args) => {
    let result = f(...args);
    while (result instanceof $bounce) result = result.f(...result.args);
    return result;
}""",
    "pair": "class { constructor(car,cdr) { this.car=car; this.cdr=cdr; } }",
    "array": """xs => {
    const items = [], seen = new Set();
    while (xs !== null) {
        if (!(xs instanceof $pair) || seen.has(xs)) throw TypeError('expected proper list');
        seen.add(xs);
        items.push(xs.car);
        xs = xs.cdr;
    }
    return items;
}""",
    "list": "(xs,tail=null) => xs.reduceRight((d,a)=>new $pair(a,d),tail)",
    "text": """class {
    constructor(chars) { this.chars=chars; }
    toString() { return this.chars.join(''); }
}""",
    "index": """(xs,i) => {
    if (typeof i !== 'bigint' || i < 0n || i >= xs.length) throw RangeError('invalid index');
    return Number(i);
}""",
    "slice": """(xs,a=0n,b=BigInt(xs.length)) => {
    if (a<0n || b<a || b>xs.length) throw RangeError('invalid range');
    return xs.slice(Number(a),Number(b));
}""",
}

PROCEDURES = {
    **NUMERIC,
    "error-object?": "x=>x instanceof $control.SchemeError",
    "error-object-message": "x=>x.message",
    "error-object-irritants": "x=>x.irritants",
    "for-each": """(f,...lists)=>{
    const arrays=lists.map($array), n=Math.min(...arrays.map(a=>a.length));
    for(let i=0; i<n; i++) $call(f,...arrays.map(a=>a[i]));
}""",
    "apply": "(f,...args)=>new $bounce(f,args.slice(0,-1).concat($array(args.at(-1))))",
    "+": "(...xs)=>xs.reduce((a,b)=>a+b,0n)",
    "*": "(...xs)=>xs.reduce((a,b)=>a*b,1n)",
    "-": "(x,...xs)=>xs.length ? xs.reduce((a,b)=>a-b,x) : -x",
    "not": "x=>x===false",
    "cons": "(a,d)=>new $pair(a,d)",
    "car": "p=>p.car",
    "cdr": "p=>p.cdr",
    "set-car!": "(p,x)=>{p.car=x;}",
    "set-cdr!": "(p,x)=>{p.cdr=x;}",
    "pair?": "x=>x instanceof $pair",
    "null?": "x=>x===null",
    "list?": "x=>{try{$array(x);return true;}catch{return false;}}",
    "list": "(...xs)=>$list(xs)",
    "make-list": "(n,x)=>$list(Array(Number(n)).fill(x))",
    "length": "xs=>BigInt($array(xs).length)",
    "reverse": "xs=>$list($array(xs).reverse())",
    "append": "(...xs)=>xs.length ? $list(xs.slice(0,-1).flatMap($array),xs.at(-1)) : null",
    "list-ref": "(xs,i)=>{const a=$array(xs);return a[$index(a,i)];}",
    "map": """(f,...lists)=>{
    const arrays = lists.map($array);
    const length = Math.min(...arrays.map(a=>a.length));
    return $list(Array.from({length},(_,i)=>$call(f,...arrays.map(a=>a[i]))));
}""",
    "vector": "(...xs)=>xs",
    "vector?": "Array.isArray",
    "make-vector": "(n,x)=>Array(Number(n)).fill(x)",
    "vector-length": "v=>BigInt(v.length)",
    "vector-ref": "(v,i)=>v[$index(v,i)]",
    "vector-set!": "(v,i,x)=>{v[$index(v,i)]=x;}",
    "vector-copy": "$slice",
    "vector-append": "(...vs)=>vs.flat()",
    "vector->list": "(...args)=>$list($slice(...args))",
    "list->vector": "$array",
    "string": "(...cs)=>new $text(cs)",
    "string?": "x=>x instanceof $text",
    "char?": "x=>typeof x==='string'",
    "make-string": "(n,c=' ')=>new $text(Array(Number(n)).fill(c))",
    "string-length": "s=>BigInt(s.chars.length)",
    "string-ref": "(s,i)=>s.chars[$index(s.chars,i)]",
    "string-set!": "(s,i,c)=>{s.chars[$index(s.chars,i)]=c;}",
    "string-copy": "(s,...limits)=>new $text($slice(s.chars,...limits))",
    "substring": "(s,a,b)=>new $text($slice(s.chars,a,b))",
    "string-append": "(...ss)=>new $text(ss.flatMap(s=>s.chars))",
    "string=?": "(s,...ss)=>ss.every(t=>String(t)===String(s))",
    "string->list": "(s,...limits)=>$list($slice(s.chars,...limits))",
    "list->string": "xs=>new $text($array(xs))",
    "string->vector": "(s,...limits)=>$slice(s.chars,...limits)",
    "vector->string": "(...args)=>new $text($slice(...args))",
    "string-upcase": "s=>new $text([...String(s).toUpperCase()])",
    "string-downcase": "s=>new $text([...String(s).toLowerCase()])",
    "char->integer": "c=>BigInt(c.codePointAt(0))",
    "integer->char": "i=>String.fromCodePoint(Number(i))",
}


def prelude(used):
    definitions = {}

    def add(key, expression):
        if key in definitions:
            return
        for dependency in re.findall(r"\$([a-z]+)", expression):
            add(dependency, HELPERS[dependency])
        definitions[key] = f"const ${key} = {expression};"

    for key, expression in used.items():
        add(key, expression)
    return list(definitions.values())

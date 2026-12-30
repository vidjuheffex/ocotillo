"""Small JS runtime fragments. Emit only dependencies of referenced operations."""

import json
import re

from ocotillo.lang import javascript_base, javascript_json, javascript_math, javascript_ports, javascript_standard
from ocotillo.lang.javascript_dynamic import CONTROL, LAZY, RECORDS
from ocotillo.lang.javascript_fetch import FETCH
from ocotillo.lang.javascript_features import FEATURES
from ocotillo.lang.javascript_ffi import FFI
from ocotillo.lang.javascript_futures import FUTURES, PROMISES
from ocotillo.lang.javascript_numbers import EQUAL, NUMBERS, NUMERIC, RATIONALIZE

# Fixed unary is the most common primitive signature. None means no upper bound.
_ARITY = {
    **dict.fromkeys(("vector-map", "vector-for-each", "string-map", "string-for-each"), (2, None)),
    **dict.fromkeys(("member", "assoc"), (2, 3)),
    "features": (0, 0),
    "rationalize": (2, 2),
    **javascript_base.ARITY,
    **javascript_ports.ARITY,
    **javascript_standard.ARITY,
    **javascript_math.ARITY,
    "bytevector": (0, None),
    "make-bytevector": (1, 2),
    "bytevector-u8-ref": (2, 2),
    "bytevector-u8-set!": (3, 3),
    "bytevector-copy": (1, 3),
    **dict.fromkeys(("+", "*", "gcd", "lcm", "list", "append", "vector", "vector-append",
                     "string", "string-append"), (0, None)),
    **dict.fromkeys(("-", "/", "max", "min"), (1, None)),
    **dict.fromkeys(("apply", "for-each", "map", "string=?", "=", "<", ">", "<=", ">="), (2, None)),
    **dict.fromkeys(("make-vector", "make-string", "make-list"), (1, 2)),
    **dict.fromkeys(("vector-copy", "vector->list", "string-copy", "string->list",
                     "string->vector", "vector->string"), (1, 3)),
    **dict.fromkeys(("cons", "set-car!", "set-cdr!", "list-ref", "list-tail", "vector-ref",
                     "string-ref", "make-rectangular", "eq?", "eqv?", "equal?",
                     "floor-quotient", "floor-remainder", "truncate-quotient",
                     "truncate-remainder", "quotient", "remainder", "modulo",
                     "floor/", "truncate/", "expt"), (2, 2)),
    **dict.fromkeys(("list-set!", "vector-set!", "string-set!", "substring"), (3, 3)),
}


def checked(proc, expression, cps):
    minimum, maximum = _ARITY.get(proc, (1, 1))
    limit = "Infinity" if maximum is None else maximum
    return f"$checked(({expression}),{minimum},{limit},{int(cps)})"


def formals(count, rest, *, cps=False):
    maximum = "Infinity" if rest is not None else count
    return f"$arity(arguments.length-{int(cps)},{count},{maximum});"


HELPERS = {
    **javascript_base.HELPERS,
    **javascript_ports.HELPERS,
    **javascript_standard.HELPERS,
    **javascript_math.HELPERS,
    **javascript_json.HELPERS,
    "arity": """(count,min,max)=>{
    if (count<min || count>max) throw TypeError("wrong number of arguments");
}""",
    "checked": """(fn,min,max,offset)=>(...args)=>{
    $arity(args.length-offset,min,max);
    return fn(...args);
}""",
    "requirepair": """p=>{
    if (!(p instanceof $pair)) throw TypeError('expected a pair');
    return p;
}""",
    "requirevector": """v=>{
    if (!Array.isArray(v)) throw TypeError('expected a vector');
    return v;
}""",
    "requiretext": """s=>{
    if (!(s instanceof $text)) throw TypeError('expected a string');
    return s.chars;
}""",
    "numbers": NUMBERS + "()",
    "ffi": FFI,
    "equal": EQUAL,
    "control": CONTROL,
    "rationalize": RATIONALIZE,
    # Private condition types, distinct from host errors or ordinary
    # Scheme errors with similar messages. Link only the requested types.
    "readerror": "class extends $control.SchemeError {}",
    "fileerror": "class extends $control.SchemeError {}",
    "futures": FUTURES,
    "fetch": FETCH,
    "promises": PROMISES,
    "lazy": LAZY,
    "records": RECORDS,
    "iterate": """(convert,finish,k,f,...sources)=>{
    const seq=convert && sources.map(convert);
    const n=seq && Math.min(...seq.map(a=>a.length));
    const done=result=>k ? new $bounce(k,[result]) : result;
    function visit(i,tails,rev) {
        while (seq ? i<n : !tails.includes(null)) {
            const args=seq ? seq.map(a=>a[i]) : tails.map(p=>$requirepair(p).car);
            const next=seq ? null : tails.map(p=>p.cdr);
            if (k) {
                const resume=x=>visit(i+1,next,finish ? new $pair(x,rev) : null);
                return new $bounce(f,[resume,...args]);
            }
            const value=$call(f,...args);
            if (finish) rev=new $pair(value,rev);
            ++i;
            tails=next;
        }
        return done(finish ? finish($array(rev).reverse()) : undefined);
    }
    return visit(0,sources,null);
}""",
    "search": """(assoc,k,key,tail,same)=>{
    const done=value=>k ? new $bounce(k,[value]) : value;
    function visit(xs) {
        while (xs instanceof $pair) {
            const result=assoc ? xs.car : xs, item=$requirepair(result).car;
            if (k && same!==undefined)
                return new $bounce(same,[match=>match===false ? visit(xs.cdr) : done(result),key,item]);
            if ((same===undefined ? $equal(key,item) : $call(same,key,item))!==false)
                return done(result);
            xs=xs.cdr;
        }
        return done(false);
    }
    return visit(tail);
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
    "listtail": """(xs,i)=>{
    if (typeof i!=='bigint' || i<0n) throw RangeError('expected a nonnegative exact list index');
    while (i>0n) { xs=$requirepair(xs).cdr; --i; }
    return xs;
}""",
    "list": "(xs,tail=null) => xs.reduceRight((d,a)=>new $pair(a,d),tail)",
    "text": """class {
    constructor(chars) { this.chars=chars; }
    toString() { return this.chars.join(''); }
}""",
    "requirebytes": """v=>{
    if (!(v instanceof Uint8Array)) throw TypeError('expected a bytevector');
    return v;
}""",
    "u8": """v=>{
    if (typeof v!=='bigint' || v<0n || v>255n) throw RangeError('expected an exact byte');
    return Number(v);
}""",
    "index": """(xs,i) => {
    if (typeof i !== 'bigint' || i < 0n || i >= xs.length) throw RangeError('invalid index');
    return Number(i);
}""",
    "slice": """(xs,a=0n,b=BigInt(xs.length)) => {
    if (typeof a!=='bigint' || typeof b!=='bigint' || a<0n || b<a || b>xs.length)
        throw RangeError('invalid range');
    return xs.slice(Number(a),Number(b));
}""",
}

_ITERATORS = {
    "map": ("null", "$list"),
    "for-each": ("null", "null"),
    "vector-map": ("$requirevector", "xs=>xs"),
    "vector-for-each": ("$requirevector", "null"),
    "string-map": ("$requiretext", "xs=>new $text(xs)"),
    "string-for-each": ("$requiretext", "null"),
}
CALLBACKS = (*_ITERATORS, "assoc", "member")


def callback(proc, cps):
    target = "k" if cps else "null"
    params = "k,...args" if cps else "...args"
    if proc in _ITERATORS:
        convert, finish = _ITERATORS[proc]
        return f"({params})=>$iterate({convert},{finish},{target},...args)"
    return f"({params})=>$search({str(proc == 'assoc').lower()},{target},...args)"


PROCEDURES = {
    **NUMERIC,
    "error-object?": "x=>x instanceof $control.SchemeError",
    "error-object-message": "x=>x.message",
    "error-object-irritants": "x=>x.irritants",
    "apply": "(f,...args)=>new $bounce(f,args.slice(0,-1).concat($array(args.at(-1))))",
    "not": "x=>x===false",
    "cons": "(a,d)=>new $pair(a,d)",
    "car": "p=>$requirepair(p).car",
    "cdr": "p=>$requirepair(p).cdr",
    "set-car!": "(p,x)=>{$requirepair(p).car=x;}",
    "set-cdr!": "(p,x)=>{$requirepair(p).cdr=x;}",
    "pair?": "x=>x instanceof $pair",
    "null?": "x=>x===null",
    "list?": "x=>{try{$array(x);return true;}catch{return false;}}",
    "list": "(...xs)=>$list(xs)",
    "make-list": "(n,x)=>$list(Array(Number(n)).fill(x))",
    "length": "xs=>BigInt($array(xs).length)",
    "reverse": "xs=>$list($array(xs).reverse())",
    "append": "(...xs)=>xs.length ? $list(xs.slice(0,-1).flatMap($array),xs.at(-1)) : null",
    "list-tail": "$listtail",
    "list-ref": "(xs,i)=>$requirepair($listtail(xs,i)).car",
    "list-set!": "(xs,i,x)=>{$requirepair($listtail(xs,i)).car=x;}",
    **{name: callback(name, False) for name in CALLBACKS},
    "vector": "(...xs)=>xs",
    "vector?": "Array.isArray",
    "make-vector": "(n,x)=>Array(Number(n)).fill(x)",
    "vector-length": "v=>BigInt($requirevector(v).length)",
    "vector-ref": "(v,i)=>$requirevector(v)[$index(v,i)]",
    "vector-set!": "(v,i,x)=>{$requirevector(v)[$index(v,i)]=x;}",
    "vector-copy": "(v,...limits)=>$slice($requirevector(v),...limits)",
    "vector-append": "(...vs)=>vs.flatMap($requirevector)",
    "vector->list": "(v,...limits)=>$list($slice($requirevector(v),...limits))",
    "list->vector": "$array",
    "string": "(...cs)=>new $text(cs)",
    "string?": "x=>x instanceof $text",
    "char?": "x=>typeof x==='string'",
    "make-string": "(n,c=' ')=>new $text(Array(Number(n)).fill(c))",
    "string-length": "s=>BigInt($requiretext(s).length)",
    "string-ref": "(s,i)=>$requiretext(s)[$index(s.chars,i)]",
    "string-set!": "(s,i,c)=>{$requiretext(s)[$index(s.chars,i)]=c;}",
    "string-copy": "(s,...limits)=>new $text($slice($requiretext(s),...limits))",
    "substring": "(s,a,b)=>new $text($slice($requiretext(s),a,b))",
    "string-append": "(...ss)=>new $text(ss.flatMap($requiretext))",
    "string=?": "(s,...ss)=>ss.every(t=>String(t)===String(s))",
    "string->list": "(s,...limits)=>$list($slice($requiretext(s),...limits))",
    "list->string": "xs=>new $text($array(xs))",
    "string->vector": "(s,...limits)=>$slice($requiretext(s),...limits)",
    "vector->string": "(...args)=>new $text($slice(...args))",
    "string-upcase": "s=>new $text([...$requiretext(s).join('').toUpperCase()])",
    "string-downcase": "s=>new $text([...$requiretext(s).join('').toLowerCase()])",
    "char->integer": "c=>BigInt(c.codePointAt(0))",
    "integer->char": "i=>String.fromCodePoint(Number(i))",
    "procedure?": "x=>typeof x==='function'",
    "bytevector?": "x=>x instanceof Uint8Array",
    "bytevector": "(...xs)=>Uint8Array.from(xs,$u8)",
    "make-bytevector": "(n,fill=0n)=>{if(typeof n!=='bigint'||n<0n||n>4294967295n)throw RangeError('invalid bytevector length');return new Uint8Array(Number(n)).fill($u8(fill));}",
    "bytevector-length": "v=>BigInt($requirebytes(v).length)",
    "bytevector-u8-ref": "(v,i)=>BigInt($requirebytes(v)[$index(v,i)])",
    "bytevector-u8-set!": "(v,i,x)=>{$requirebytes(v)[$index(v,i)]=$u8(x);}",
    "bytevector-copy": "(v,...limits)=>$slice($requirebytes(v),...limits)",
    "features": "()=>$list(" + json.dumps(FEATURES) + ".map(Symbol.for))",
    **javascript_base.PROCEDURES,
    **javascript_ports.PROCEDURES,
    "rationalize": "$rationalize",
    "read-error?": "x=>x instanceof $readerror",
    "file-error?": "x=>x instanceof $fileerror",
    **javascript_standard.PROCEDURES,
    **javascript_math.PROCEDURES,
    **javascript_json.PREDICATES,
}


def prelude(used):
    definitions = {}

    def add(key, expression):
        if key in definitions:
            return
        if callable(expression):
            expression = expression()
        for dependency in re.findall(r"\$([a-z][a-z0-9]*)", expression):
            if dependency not in definitions:
                add(dependency, used[dependency] if dependency in used else HELPERS[dependency])
        definitions[key] = f"const ${key} = {expression};"

    for key, expression in used.items():
        add(key, expression)
    return list(definitions.values())

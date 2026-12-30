"""Small, independently linked (scheme base) procedures for the JS target."""

from ocotillo.lang.javascript_numeric_syntax import FORMAT_NUMBER, PARSE_NUMBER, RADIX

# These operations can create or inspect exact fractions and complex numbers.
# Select wide arithmetic across the program, including imported libraries.
WIDE = frozenset(("number->string", "string->number", "assv", "memv", "rationalize"))

HELPERS = {
    "radix": RADIX,
    "formatnumber": FORMAT_NUMBER,
    "parsenumber": PARSE_NUMBER,
    "symbolname": """x=>{
    if (typeof x!=='symbol') throw TypeError('expected a symbol');
    return Symbol.keyFor(x);
}""",
    "charcode": """x=>{
    if (typeof x!=='string'||Array.from(x).length!==1) throw TypeError('expected a character');
    return x.codePointAt(0);
}""",
    # Native string ordering compares UTF-16 code units. Scheme strings are
    # arrays of characters, including single elements above U+FFFF.
    "textorder": """(a,b)=>{
    for (let i=0;i<Math.min(a.length,b.length);i++) {
        const delta=a[i].codePointAt(0)-b[i].codePointAt(0);
        if (delta) return delta;
    }
    return a.length-b.length;
}""",
    "ordered": """(xs,test)=>{
    for (let j=1;j<xs.length;j++) if (!test(xs[j-1],xs[j])) return false;
    return true;
}""",
    "lookup": """(key,xs,assoc,same)=>{
    const seen=new Set();
    while (xs!==null&&!seen.has(xs)) {
        seen.add(xs);
        const item=$requirepair(xs).car;
        if (same(key,assoc?$requirepair(item).car:item)) return assoc?item:xs;
        xs=xs.cdr;
    }
    return false;
}""",
    "copylist": """xs=>{
    const copies=new Map(), head=new $pair();
    let last=head;
    while (xs instanceof $pair&&!copies.has(xs)) {
        last.cdr=new $pair(xs.car);
        last=last.cdr;
        copies.set(xs,last);
        xs=xs.cdr;
    }
    last.cdr=copies.get(xs)??xs;
    return head.cdr;
}""",
    "appendbytes": """(...args)=>{
    const parts=args.map($requirebytes);
    const out=new Uint8Array(parts.reduce((n,x)=>n+x.length,0));
    let i=0;
    for (const part of parts) { out.set(part,i); i+=part.length; }
    return out;
}""",
    # Snapshot the source slice before writing. Overlapping copies behave
    # like a copy through a temporary, and a bad range leaves the target alone.
    "copyinto": """(to,at,source,...limits)=>{
    const part=$slice(source,...limits);
    if (typeof at!=='bigint'||at<0n||at+BigInt(part.length)>BigInt(to.length))
        throw RangeError('invalid copy destination');
    for (let i=0;i<part.length;i++) to[Number(at)+i]=part[i];
}""",
    "fillrange": """(xs,value,a=0n,b=BigInt(xs.length))=>{
    if (typeof a!=='bigint'||typeof b!=='bigint'||a<0n||b<a||b>xs.length)
        throw RangeError('invalid fill range');
    xs.fill(value,Number(a),Number(b));
}""",
}


_COMPARISONS = {
    **{f"char{op}?": f"(...xs)=>$ordered(xs.map($charcode),(a,b)=>a{js}b)"
       for op, js in (("=", "==="), ("<", "<"), (">", ">"), ("<=", "<="), (">=", ">="))},
    **{f"string{op}?": f"(...xs)=>$ordered(xs.map($requiretext),(a,b)=>$textorder(a,b){op}0)"
       for op in ("<", ">", "<=", ">=")},
    "boolean=?": """(...xs)=>{
    if (xs.some(x=>typeof x!=='boolean')) throw TypeError('expected a boolean');
    return xs.every(x=>x===xs[0]);
}""",
    "symbol=?": "(...xs)=>$ordered(xs.map($symbolname),(a,b)=>a===b)",
}

_COPIES = {
    name+"-copy!": f"(to,i,src,...limits)=>$copyinto({check}(to),i,{check}(src),...limits)"
    for name, check in (("string", "$requiretext"), ("vector", "$requirevector"),
                        ("bytevector", "$requirebytes"))
}

_SEARCHES = {
    name+suffix: f"(key,xs)=>$lookup(key,xs,{assoc},{same})"
    for name, assoc in (("ass", "true"), ("mem", "false"))
    for suffix, same in (("q", "Object.is"), ("v", "$numbers.eqv"))
}

ARITY = {
    **dict.fromkeys(_COMPARISONS, (2, None)),
    **dict.fromkeys(_SEARCHES, (2, 2)),
    **dict.fromkeys(_COPIES, (3, 5)),
    **dict.fromkeys(("number->string", "string->number"), (1, 2)),
    **dict.fromkeys(("string->utf8", "utf8->string"), (1, 3)),
    **dict.fromkeys(("string-fill!", "vector-fill!"), (2, 4)),
    "bytevector-append": (0, None),
}

PROCEDURES = {
    "number->string": "$formatnumber",
    "string->number": "$parsenumber",
    "boolean?": "x=>typeof x==='boolean'",
    "symbol?": "x=>typeof x==='symbol'",
    "symbol->string": "x=>new $text(Array.from($symbolname(x)))",
    "string->symbol": "s=>Symbol.for($requiretext(s).join(''))",
    "caar": "x=>$requirepair($requirepair(x).car).car",
    "cadr": "x=>$requirepair($requirepair(x).cdr).car",
    "cdar": "x=>$requirepair($requirepair(x).car).cdr",
    "cddr": "x=>$requirepair($requirepair(x).cdr).cdr",
    "list-copy": "$copylist",
    "string->utf8": """(s,...limits)=>
    new TextEncoder().encode($slice($requiretext(s),...limits).join(''))""",
    "utf8->string": """(v,...limits)=>{
    const decoder=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true});
    return new $text(Array.from(decoder.decode($slice($requirebytes(v),...limits))));
}""",
    "bytevector-append": "$appendbytes",
    "vector-fill!": "(v,x,...limits)=>$fillrange($requirevector(v),x,...limits)",
    "string-fill!": """(s,c,...limits)=>{
    $charcode(c);
    $fillrange($requiretext(s),c,...limits);
}""",
    **_COMPARISONS,
    **_COPIES,
    **_SEARCHES,
}

"""Demand-linked procedures for the standalone deployment target."""

import json
from functools import cache
from itertools import product


@cache
def _mapping(name):
    # Only encode a table on first use. Consecutive runs typically have
    # stride one (ASCII) or two (alternating upper/lower pairs).
    from ocotillo.runtime import _unicode_simple_case

    pairs = sorted(getattr(_unicode_simple_case, name).items())
    runs = []
    for key, value in pairs:
        offset = value - key
        if runs and offset == runs[-1][3]:
            first, last, step, _ = runs[-1]
            if key - last == step or (first == last and key == last + 2):
                runs[-1] = first, key, key - last, offset
                continue
        runs.append((key, key, 1, offset))
    return "$casemap(" + json.dumps(runs, separators=(",", ":")) + ")"


def _cxr(path):
    expression = "x"
    for step in reversed(path):
        expression = f"$requirepair({expression}).c{step}r"
    return "x=>" + expression


_CASELESS = {
    f"{kind}-ci{op}?": f"(...xs)=>$ordered(xs.map({convert}),(a,b)=>{key}{test}0)"
    for kind, convert, key in (("char", "$foldcode", "(a-b)"), ("string", "$foldtext", "$textorder(a,b)"))
    for op, test in (("=", "==="), ("<", "<"), (">", ">"), ("<=", "<="), (">=", ">="))
}

ARITY = {
    **dict.fromkeys(_CASELESS, (2, None)),
    **dict.fromkeys(("current-second", "current-jiffy", "jiffies-per-second"), (0, 0)),
}

HELPERS = {
    "casemap": """ranges=>c=>{
    const n=$charcode(c);
    let lo=0,hi=ranges.length;
    while (lo<hi) {
        const mid=(lo+hi)>>1;
        const [start,end,step,offset]=ranges[mid];
        if (n<start) hi=mid;
        else if (n>end) lo=mid+1;
        else return (n-start)%step===0?n+offset:n;
    }
    return n;
}""",
    "foldcode": lambda: _mapping("FOLD"),
    "uppercode": lambda: _mapping("UPPER"),
    "lowercode": lambda: _mapping("LOWER"),
    # Full folding also expands ligatures, sharp S, dotted I and Greek
    # combinations. Use a scalar at a time to avoid contextual final sigma.
    "foldtext": r"""s=>{
    const out=[];
    for (const c of $requiretext(s)) {
        const simple=String.fromCodePoint($foldcode(c));
        const upper=simple.toUpperCase();
        if (simple==='\u0130') out.push('i','\u0307');
        else if ([...upper].length>1) out.push(...upper.toLowerCase());
        else out.push(simple);
    }
    return out;
}""",
    "digit": r"""c=>{
    const n=$charcode(c);
    if (!/\p{Decimal_Number}/u.test(c)) return false;
    // Decimal sets are consecutive groups of ten, sometimes adjacent.
    let first=n;
    while (first && /\p{Decimal_Number}/u.test(String.fromCodePoint(first-1))) first--;
    return BigInt((n-first)%10);
}""",
}

PROCEDURES = {
    **{"c" + "".join(path) + "r": _cxr(path)
       for length in (3, 4) for path in product("ad", repeat=length)},
    **{f"char-{name}?": rf"c=>{{ $charcode(c); return /\p{{{prop}}}/u.test(c); }}"
       for name, prop in (("alphabetic", "Alphabetic"), ("numeric", "Decimal_Number"),
                          ("whitespace", "White_Space"), ("upper-case", "Uppercase"),
                          ("lower-case", "Lowercase"))},
    "digit-value": "$digit",
    "char-upcase": "c=>String.fromCodePoint($uppercode(c))",
    "char-downcase": "c=>String.fromCodePoint($lowercode(c))",
    "char-foldcase": "c=>String.fromCodePoint($foldcode(c))",
    "string-foldcase": "s=>new $text($foldtext(s))",
    **_CASELESS,
    # Match the UTC fallback in runtime.system_interface.current_second.
    "current-second": "()=>Date.now()/1000+37",
    "current-jiffy": "()=>BigInt(Math.floor(globalThis.performance.now()*1e6))",
    "jiffies-per-second": "()=>1000000000n",
}

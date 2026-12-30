"""Numeric operations for the experimental JS target."""

NUMBERS = """(checkForeign=>{
    const boxed=new WeakSet();
    function box(x) { boxed.add(x); return Object.freeze(x); }
    const number=x=>typeof x==='bigint'||typeof x==='number'||boxed.has(x);
    const isReal=x=>number(x)&&x.r===undefined;
    const isRational=x=>isReal(x)&&(exact(x)||Number.isFinite(x));
    function invalid(x,who,expected) {
        if (checkForeign) checkForeign([x]);
        throw TypeError(who+': expected '+expected);
    }
    function requireNumber(x,who) {
        if (!number(x)) invalid(x,who,'a number');
        return x;
    }
    function requireReal(x,who) {
        if (!isReal(x)) invalid(x,who,'a real number');
        return x;
    }
    function integer(x,who) {
        if (typeof x!=='bigint'&&!Number.isInteger(x)) invalid(x,who,'an integer');
        return BigInt(x);
    }
    function ratio(n,d) {
        if (!d) throw RangeError('exact division by zero');
        if (d<0n) { n=-n; d=-d; }
        let a=n<0n?-n:n, b=d;
        while (b) [a,b]=[b,a%b];
        n/=a; d/=a;
        return d===1n ? n : box({n,d,toString(){return n+'/'+d;}});
    }
    const parts=x=>typeof x==='bigint' ? [x,1n] : [x.n,x.d];
    const real=x=>x.r===undefined ? x : x.r;
    const imag=x=>x.i===undefined ? (typeof x==='number'?0:0n) : x.i;
    const exact=x=>x.r===undefined ? typeof x!=='number' : exact(x.r)&&exact(x.i);
    function float(x) {
        if (x.d===undefined) return Number(x);
        const negative=x.n<0n, n=negative?-x.n:x.n, d=x.d;
        if (n<=9007199254740991n && d<=9007199254740991n) return Number(x.n)/Number(d);
        // Round the quotient once, even when either component would overflow
        // as a Number. One binary64 significand has 53 bits including its lead.
        let e=n.toString(2).length-d.toString(2).length;
        if ((e>=0 ? n<(d<<BigInt(e)) : (n<<BigInt(-e))<d)) e--;
        const scale=Math.max(-1074,e-52);
        const a=scale<0 ? n<<BigInt(-scale) : n;
        const b=scale>0 ? d<<BigInt(scale) : d;
        let q=a/b;
        const twice=2n*(a%b);
        if (twice>b || (twice===b && q%2n)) q++;
        const result=Number(q)*2**scale;
        return negative ? -result : result;
    }
    function asExact(x) {
        if (exact(x)) return x;
        if (x.r!==undefined) return complex(asExact(x.r),asExact(x.i));
        if (!Number.isFinite(x)) throw RangeError('no finite exact representation');
        let scale=1n;
        while (!Number.isInteger(x)) { x*=2; scale*=2n; }
        return ratio(BigInt(x),scale);
    }
    function asInexact(x) {
        return x.r===undefined ? float(x) : complex(float(x.r),float(x.i));
    }
    function complex(r,i) {
        if (i===0n) return r;
        if (!exact(r)||!exact(i)) {r=float(r); i=float(i);}
        return box({r,i,toString(){return String(r)+(float(i)<0?'':'+')+String(i)+'i';}});
    }
    function op(sign,x,y) {
        requireNumber(x,sign); requireNumber(y,sign);
        if (sign==='/' && y===0n) throw RangeError('/: division by exact zero');
        if (x.r!==undefined || y.r!==undefined) {
            const a=real(x), b=imag(x), c=real(y), d=imag(y);
            const mul=(p,q)=>op('*',p,q), add=(p,q)=>op('+',p,q), sub=(p,q)=>op('-',p,q);
            switch(sign) {
                case '==': return op('==',a,c)&&op('==',b,d);
                case '+': return complex(add(a,c),add(b,d));
                case '-': return complex(sub(a,c),sub(b,d));
                case '*': return complex(sub(mul(a,c),mul(b,d)),add(mul(a,d),mul(b,c)));
                case '/': {
                    const den=add(mul(c,c),mul(d,d));
                    return complex(op('/',add(mul(a,c),mul(b,d)),den),
                                   op('/',sub(mul(b,c),mul(a,d)),den));
                }
                default: throw TypeError('ordered comparison requires real operands');
            }
        }
        const both=exact(x)&&exact(y);
        if (both && (x.d!==undefined || y.d!==undefined || sign==='/')) {
            const [a,b]=parts(x), [c,d]=parts(y);
            switch(sign) {
                case '+': return ratio(a*d+b*c,b*d);
                case '-': return ratio(a*d-b*c,b*d);
                case '*': return ratio(a*c,b*d);
                case '/': return ratio(a*d,b*c);
                default: return op(sign,a*d,b*c);
            }
        }
        if (!both && ['+','-','*','/'].includes(sign)) {x=float(x); y=float(y);}
        if (x.d!==undefined && Number.isFinite(y)) return op(sign,x,asExact(y));
        if (y.d!==undefined && Number.isFinite(x)) return op(sign,asExact(x),y);
        // The remaining ratio comparisons are against NaN or infinity.
        // Every exact rational is finite, regardless of its magnitude.
        if (x.d!==undefined) x=0;
        if (y.d!==undefined) y=0;
        switch(sign) {
            case '+': return x+y;
            case '-': return x-y;
            case '*': return x*y;
            case '/': return x/y;
            case '==': return x==y;
            case '<': return x<y;
            case '<=': return x<=y;
            case '>': return x>y;
            case '>=': return x>=y;
        }
    }
    function eqv(x,y) {
        if (Object.is(x,y)) return true;
        if (!number(x) || !number(y) || exact(x)!==exact(y)) return false;
        if (x.r!==undefined || y.r!==undefined)
            return x.r!==undefined && y.r!==undefined && eqv(x.r,y.r) && eqv(x.i,y.i);
        return x.d!==undefined && x.n===y.n && x.d===y.d;
    }
    function compare(sign,x,...xs) {
        let ok=true;
        for (const y of xs) {
            if (!op(sign,x,y)) ok=false;
            x=y;
        }
        return ok;
    }
    function extreme(who,sign,x,...xs) {
        requireReal(x,who);
        let inexact=!exact(x);
        for (const y of xs) {
            requireReal(y,who);
            if (!exact(y)) inexact=true;
            if (Number.isNaN(y)||op(sign,y,x)) x=y;
        }
        return inexact ? float(x) : x;
    }
    function divide(floor,x,y) {
        const who=floor?'floor/':'truncate/';
        const n=integer(x,who), m=integer(y,who);
        if (!m) throw RangeError(who+': division by zero');
        let q=n/m, r=n%m;
        if (floor && r && (r<0n)!==(m<0n)) { q--; r+=m; }
        return x===0n || (exact(x)&&exact(y)) ? [q,r] : [Number(q),Number(r)];
    }
    function power(x,y) {
        requireNumber(x,'expt'); requireNumber(y,'expt');
        if (typeof y==='bigint') {
            if (y===0n && !exact(x)) return isReal(x)?1:complex(1,0);
            let n=y<0n?-y:y, result=1n;
            while (n) {
                if (n%2n) result=op('*',result,x);
                n/=2n;
                if (n) x=op('*',x,x);
            }
            return y<0n ? op('/',1n,result) : result;
        }
        if (isReal(x)&&isReal(y)&&(float(x)>=0 || Number.isInteger(float(y))))
            return float(x)**float(y);
        const a=float(real(x)), b=float(imag(x)), c=float(real(y)), d=float(imag(y));
        const radius=Math.log(Math.hypot(a,b)), theta=Math.atan2(b,a);
        const magnitude=Math.exp(c*radius-d*theta), angle=c*theta+d*radius;
        return complex(magnitude*Math.cos(angle),magnitude*Math.sin(angle));
    }
    function integerSqrt(x) {
        if (typeof x!=='bigint'||x<0n)
            throw RangeError('exact-integer-sqrt: expected a nonnegative exact integer');
        if (x<2n) return [x,0n];
        let q=1n<<BigInt(Math.ceil(x.toString(2).length/2));
        for (;;) {
            const next=(q+x/q)/2n;
            if (next>=q) return [q,x-q*q];
            q=next;
        }
    }
    function rounded(x,mode) {
        requireReal(x,mode);
        if (typeof x==='bigint' || (typeof x==='number' && !Number.isFinite(x))) return x;
        const [n,d]=parts(asExact(x));
        let q=n/d;
        const r=n%d, step=r<0n?-1n:1n;
        if (mode==='floor' && r<0n) q--;
        if (mode==='ceiling' && r>0n) q++;
        if (mode==='round' && (2n*r*step>d || (2n*r*step===d && q%2n))) q+=step;
        return exact(x) ? q : Number(q);
    }
    function common(xs,lcm) {
        let result=lcm?1n:0n, inexact=false;
        for (const x of xs) {
            const n=integer(x,lcm?'lcm':'gcd');
            if (!exact(x)) inexact=true;
            let a=result, b=n<0n?-n:n;
            const product=a*b;
            while (b) [a,b]=[b,a%b];
            result=lcm && a ? product/a : a;
        }
        return inexact ? Number(result) : result;
    }
    function component(x,key) {
        if (!isRational(x)) throw TypeError('expected a rational number');
        const z=asExact(x);
        const result=key==='n' ? z.n??z : z.d??1n;
        return exact(x) ? result : Number(result);
    }
    function negate(x) {
        requireNumber(x,'-');
        if (x.r!==undefined) return complex(negate(x.r),negate(x.i));
        return x.d===undefined ? -x : ratio(-x.n,x.d);
    }
    return {ratio,complex,op,eqv,real,imag,exact,asExact,asInexact,number,isReal,isRational,
            requireNumber,requireReal,integer,compare,extreme,divide,component,negate,rounded,common,power,integerSqrt};
})"""

# Link independently of the numeric tower. As in base_runtime._simplest_between,
# keep both interval endpoints exact and accumulate the common prefix iteratively.
RATIONALIZE = """(x,y)=>{
    $numbers.requireReal(x,'rationalize');
    $numbers.requireReal(y,'rationalize');
    const exact=$numbers.exact(x)&&$numbers.exact(y);
    if (Number.isNaN(x)||Number.isNaN(y)) return NaN;
    if (!$numbers.isRational(y)) return $numbers.isRational(x)?0:NaN;
    if (!$numbers.isRational(x)) return x;
    const center=$numbers.asExact(x), radius=$numbers.asExact(y);
    const finish=z=>exact?z:$numbers.asInexact(z);
    if (radius===0n) return finish(center);
    const abs=n=>n<0n?-n:n;
    const xn=center.n??center, xd=center.d??1n, yd=radius.d??1n;
    const mid=abs(xn)*yd, delta=abs(radius.n??radius)*xd;
    if (mid<=delta) return finish(0n);
    let ln=mid-delta, ld=xd*yd, hn=mid+delta, hd=ld;
    // Prefix transform (a*t+b)/(c*t+d). Stop at the first integer
    // in the closed interval. Otherwise invert the fractional remainders.
    let a=1n, b=0n, c=0n, d=1n;
    for (;;) {
        const k=ln/ld, rem=ln%ld;
        if (!rem || (k+1n)*hd<=hn) {
            const t=rem?k+1n:k, n=a*t+b;
            return finish($numbers.ratio(xn<0n?-n:n,c*t+d));
        }
        [ln,ld,hn,hd]=[hd,hn-k*hd,ld,rem];
        [a,b,c,d]=[a*k+b,a,c*k+d,c];
    }
}"""

EQUAL = """(a,b)=>{
    const todo=[[a,b]], seen=new Map();
    while (todo.length) {
        const [x,y]=todo.pop();
        if ($numbers.eqv(x,y)) continue;
        if (x instanceof $text && y instanceof $text && String(x)===String(y)) continue;
        if (x instanceof Uint8Array && y instanceof Uint8Array) {
            if (x.length!==y.length || !x.every((octet,i)=>octet===y[i])) return false;
            continue;
        }
        if (seen.get(x)?.has(y)) continue;
        if (x instanceof $pair && y instanceof $pair) {
            todo.push([x.car,y.car],[x.cdr,y.cdr]);
        } else if (Array.isArray(x) && Array.isArray(y) && x.length===y.length) {
            for (let i=0;i<x.length;++i) todo.push([x[i],y[i]]);
        } else return false;
        if (!seen.has(x)) seen.set(x,new Set());
        seen.get(x).add(y);
    }
    return true;
}"""


def binary(op, wide):
    """Keep integer/float snippets independent of the boxed number runtime."""
    if wide:
        return f"(a,b)=>$numbers.op('{op}',a,b)"
    promote = ("if (typeof a!==typeof b) { a=Number(a); b=Number(b); }"
               if op in ("+", "-", "*") else "")
    # After validation, JS abstract equality compares BigInt and Number
    # mathematically, including integers beyond the binary64 precision limit.
    return f"""(a,b)=>{{
    if ((typeof a!=='bigint'&&typeof a!=='number')||
        (typeof b!=='bigint'&&typeof b!=='number')) throw TypeError('{op}: expected a number');
    {promote}
    return a {op} b;
}}"""


NUMERIC = {
    **{op: f"(...xs)=>xs.length===0?{unit}n:xs.length===1?$numbers.requireNumber(xs[0],'{op}')"
           f":xs.reduce((a,b)=>$numbers.op('{op}',a,b))"
       for op, unit in (("+", 0), ("*", 1))},
    "-": "(x,...xs)=>xs.length?xs.reduce((a,b)=>$numbers.op('-',a,b),x):$numbers.negate(x)",
    "/": "(x,...xs)=>xs.length?xs.reduce((a,b)=>$numbers.op('/',a,b),x):$numbers.op('/',1n,x)",
    **{op: f"(...xs)=>$numbers.compare('{op if op != '=' else '=='}',...xs)"
       for op in ("=", "<", ">", "<=", ">=")},
    "eq?": "Object.is",
    "eqv?": "$numbers.eqv",
    "equal?": "$equal",
    "number?": "$numbers.number",
    "complex?": "$numbers.number",
    "real?": "$numbers.isReal",
    "rational?": "$numbers.isRational",
    "integer?": "x=>typeof x==='bigint'||Number.isInteger(x)",
    "exact-integer?": "x=>typeof x==='bigint'",
    "zero?": "x=>$numbers.op('==',x,0n)",
    "positive?": "x=>$numbers.op('>',x,0n)",
    "negative?": "x=>$numbers.op('<',x,0n)",
    "odd?": "x=>$numbers.integer(x,'odd?')%2n!==0n",
    "even?": "x=>$numbers.integer(x,'even?')%2n===0n",
    "min": "(...xs)=>$numbers.extreme('min','<',...xs)",
    "max": "(...xs)=>$numbers.extreme('max','>',...xs)",
    "abs": "x=>$numbers.op('<',$numbers.requireReal(x,'abs'),0n)||Object.is(x,-0)?$numbers.negate(x):x",
    "gcd": "(...xs)=>$numbers.common(xs,false)",
    "lcm": "(...xs)=>$numbers.common(xs,true)",
    **{name: f"x=>$numbers.rounded(x,'{name}')" for name in ("floor", "ceiling", "truncate", "round")},
    "expt": "$numbers.power",
    "exact-integer-sqrt": "x=>$control.packet($numbers.integerSqrt(x))",
    "square": "x=>$numbers.op('*',x,x)",
    "make-rectangular": "(a,b)=>$numbers.complex($numbers.requireReal(a,'make-rectangular'),$numbers.requireReal(b,'make-rectangular'))",
    "numerator": "x=>$numbers.component(x,'n')",
    "denominator": "x=>$numbers.component(x,'d')",
    **{name: f"x=>$numbers.{fn}($numbers.requireNumber(x,'{name}'))"
       for name, fn in (("exact", "asExact"), ("inexact", "asInexact"), ("exact?", "exact"),
                        ("real-part", "real"), ("imag-part", "imag"))},
    "inexact?": "x=>!$numbers.exact($numbers.requireNumber(x,'inexact?'))",
    **{name: f"(x,y)=>$numbers.divide({floor},x,y)[{index}]"
       for name, floor, index in (
           ("floor-quotient", "true", 0), ("floor-remainder", "true", 1),
           ("truncate-quotient", "false", 0), ("truncate-remainder", "false", 1),
           ("quotient", "false", 0), ("remainder", "false", 1), ("modulo", "true", 1))},
    "floor/": "(x,y)=>$control.packet($numbers.divide(true,x,y))",
    "truncate/": "(x,y)=>$control.packet($numbers.divide(false,x,y))",
    "nan?": "x=>[$numbers.real($numbers.requireNumber(x,'nan?')),$numbers.imag(x)].some(Number.isNaN)",
    "infinite?": "x=>[$numbers.real($numbers.requireNumber(x,'infinite?')),$numbers.imag(x)].some(z=>typeof z==='number'&&Math.abs(z)===Infinity)",
    "finite?": "x=>[$numbers.real($numbers.requireNumber(x,'finite?')),$numbers.imag(x)].every(z=>$numbers.exact(z)||Number.isFinite(z))",
}

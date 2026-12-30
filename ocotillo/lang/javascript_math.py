"""Standalone complex and inexact operations, using the existing number tower."""

ARITY = {"make-polar": (2, 2), "log": (1, 2), "atan": (1, 2)}

HELPERS = {
    "asreal": "(x,who)=>$numbers.asInexact($numbers.requireReal(x,who))",
    "parts": """(z,who)=>{
    $numbers.requireNumber(z,who);
    return [$numbers.asInexact($numbers.real(z)),$numbers.asInexact($numbers.imag(z))];
}""",
    "signbit": "x=>x<0||Object.is(x,-0)",
    "polar": """(r,t)=>$numbers.complex(r*Math.cos(t),r*Math.sin(t))""",
    "root": """z=>{
    const N=$numbers;
    N.requireNumber(z,'sqrt');
    if (N.isReal(z)) {
        if (N.exact(z) && (z.n??z)>=0n) {
            const [a,r]=N.integerSqrt(z.n??z), [b,s]=N.integerSqrt(z.d??1n);
            if (!r && !s) return N.ratio(a,b);
        }
        const x=N.asInexact(z);
        if (N.exact(z) && (x===0 || !Number.isFinite(x))) {
            // The square root may fit in binary64 even if z does not.
            const negative=(z.n??z)<0n, n=negative?-(z.n??z):(z.n??z), d=z.d??1n;
            const shift=Math.floor((n.toString(2).length-d.toString(2).length)/2);
            const scaled=shift<0?N.ratio(n<<BigInt(-2*shift),d):N.ratio(n,d<<BigInt(2*shift));
            const root=Math.sqrt(N.asInexact(scaled))*2**shift;
            return negative?N.complex(0,root):root;
        }
        return x<0 ? N.complex(0,Math.sqrt(-x)) : Math.sqrt(x);
    }
    const [x,y]=$parts(z,'sqrt');
    if (Math.abs(y)===Infinity) return N.complex(Infinity,y);
    if (x===-Infinity) return N.complex(0,$signbit(y)?-Infinity:Infinity);
    if (x===Infinity) return N.complex(Infinity,$signbit(y)?-0:0);
    if (y===0) return x<0 ? N.complex(0,Math.sqrt(-x)) : N.complex(Math.sqrt(Math.abs(x)),y);
    // Scale before taking the norm to avoid overflow and cancellation.
    const scale=Math.max(Math.abs(x),Math.abs(y));
    const t=Math.sqrt(scale)*Math.sqrt((Math.hypot(x/scale,y/scale)+Math.abs(x)/scale)/2);
    return x>=0 ? N.complex(t,y/(2*t)) : N.complex(Math.abs(y)/(2*t),y<0?-t:t);
}""",
    "magnitude": """z=>{
    const N=$numbers;
    N.requireNumber(z,'magnitude');
    if (N.isReal(z)) return N.op('<',z,0n)||Object.is(z,-0)?N.negate(z):z;
    if (N.exact(z)) return $root(N.op('+',N.op('*',z.r,z.r),N.op('*',z.i,z.i)));
    return Math.hypot(z.r,z.i);
}""",
    "logvalue": """z=>{
    const N=$numbers;
    N.requireNumber(z,'log');
    if (z===0n) throw RangeError('log: exact zero');
    if (N.isReal(z)) {
        const x=N.asInexact(z);
        let value=Math.log(Math.abs(x));
        if (N.exact(z) && !Number.isFinite(value)) {
            const logInt=n=>{
                const shift=Math.max(0,n.toString(2).length-53);
                return Math.log(Number(n>>BigInt(shift)))+shift*Math.LN2;
            };
            const n=z.n??z;
            value=logInt(n<0n?-n:n)-logInt(z.d??1n);
        }
        return $signbit(x)?N.complex(value,Math.PI):value;
    }
    const [x,y]=$parts(z,'log');
    return N.complex(Math.log(Math.hypot(x,y)),Math.atan2(y,x));
}""",
    "trig": """(z,op)=>{
    const [x,y]=$parts(z,op), C=$numbers.complex;
    if ($numbers.isReal(z)) return Math[op](x);
    if (op==='sin') return C(Math.sin(x)*Math.cosh(y),Math.cos(x)*Math.sinh(y));
    if (op==='cos') return C(Math.cos(x)*Math.cosh(y),-Math.sin(x)*Math.sinh(y));
    if (Math.abs(y)>350) return C(0,y<0?-1:1);
    const d=Math.cos(x)**2+Math.sinh(y)**2;
    return C(Math.sin(x)*Math.cos(x)/d,Math.sinh(y)*Math.cosh(y)/d);
}""",
    "inverse": """(z,op)=>{
    const [x,y]=$parts(z,op), real=$numbers.isReal(z);
    if (real && !(Math.abs(x)>1)) return Math[op](x);
    // Let a be the mean distance to +1 and -1. Subtracting 1 or |x|
    // directly from a loses the small component near either branch cut.
    // Rationalize both differences with hypot(u,v)-u = v*v/(hypot(u,v)+u).
    const u=Math.abs(x), v=Math.abs(y), neg=real?x>0:$signbit(y);
    let side,h;
    if (Math.max(u,v)>1e150) {
        side=v;
        h=Math.log(Math.hypot(u/2,v/2))+2*Math.LN2;
    } else {
        const p=Math.hypot(u+1,v), q=Math.hypot(u-1,v), a=(p+q)/2;
        const correction=v===0?0:Math.sqrt(v)*Math.sqrt(
            (v/(p+(u+1))+v/(q+Math.abs(u-1)))/2);
        side=(u>=1?correction:Math.sqrt(a-u))*Math.sqrt(a+u);
        const rise=(u<=1?correction:Math.sqrt(a-1))*Math.sqrt(a+1);
        h=Math.asinh(rise);
    }
    const imag=neg?-h:h;
    return op==='asin'?$numbers.complex(Math.atan2(x,side),imag)
                      :$numbers.complex(Math.atan2(side,x),-imag);
}""",
    "atan": """(z,base)=>{
    if (base!==undefined) return Math.atan2($asreal(z,'atan'),$asreal(base,'atan'));
    const [x,y]=$parts(z,'atan');
    if ($numbers.isReal(z)) return Math.atan(x);
    const b=Math.abs(y);
    if (x===0 && b===1) throw RangeError('atan: singularity');
    const r=Math.hypot(x,1-b);
    const imag=r<1e-150 ? (Math.log(Math.hypot(x,1+b))-Math.log(r))/2
                         : Math.log1p(4*(b/r)/r)/4;
    const angle=Math.abs(x)>1e150 ? Math.sign(x)*Math.PI/2 : Math.atan2(2*x,1-x*x-y*y)/2;
    return $numbers.complex(angle,$signbit(y)?-imag:imag);
}""",
}

PROCEDURES = {
    "sqrt": "$root",
    "magnitude": "$magnitude",
    "make-polar": "(r,t)=>$polar($asreal(r,'make-polar'),$asreal(t,'make-polar'))",
    "angle": "z=>{const [x,y]=$parts(z,'angle');return Math.atan2(y,x);}",
    "log": """(z,base)=>{
    const v=$logvalue(z);
    if (base===undefined) return v;
    const d=$logvalue(base);
    if (d===0) throw RangeError('log: base one');
    return $numbers.op('/',v,d);
}""",
    "exp": """z=>{
    const [x,y]=$parts(z,'exp');
    return $numbers.isReal(z)?Math.exp(x):$polar(Math.exp(x),y);
}""",
    **{op: f"z=>$trig(z,'{op}')" for op in ("sin", "cos", "tan")},
    **{op: f"z=>$inverse(z,'{op}')" for op in ("asin", "acos")},
    "atan": "$atan",
}

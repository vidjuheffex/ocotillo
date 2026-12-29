"""Numeric operations for the experimental JS target."""

NUMBERS = """(()=>{
    function ratio(n,d) {
        if (!d) throw RangeError('exact division by zero');
        if (d<0n) { n=-n; d=-d; }
        let a=n<0n?-n:n, b=d;
        while (b) [a,b]=[b,a%b];
        n/=a; d/=a;
        return d===1n ? n : {n,d,toString(){return n+'/'+d;}};
    }
    const parts=x=>typeof x==='bigint' ? [x,1n] : [x.n,x.d];
    const real=x=>x.r===undefined ? x : x.r;
    const imag=x=>x.i===undefined ? (typeof x==='number'?0:0n) : x.i;
    const exact=x=>x.r===undefined ? typeof x!=='number' : exact(x.r)&&exact(x.i);
    const float=x=>x.d===undefined ? Number(x) : Number(x.n)/Number(x.d);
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
        return {r,i,toString(){return String(r)+(float(i)<0?'':'+')+String(i)+'i';}};
    }
    function op(sign,x,y) {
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
        if (!both && x.d!==undefined) x=float(x);
        if (!both && y.d!==undefined) y=float(y);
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
    const number=x=>typeof x==='number'||typeof x==='bigint'||
        (x!=null && (typeof x.d==='bigint'||x.r!==undefined));
    function eqv(x,y) {
        if (Object.is(x,y)) return true;
        if (!number(x) || !number(y)) return false;
        if (x.r!==undefined && y.r!==undefined) return eqv(x.r,y.r)&&eqv(x.i,y.i);
        return x.d!==undefined && x.n===y.n && x.d===y.d;
    }
    const isReal=x=>number(x)&&imag(x)==0;
    const isRational=x=>isReal(x)&&(exact(x)||Number.isFinite(real(x)));
    return {ratio,complex,op,eqv,real,imag,exact,asExact,asInexact,number,isReal,isRational};
})()"""

NUMERIC = {
    "+": "(...xs)=>xs.reduce((a,b)=>$numbers.op('+',a,b),0n)",
    "*": "(...xs)=>xs.reduce((a,b)=>$numbers.op('*',a,b),1n)",
    "-": "(x,...xs)=>xs.length?xs.reduce((a,b)=>$numbers.op('-',a,b),x):$numbers.op('-',0n,x)",
    "/": "(x,...xs)=>xs.length?xs.reduce((a,b)=>$numbers.op('/',a,b),x):$numbers.op('/',1n,x)",
    "exact": "$numbers.asExact",
    "inexact": "$numbers.asInexact",
    "number?": "$numbers.number",
    "complex?": "$numbers.number",
    "real?": "$numbers.isReal",
    "rational?": "$numbers.isRational",
    "integer?": "x=>$numbers.isReal(x)&&(typeof x==='bigint'||Number.isInteger($numbers.real(x)))",
    "exact-integer?": "x=>typeof x==='bigint'",
    "zero?": "x=>$numbers.op('==',x,0n)",
    "exact?": "$numbers.exact",
    "inexact?": "x=>!$numbers.exact(x)",
    "real-part": "$numbers.real",
    "imag-part": "$numbers.imag",
    "make-rectangular": "$numbers.complex",
    "numerator": "x=>$numbers.exact(x)?(x.n??x):Number($numbers.asExact(x).n??x)",
    "denominator": "x=>$numbers.exact(x)?(x.d??1n):Number($numbers.asExact(x).d??1n)",
}

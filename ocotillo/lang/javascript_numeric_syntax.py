"""Demand-loaded Scheme number syntax. Keep in sync with runtime.numeric_syntax."""

RADIX = """(base,who)=>{
    if (typeof base!=='bigint'||base<2n||base>36n)
        throw RangeError(who+': expected an integer radix from 2 to 36');
    return Number(base);
}"""

FORMAT_NUMBER = """(value,radix=10n)=>{
    const base=$radix(radix,'number->string');
    $numbers.requireNumber(value,'number->string');
    function format(x) {
        if (typeof x==='bigint') return x.toString(base);
        if (x.d!==undefined) return format(x.n)+'/'+format(x.d);
        if (x.r!==undefined) {
            const imag=format(x.i);
            return format(x.r)+(/^[+-]/.test(imag)?'':'+')+imag+'i';
        }
        if (base!==10) throw RangeError('number->string: inexact numbers only support radix 10');
        if (Number.isNaN(x)) return '+nan.0';
        if (!Number.isFinite(x)) return x<0?'-inf.0':'+inf.0';
        if (Object.is(x,-0)) return '-0.0';
        // Match the Scheme writer's shortest round-trip spelling, including
        // its fixed/exponential cutovers and an explicit inexact mantissa.
        const a=Math.abs(x);
        if (a>=1e16||(a>0&&a<1e-4)) {
            const [m,e]=x.toExponential().split('e');
            return m+(m.includes('.')?'':'.0')+'e'+e[0]+e.slice(1).padStart(2,'0');
        }
        return String(x)+(Number.isInteger(x)?'.0':'');
    }
    return new $text(Array.from(format(value)));
}"""

PARSE_NUMBER = r"""(s,radix=10n)=>{
    let base=$radix(radix,'string->number'), prefixed=false, mode='';
    let text=$requiretext(s).join('').toLowerCase();
    while (text.startsWith('#')) {
        const p=text[1], b=({b:2,o:8,d:10,x:16})[p];
        if (b&&!prefixed) { base=b; prefixed=true; }
        else if ((p==='e'||p==='i')&&!mode) mode=p;
        else return false;
        text=text.slice(2);
    }
    // No parseInt/parseFloat: consume every digit and never round an
    // exact integer through binary64. false is distinct from either zero.
    function integer(t) {
        const start=Number(/^[+-]/.test(t));
        if (start>=t.length) return false;
        if (base===10) return /^[+-]?[0-9]+$/.test(t)?BigInt(t):false;
        let value=0n;
        for (let j=start;j<t.length;j++) {
            const d='0123456789abcdefghijklmnopqrstuvwxyz'.indexOf(t[j]);
            if (d<0||d>=base) return false;
            value=value*BigInt(base)+BigInt(d);
        }
        return t[0]==='-'?-value:value;
    }
    function real(t) {
        if (/^[+-](inf|nan)\.0$/.test(t))
            return mode==='e'?false:t[1]==='n'?NaN:t[0]==='-'?-Infinity:Infinity;
        const slash=t.indexOf('/');
        if (slash>=0) {
            const n=integer(t.slice(0,slash)), d=integer(t.slice(slash+1));
            if (n===false||!d||/^[+-]/.test(t.slice(slash+1))) return false;
            return $numbers.ratio(n,d);
        }
        const n=integer(t);
        if (n!==false||base!==10) return n;
        const parts=/^([+-]?)(\d+(?:\.\d*)?|\.\d+)(?:[esfdl]([+-]?\d+))?$/.exec(t);
        if (!parts) return false;
        if (mode!=='e') return Number(t.replace(/[sfdl]/,'e'));
        const [whole,fraction='']=parts[2].split('.');
        const coefficient=BigInt(parts[1]+whole+fraction);
        if (!coefficient) return 0n;
        const scale=fraction.length-Number(parts[3]||0);
        // Bound expansion of compact external input before allocating powers.
        if (Math.abs(scale)>1000000) return false;
        return scale>0?$numbers.ratio(coefficient,10n**BigInt(scale))
                      :coefficient*10n**BigInt(-scale);
    }
    function component(t) {
        const x=real(t);
        return x!==false&&mode==='i'?$numbers.asInexact(x):x;
    }
    const at=text.indexOf('@');
    if (at>=0) {
        const r=component(text.slice(0,at)), theta=component(text.slice(at+1));
        if (r===false||theta===false) return false;
        if (theta===0n) return r;
        const m=$numbers.asInexact(r), a=$numbers.asInexact(theta);
        if (!Number.isFinite(a)) return false;
        const z=$numbers.complex(m*Math.cos(a),m*Math.sin(a));
        if (mode!=='e') return z;
        return Number.isFinite(z.r)&&Number.isFinite(z.i)?$numbers.asExact(z):false;
    }
    if (!text.endsWith('i')) return component(text);
    if (base>18) {
        const scalar=component(text);
        if (scalar!==false) return scalar;
    }
    const body=text.slice(0,-1);
    let split=0;
    for (let j=1;j<body.length;j++) {
        if ('+-'.includes(body[j])&&!(base===10&&'esfdl'.includes(body[j-1]))) {
            split=j;
            break;
        }
    }
    let imag=body.slice(split);
    if (!/^[+-]/.test(imag)) return false;
    if (imag.length===1) imag+='1';
    const r=component(body.slice(0,split)||'0'), i=component(imag);
    return r===false||i===false?false:$numbers.complex(r,i);
}"""

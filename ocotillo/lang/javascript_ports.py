"""Independently linked R7RS memory ports for standalone ES modules."""

# Only a reference to a current-port parameter requires dynamic cells. A
# module using just explicit ports or unredirected I/O stays direct.
CURRENT = {
    "current-input-port": "input",
    "current-output-port": "output",
    "current-error-port": "error",
}

ARITY = {
    **dict.fromkeys(("open-output-string", "open-output-bytevector", "eof-object"), (0, 0)),
    **dict.fromkeys(("read-char", "peek-char", "char-ready?", "read-line", "read-u8",
                     "peek-u8", "u8-ready?", "newline", "flush-output-port"), (0, 1)),
    **dict.fromkeys(("read-string", "read-bytevector", "write-char", "write-u8"), (1, 2)),
    **dict.fromkeys(("read-bytevector!", "write-string", "write-bytevector"), (1, 4)),
    "call-with-port": (2, 2),
}

HELPERS = {
    "port": """class {
    constructor(input,binary,data=[]) {
        this.input=input;
        this.binary=binary;
        this.data=data;
        this.pos=0;
        this.open=true;
    }
}""",
    "checkport": """(p,input,binary,open=false)=>{
    if (!(p instanceof $port)) throw TypeError('expected a port');
    if (input!==undefined && p.input!==input)
        throw TypeError(input?'expected an input port':'expected an output port');
    if (binary!==undefined && p.binary!==binary)
        throw TypeError(binary?'expected a binary port':'expected a textual port');
    if (open && !p.open) throw TypeError('port is closed');
    return p;
}""",
    "eof": "Object.freeze({})",
    "defaultinput": "(()=>{let p; return ()=>p??=new $port(true,false);})()",
    "defaultoutput": "(()=>{let p; return ()=>p??=new $port(false,false);})()",
    # The converter is synchronous and private. Read the parameter on the
    # active path, without entering a new host invocation.
    "portparameter": """input=>$call($control.MAKE_PARAMETER,x=>x,new $port(input,false),
        (k,p)=>new $bounce(k,[$checkport(p,input)]))""",
    "readunit": """(p,binary,peek)=>{
    $checkport(p,true,binary,true);
    if (p.pos===p.data.length) return $eof;
    const x=p.data[p.pos];
    if (!peek) p.pos++;
    return binary?BigInt(x):x;
}""",
    "readline": r"""(p=$defaultinput())=>{
    const {data,pos}=$checkport(p,true,false,true);
    if (pos===data.length) return $eof;
    let i=pos;
    while (i<data.length && data[i]!=='\r' && data[i]!=='\n') i++;
    p.pos=i;
    if (i<data.length) p.pos+=data[i]==='\r' && data[i+1]==='\n'?2:1;
    return new $text(data.slice(pos,i));
}""",
    "readblock": """(p,binary,n,view=false)=>{
    const {pos,data}=$checkport(p,true,binary,true);
    if (typeof n!=='bigint'||n<0n) throw RangeError('expected a nonnegative exact count');
    if (n && pos===data.length) return $eof;
    p.pos=Math.min(pos+Number(n),data.length);
    return view?data.subarray(pos,p.pos):data.slice(pos,p.pos);
}""",
    "readinto": """(v,p=$defaultinput(),start=0n,end)=>{
    $requirebytes(v);
    if (end===undefined) end=BigInt(v.length);
    if (typeof start!=='bigint'||typeof end!=='bigint'||start<0n||end<start||end>v.length)
        throw RangeError('invalid bytevector range');
    const data=$readblock(p,true,end-start,true);
    if (data===$eof) return data;
    v.set(data,Number(start));
    return BigInt(data.length);
}""",
    "writeblock": """(p,binary,data,limits)=>{
    const out=$checkport(p,false,binary,true).data;
    for (const x of limits.length?$slice(data,...limits):data) out.push(x);
}""",
}

# Closing belongs to the normal return continuation. A jump or exception
# skips it. A resumed callback still closes the port and forwards its packet.
CALL_WITH_PORT_CPS = """(k,p,f)=>{
    $checkport(p);
    return new $bounce(f,[result=>{p.open=false; return new $bounce(k,[result]);},p]);
}"""

PROCEDURES = {
    **{name: f"$current{kind}" for name, kind in CURRENT.items()},
    "port?": "p=>p instanceof $port",
    "input-port?": "p=>p instanceof $port && p.input",
    "output-port?": "p=>p instanceof $port && !p.input",
    "textual-port?": "p=>p instanceof $port && !p.binary",
    "binary-port?": "p=>p instanceof $port && p.binary",
    "input-port-open?": "p=>p instanceof $port && p.input && p.open",
    "output-port-open?": "p=>p instanceof $port && !p.input && p.open",
    "close-port": "p=>{$checkport(p).open=false;}",
    "close-input-port": "p=>{$checkport(p,true).open=false;}",
    "close-output-port": "p=>{$checkport(p,false).open=false;}",
    "call-with-port": """(p,f)=>{
    const result=$call(f,$checkport(p));
    p.open=false;
    return result;
}""",
    "open-input-string": "s=>new $port(true,false,$requiretext(s).slice())",
    "open-output-string": "()=>new $port(false,false)",
    "get-output-string": "p=>new $text($checkport(p,false,false).data.slice())",
    "open-input-bytevector": "v=>new $port(true,true,$requirebytes(v).slice())",
    "open-output-bytevector": "()=>new $port(false,true)",
    "get-output-bytevector": "p=>new Uint8Array($checkport(p,false,true).data)",
    "eof-object": "()=>$eof",
    "eof-object?": "x=>x===$eof",
    "char-ready?": "(p=$defaultinput())=>{ $checkport(p,true,false,true); return true; }",
    "u8-ready?": "(p=$defaultinput())=>{ $checkport(p,true,true,true); return true; }",
    "read-char": "(p=$defaultinput())=>$readunit(p,false,false)",
    "peek-char": "(p=$defaultinput())=>$readunit(p,false,true)",
    "read-u8": "(p=$defaultinput())=>$readunit(p,true,false)",
    "peek-u8": "(p=$defaultinput())=>$readunit(p,true,true)",
    "read-line": "$readline",
    "read-string": """(n,p=$defaultinput())=>{
    const chars=$readblock(p,false,n);
    return chars===$eof?chars:new $text(chars);
}""",
    "read-bytevector": "(n,p=$defaultinput())=>$readblock(p,true,n)",
    "read-bytevector!": "$readinto",
    "write-char": """(c,p=$defaultoutput())=>{
    $charcode(c);
    $checkport(p,false,false,true).data.push(c);
}""",
    "newline": r"(p=$defaultoutput())=>{$checkport(p,false,false,true).data.push('\n');}",
    "write-u8": "(b,p=$defaultoutput())=>{$checkport(p,false,true,true).data.push($u8(b));}",
    "write-string": "(s,p=$defaultoutput(),...xs)=>$writeblock(p,false,$requiretext(s),xs)",
    "write-bytevector": "(v,p=$defaultoutput(),...xs)=>$writeblock(p,true,$requirebytes(v),xs)",
    "flush-output-port": "(p=$defaultoutput())=>{$checkport(p,false,undefined,true);}",
}

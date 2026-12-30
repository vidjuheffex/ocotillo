"""SRFI 180 for standalone modules. Only Fetch selects the async driver."""

OPERATIONS = {
    "json-generator": ("jsongenerator", 0, 1),
    "json-fold": ("jsonfold", 6, 7),
    "json-read": ("jsonread", 0, 1),
    "json-lines-read": ("jsonlines", 0, 1),
    "json-sequence-read": ("jsonsequence", 0, 1),
    "json-accumulator": ("jsonaccumulator", 1, 1),
    "json-write": ("jsonwrite", 1, 2),
}
PARAMETERS = {"json-number-of-character-limit": "chars", "json-nesting-depth-limit": "depth"}
PREDICATES = {
    "json-null?": "x=>x===Symbol.for('null')",
    "json-error?": "x=>x instanceof $jsonerror",
    "json-error-reason": """e=>{
    if (!(e instanceof $jsonerror)) throw TypeError('expected a JSON error');
    return e.message;
}""",
}
BINDINGS = (*OPERATIONS, *PARAMETERS, *PREDICATES)

HELPERS = {
    "jsonerror": "class extends $control.SchemeError { constructor(s){super(new $text([...s]));} }",
    "jsonlimiterror": "class extends $jsonerror {}",
    "jsonlimits": """(()=>{
    const limit=(k,x)=>{
        if (x!==Infinity && (typeof x!=='bigint'||x<0n)) throw TypeError('invalid JSON limit');
        return new $bounce(k,[x]);
    };
    const make=()=>$call($control.MAKE_PARAMETER,x=>x,Infinity,limit);
    return {chars:make(),depth:make()};
})()""",
    # Fetch bodies and framed JSON require exactly one complete value.
    # Parsing an entire object with JSON.parse would lose repeated keys and
    # round large integers. Delegate only the string escape rules to the host.
    "jsonparse": r"""(source,chars,depth)=>{
    let i=0;
    const error=()=>{throw new $jsonerror("invalid JSON at character "+i);};
    const ws=()=>{while (/[ \r\t\n]/.test(source[i]??"")) i++;};
    function string() {
        const pattern=/"(?:[^"\\\x00-\x1f]|\\(?:["\\/bfnrt]|u[0-9a-fA-F]{4}))*"/y;
        pattern.lastIndex=i;
        const match=pattern.exec(source);
        if (!match) error();
        i=pattern.lastIndex;
        const s=JSON.parse(match[0]);
        if ([...s].some(c=>c.length===1 && /[\ud800-\udfff]/.test(c))) error();
        return s;
    }
    function value(level) {
        ws();
        if (source[i]==='"') return new $text([...string()]);
        if (source[i]==="["||source[i]==="{") {
            if (depth!==Infinity && BigInt(level)>=depth) throw new $jsonlimiterror("JSON nesting depth limit");
            const object=source[i++]==="{", close=object ? "}" : "]", items=[];
            ws();
            if (source[i]===close) { i++; return object ? null : items; }
            while (true) {
                ws();
                if (object) {
                    const key=string(); ws();
                    if (source[i++]!==":") error();
                    items.push(new $pair(Symbol.for(key),value(level+1)));
                } else items.push(value(level+1));
                ws();
                if (source[i]===close) { i++; return object ? $list(items) : items; }
                if (source[i++]!==",") error();
            }
        }
        for (const [word,result] of [["true",true],["false",false],["null",Symbol.for("null")]])
            if (source.startsWith(word,i)) { i+=word.length; return result; }
        const pattern=/-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?/y;
        pattern.lastIndex=i;
        const match=pattern.exec(source);
        if (!match) error();
        i=pattern.lastIndex;
        if (!/[.eE]/.test(match[0])) return BigInt(match[0]);
        const n=Number(match[0]);
        if (!Number.isFinite(n)) error();
        return n;
    }
    let result;
    try { result=value(0); }
    catch (e) {
        if (e instanceof RangeError) throw new $jsonerror("JSON exceeds JavaScript parser depth");
        throw e;
    }
    if (chars!==Infinity && BigInt([...source.slice(0,i)].length)>chars)
        throw new $jsonlimiterror("JSON character limit");
    ws();
    if (i!==source.length) error();
    return result;
}""",
    "jsonfail": """(k,e)=>new $bounce($control.RAISE,[k,e instanceof $jsonerror?e:new $jsonerror(e)])""",
    "jsonbudget": """()=>[$call($jsonlimits.chars,x=>x),$call($jsonlimits.depth,x=>x)]""",
    # Keep numeric lookahead on the source, including between generators.
    # Read ports in a tight loop. A Scheme character source needs a bounce
    # per call so it can suspend or escape through the surrounding driver.
    "jsoninput": """(()=>{
    const pending=new WeakMap();
    return (source=$defaultinput())=>{
        const generator=typeof source==='function';
        if (!generator) $checkport(source,true,false,true);
        function unread(c) {
            if (generator) pending.set(source,c);
            else source.pos--;
        }
        function pump(k,feed) {
            function accept(c) {
                if (c!==$eof && (typeof c!=='string' || [...c].length!==1))
                    return $jsonfail(k,'expected a JSON character');
                try { return feed(c,unread); }
                catch (e) {
                    if (e instanceof $jsonerror) return $jsonfail(k,e);
                    throw e;
                }
            }
            if (!generator) {
                for (;;) {
                    const result=accept($readunit(source,false,false));
                    if (result) return result;
                }
            }
            function next() { return new $bounce(source,[c=>accept(c)||next()]); }
            if (pending.has(source)) {
                const c=pending.get(source);
                pending.delete(source);
                return accept(c)||next();
            }
            return next();
        }
        return pump;
    };
})()""",
    # One event per call, including container starts before their contents
    # have been requested. The cursor is mutable like the underlying port.
    "jsonevents": r"""source=>{
    const pump=$jsoninput(source), [chars,depth]=$jsonbudget();
    const stack=[], sym=Symbol.for;
    const numeric=c=>c!==$eof && /[0-9+eE.-]/.test(c);
    let count=0, state='value';
    return $checked(k=>{
        const out=x=>new $bounce(k,[x]);
        if (state==='done') return out($eof);
        let token='', kind='', escaped=false;
        function finish(v) {
            state=stack.length?'after':'done';
            return out(v);
        }
        return pump(k,(c,unread)=>{
            if (kind==='number' && !numeric(c)) {
                if (c!==$eof) unread(c);
                if (!/^-?(0|[1-9]\d*)(\.\d+)?([eE][+-]?\d+)?$/.test(token))
                    throw new $jsonerror('invalid JSON number');
                if (!/[.eE]/.test(token)) return finish(BigInt(token));
                if (!Number.isFinite(Number(token))) throw new $jsonerror('non-finite JSON number');
                return finish(Number(token));
            }
            if (c===$eof) {
                if (kind || stack.length) throw new $jsonerror('incomplete JSON');
                return finish($eof);
            }
            if (++count>chars) throw new $jsonlimiterror('JSON character limit');
            if (kind) {
                token+=c;
                if (kind==='number') return;
                if (kind==='string') {
                    if (escaped) { escaped=false; return; }
                    if (c==='\\') { escaped=true; return; }
                    if (c!=='"') return;
                    let value;
                    try { value=JSON.parse(token); }
                    catch { throw new $jsonerror('invalid JSON escape'); }
                    if (/[\ud800-\udfff]/u.test(value)) throw new $jsonerror('invalid JSON character');
                    const s=new $text([...value]);
                    if (state==='key') { state='colon'; return out(s); }
                    return finish(s);
                }
                if (!kind.startsWith(token)) throw new $jsonerror('invalid JSON literal');
                if (kind===token) return finish(kind==='null'?sym('null'):kind==='true');
                return;
            }
            if (/[ \t\r\n]/.test(c)) return;
            const close=stack.at(-1);
            if ((state==='after'||state==='first') && c===close) {
                stack.pop();
                return finish(sym(c===']'?'array-end':'object-end'));
            }
            if (state==='after') {
                if (c!==',') throw new $jsonerror('expected JSON comma or end');
                state=close==='}'?'key':'value';
                return;
            }
            if (state==='colon') {
                if (c!==':') throw new $jsonerror('expected JSON colon');
                state='value';
                return;
            }
            if (state==='first') state=close==='}'?'key':'value';
            if (state==='key' && c!=='"') throw new $jsonerror('expected a JSON key');
            if (c==='[' || c==='{') {
                if (stack.length>=depth) throw new $jsonlimiterror('JSON nesting depth limit');
                stack.push(c==='['?']':'}');
                state='first';
                return out(sym(c==='['?'array-start':'object-start'));
            }
            token=c;
            kind=c==='"'?'string':numeric(c)?'number':c==='t'?'true':c==='f'?'false':c==='n'?'null':'';
            if (!kind) throw new $jsonerror('expected a JSON value');
        });
    },0,0,1);
}""",
    "jsongenerator": "(k,source)=>new $bounce(k,[$jsonevents(source)])",
    "jsonfold": """(k,proc,arrayStart,arrayEnd,objectStart,objectEnd,seed,source)=>{
    const generate=$jsonevents(source), sym=Symbol.for;
    function visit(acc,parent) {
        return new $bounce(generate,[event=>{
            if (event===$eof) return new $bounce(k,[acc]);
            if (event===sym('array-start') || event===sym('object-start')) {
                const start=event===sym('array-start')?arrayStart:objectStart;
                return new $bounce(start,[x=>visit(x,{acc,parent}),acc]);
            }
            if (event===sym('array-end') || event===sym('object-end')) {
                const end=event===sym('array-end')?arrayEnd:objectEnd;
                return new $bounce(end,[v=>new $bounce(proc,[x=>visit(x,parent.parent),v,parent.acc]),acc]);
            }
            return new $bounce(proc,[x=>visit(x,parent),event,acc]);
        }]);
    }
    return visit(seed,null);
}""",
    "jsonread": """(k,source)=>{
    const send=(f,x)=>new $bounce(f,[x]);
    const collect=(target,x,items)=>send(target,items===$eof?x:new $pair(x,items));
    const start=target=>send(target,null);
    const array=(target,xs)=>send(target,$array(xs).reverse());
    function object(target,xs) {
        let result=null;
        for (;xs;xs=xs.cdr.cdr)
            result=new $pair(new $pair(Symbol.for(String(xs.cdr.car)),xs.car),result);
        return send(target,result);
    }
    return $jsonfold(k,collect,start,array,start,object,$eof,source);
}""",
    "jsonrecords": r"""(k,source,sequence)=>{
    const pump=$jsoninput(source), delimiter=sequence?'\x1e':'\n';
    let skip=sequence, done=false;
    function next(target) {
        const out=v=>new $bounce(target,[v]);
        if (done) return out($eof);
        const [chars,depth]=$jsonbudget();
        let buffer=[];
        return pump(target,c=>{
            if (c!==$eof && c!==delimiter) {
                if (!skip) {
                    if (buffer.length>=chars) throw new $jsonlimiterror('JSON character limit');
                    buffer.push(c);
                }
                return;
            }
            done=c===$eof;
            if (done && !buffer.length) return out($eof);
            if (skip) { skip=false; return; }
            const record=buffer.join('');
            buffer=[];
            try {
                const v=$jsonparse(record,chars,depth);
                // RFC 7464 scalars need a trailing whitespace delimiter.
                if (!sequence || /[}\]" \t\r\n]$/.test(record)) return out(v);
            } catch (e) {
                if (!sequence || !(e instanceof $jsonerror) || e instanceof $jsonlimiterror) throw e;
            }
            if (done) return out($eof);
        });
    }
    return new $bounce(k,[$checked(next,0,0,1)]);
}""",
    "jsonlines": "(k,source)=>$jsonrecords(k,source,false)",
    "jsonsequence": "(k,source)=>$jsonrecords(k,source,true)",
    "jsonoutput": """(destination=$defaultoutput())=>{
    if (typeof destination==='function')
        return (k,s)=>new $bounce(destination,[k,new $text([...s])]);
    $checkport(destination,false,false,true);
    return (k,s)=>{
        const data=$checkport(destination,false,false,true).data;
        for (const c of s) data.push(c);
        return new $bounce(k,[undefined]);
    };
}""",
    "jsonencode": r"""()=>{
    const stack=[], sym=Symbol.for;
    let started=false;
    function scalar(x) {
        if (x===sym('null')) return 'null';
        if (typeof x==='bigint' || typeof x==='boolean') return String(x);
        if (Number.isFinite(x)) {
            const s=Object.is(x,-0)?'-0':String(x);
            return /[.eE]/.test(s)?s:s+'.0';
        }
        if (x instanceof $text) {
            const s=String(x);
            if (!/[\ud800-\udfff]/u.test(s)) return JSON.stringify(s);
        }
        throw new $jsonerror('invalid JSON scalar');
    }
    return x=>{
        const frame=stack.at(-1);
        if (x===$eof) {
            if (!started || frame) throw new $jsonerror('incomplete JSON events');
            return '';
        }
        if (x===sym('array-end') || x===sym('object-end')) {
            if (!frame || frame.end!==x || (frame.object && frame.count%2))
                throw new $jsonerror('mismatched JSON end');
            stack.pop();
            return frame.object?'}':']';
        }
        let prefix='';
        if (frame) {
            if (frame.object && !(frame.count%2) && !(x instanceof $text))
                throw new $jsonerror('expected a JSON string key');
            prefix=frame.object && frame.count%2?':':frame.count?',':'';
        } else if (started) throw new $jsonerror('extra JSON value');
        const object=x===sym('object-start'), array=x===sym('array-start');
        const piece=object?'{':array?'[':scalar(x);
        if (frame) frame.count++;
        if (object || array) stack.push({object,count:0,end:sym(object?'object-end':'array-end')});
        started=true;
        return prefix+piece;
    };
}""",
    "jsonaccumulator": """(k,destination)=>{
    const emit=$jsonoutput(destination), encode=$jsonencode();
    function accept(target,x) {
        try {
            const s=encode(x);
            return s?emit(target,s):new $bounce(target,[undefined]);
        } catch (e) {
            if (e instanceof $jsonerror) return $jsonfail(target,e);
            throw e;
        }
    }
    return new $bounce(k,[$checked(accept,1,1,1)]);
}""",
    # Validate and snapshot the pieces before invoking a user accumulator.
    # An active ancestor is a cycle. Reusing a completed subtree is fine.
    "jsonpieces": """value=>{
    const encode=$jsonencode(), active=new Set(), pieces=[], sym=Symbol.for;
    const todo=[{value}];
    while (todo.length) {
        const {value:x,end}=todo.pop();
        if (end) {
            active.delete(x);
            pieces.push(encode(end));
            continue;
        }
        const array=Array.isArray(x);
        if (!array && x!==null && !(x instanceof $pair)) {
            if (x===$eof || (typeof x==='symbol' && x!==sym('null')))
                throw new $jsonerror('invalid JSON value');
            pieces.push(encode(x));
            continue;
        }
        if (active.has(x)) throw new $jsonerror('circular JSON value');
        active.add(x);
        pieces.push(encode(sym(array?'array-start':'object-start')));
        todo.push({value:x,end:sym(array?'array-end':'object-end')});
        if (array) {
            for (let i=x.length-1;i>=0;i--) todo.push({value:x[i]});
        } else {
            const entries=[], seen=new Set();
            for (let p=x;p!==null;p=p.cdr) {
                if (!(p instanceof $pair) || seen.has(p) || !(p.car instanceof $pair)
                    || typeof p.car.car!=='symbol' || Symbol.keyFor(p.car.car)===undefined)
                    throw new $jsonerror('expected a proper JSON alist with symbol keys');
                seen.add(p);
                entries.push(p.car);
            }
            for (const pair of entries.reverse())
                todo.push({value:pair.cdr},{value:new $text([...Symbol.keyFor(pair.car)])});
        }
    }
    return pieces;
}""",
    "jsonwrite": """(k,value,destination)=>{
    const emit=$jsonoutput(destination);
    let pieces;
    try { pieces=$jsonpieces(value); }
    catch (e) {
        if (e instanceof $jsonerror) return $jsonfail(k,e);
        throw e;
    }
    function send(i) {
        return i===pieces.length?new $bounce(k,[undefined]):emit(()=>send(i+1),pieces[i]);
    }
    return send(0);
}""",
}

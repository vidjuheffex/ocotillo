"""JavaScript representation of shared CPS results and dynamic extents.

One active path per generated program. Continuations retain immutable paths,
including shared mutable cells, and never depend on the JS call stack.
"""

_CONTROL_HEAD = r"""(() => {
    const send = (fn,...args) => new $bounce(fn,args);
    class Values { constructor(items) { this.items=items; } }
    const packet = xs => xs.length===1 ? xs[0] : new Values(xs);
    const receive = (consumer,k) => x =>
        send(consumer,k,...(x instanceof Values ? x.items : [x]));

"""

_CONTROL_SYNC_DRIVER = r"""    // One driver per library initialization and one for the main program.
    // Capturing in an exported procedure uses its caller's current driver.
    let boundary;
    function run(entry,done,kind="library initialization") {
        boundary={kind};
        let step=send(entry,done);
        while (step instanceof $bounce) {
            try {
                step=step.f(...step.args);
            } catch (error) {
                // Scheme operand and call failures use the current handler.
                // Other host errors and uncaught Scheme objects escape once.
                if (!(error instanceof TypeError || error instanceof RangeError)) throw error;
                step=signal(new SchemeError(new $text([...error.message])));
            }
        }
        return step;
    }
    let active=null;
    // A host call owns a fresh driver. No saved continuation may restore
    // an earlier host invocation, and failed calls must not leak dynamic state.
    function invoke(fn,...args) {
        const previous=active, owner=boundary;
        active=null;
        try {
            return run(k=>send(fn,k,...args), x=>x, "JavaScript invocation");
        } finally {
            active=previous;
            boundary=owner;
        }
    }
"""

_CONTROL_ASYNC_DRIVER = r"""    // A suspension is a scheduler transfer, not a dynamic-wind exit.
    // Each logical invocation has its own owner and active path. Only a
    // segment of one invocation runs at a time, including nested host calls.
    let boundary, active=null;
    class Suspension {
        constructor(wait,resume) { this.wait=wait; this.resume=resume; }
    }
    function run(entry,done,kind="library initialization",initial=null) {
        const owner={kind};
        let path=initial;
        function drive(step) {
            const previous=active, previousOwner=boundary;
            active=path; boundary=owner;
            try {
                while (step instanceof $bounce) {
                    try {
                        step=step.f(...step.args);
                    } catch (error) {
                        if (!(error instanceof TypeError || error instanceof RangeError)) throw error;
                        step=signal(new SchemeError(new $text([...error.message])));
                    }
                }
                if (step instanceof Suspension) {
                    const suspended=step;
                    return suspended.wait.then(
                        value=>drive(send(suspended.resume,value)),
                        error=>drive(send(signal,error)));
                }
                return step;
            } finally {
                path=active;
                active=previous; boundary=previousOwner;
            }
        }
        return drive(send(entry,done));
    }
    function invoke(fn,...args) {
        return run(k=>send(fn,k,...args),x=>x,"JavaScript invocation");
    }
    function snapshot() {
        const cells=new Map();
        for (let node=active; node; node=node.parent) {
            if (node.cells) for (const [parameter,cell] of node.cells) {
                if (!cells.has(parameter)) cells.set(parameter,{value:cell.value});
            }
        }
        return cells;
    }
    function task(fn,cells) {
        const initial=extend(null,{cells});
        return run(k=>send(fn,k),x=>x,"JavaScript future invocation",initial);
    }
"""

_CONTROL_BODY = r"""    const extend = (parent,fields) => ({
        parent, depth:(parent?.depth ?? 0)+1, handler:parent?.handler, ...fields
    });

    // Exit to the common ancestor, then enter outermost first. A hook can
    // capture its own return point, so no callback consumes the entries array.
    function transfer(destination,step) {
        if (active===destination) return step;
        const entries=[];
        let common=active;
        while (common!==destination) {
            if (!common || (destination && common.depth<destination.depth)) {
                entries.push(destination);
                destination=destination.parent;
            } else common=common.parent;
        }
        function exit() {
            while (active!==common) {
                const node=active;
                active=node.parent;
                if (node.after) return send(node.after,exit);
            }
            return enter(entries.length);
        }
        function enter(count) {
            while (count) {
                const node=entries[--count];
                if (node.before) return send(node.before,()=>{
                    active=node;
                    return enter(count);
                });
                active=node;
            }
            return step;
        }
        return exit();
    }
    function scope(k,thunk,fields) {
        const parent=active;
        const leave=x=>transfer(parent,send(k,x));
        return transfer(extend(parent,fields),send(thunk,leave));
    }
    function capture(k,receiver) {
        const saved=active, owner=boundary;
        function resume(_, ...xs) {
            if (owner!==boundary) throw Error("continuation crossed " + owner.kind);
            return transfer(saved,send(k,packet(xs)));
        }
        return send(receiver,k,resume);
    }

    const parameters=new WeakMap();
    function makeParameter(k,value,converter) {
        function create(initial) {
            const base={value:initial};
            function parameter(target,...args) {
                $arity(args.length,0,1);
                let cell=base;
                for (let node=active; node; node=node.parent) {
                    if (node.cells?.has(parameter)) {
                        cell=node.cells.get(parameter);
                        break;
                    }
                }
                if (!args.length) return send(target,cell.value);
                function assign(x) { cell.value=x; return send(target,undefined); }
                return converter ? send(converter,assign,args[0]) : assign(args[0]);
            }
            parameters.set(parameter,converter);
            return send(k,parameter);
        }
        return converter ? send(converter,create,value) : create(value);
    }
    function parameterize(k,thunk,...bindings) {
        function convert(i,done) {
            while (i<bindings.length) {
                const [p,value]=bindings[i];
                if (!parameters.has(p)) throw TypeError("expected parameter");
                const converter=parameters.get(p);
                if (converter) return send(converter,x=>convert(i+1,[...done,[p,x]]),value);
                done=[...done,[p,value]];
                i++;
            }
            const cells=new Map(done.map(([p,value])=>[p,{value}]));
            return scope(k,thunk,{cells});
        }
        return convert(0,[]);
    }

    const noMatch=Symbol();
    class SchemeError {
        constructor(message,...xs) { this.message=message; this.irritants=$list(xs); }
    }
    function handle(k,proc,thunk,guard=false) {
        const handler={proc,parent:active,previous:active?.handler,guard,target:k};
        return scope(k,thunk,{handler});
    }
    function signal(obj,k) {
        const original=active, handler=original?.handler;
        if (!handler) return transfer(null,send(()=>{throw obj;}));
        const masked=extend(original,{handler:handler.previous});
        function returned(x) {
            if (k) return transfer(original,send(k,x));
            const msg=new $text([..."exception handler returned from non-continuable raise"]);
            return send(signal,new SchemeError(msg,obj));
        }
        if (handler.guard) {
            const checked=x=>x===noMatch
                ? transfer(masked,send(signal,obj,returned))
                : send(handler.target,x);
            return transfer(handler.parent,send(handler.proc,checked,obj));
        }
        active=masked;
        return send(handler.proc,returned,obj);
    }
    const controls={
        run, CALL_CC:capture, receive, SchemeError,
        CALL_WITH_VALUES:(k,producer,consumer)=>send(producer,receive(consumer,k)),
        packet,
        VALUES:(k,...xs)=>send(k,packet(xs)),
        VALUES_LIST:(k,producer,min,rest)=>send(producer,result=>{
            const xs=result instanceof Values ? result.items : [result];
            if (xs.length<min || (!rest && xs.length!==Number(min)))
                throw TypeError("wrong number of results for define-values");
            return send(k,xs);
        }),
        SLICE:(k,start)=>send(k,{start:Number(start)}),
        GETITEM:(k,xs,i)=>send(k,typeof i==="object" ? xs.slice(i.start) : xs[i]),
        TO_LIST:(k,xs)=>send(k,$list(xs)),
        CONS:(k,a,d)=>send(k,new $pair(a,d)),
        APPEND:(k,xs,rest)=>send(k,$list($array(xs),rest)),
        LIST_TO_VECTOR:(k,xs)=>send(k,$array(xs)),
        CASE_LAMBDA:(k,arities,...clauses)=>send(k,(target,...xs)=>{
            const i=arities.findIndex(([n,rest])=>rest ? xs.length>=n : xs.length===Number(n));
            if (i<0) throw TypeError("no matching case-lambda clause");
            return send(clauses[i],target,...xs);
        }),
        DYNAMIC_WIND:(k,before,thunk,after)=>scope(k,thunk,{before,after}),
        MAKE_PARAMETER:makeParameter,
        BINDING:(k,p,x)=>send(k,[p,x]),
        PARAMETERIZE:parameterize,
        WITH_HANDLER:handle,
        GUARD:(k,proc,thunk)=>handle(k,proc,thunk,true),
        GUARD_NO_MATCH:noMatch,
        RAISE:(_,obj)=>signal(obj),
        RAISE_CONTINUABLE:(k,obj)=>signal(obj,k),
        ERROR:(_,message,...xs)=>signal(new SchemeError(message,...xs))
    };
    for (const [name,min,max=min] of [
        ["CALL_CC",1], ["CALL_WITH_VALUES",2], ["DYNAMIC_WIND",3],
        ["MAKE_PARAMETER",1,2], ["WITH_HANDLER",2], ["RAISE",1],
        ["RAISE_CONTINUABLE",1], ["ERROR",1,Infinity]
    ]) controls[name]=$checked(controls[name],min,max,1);
"""

_CONTROL_TAIL = r"""    controls.invoke=invoke;
    return controls;
})()"""

_CONTROL_ASYNC_TAIL = r"""    controls.snapshot=snapshot;
    controls.task=task;
    controls.suspend=(wait,resume)=>new Suspension(wait,resume);
    controls.single=value=>{
        if (value instanceof Values) throw TypeError("expected one Scheme value");
        return value;
    };
"""

CONTROL = _CONTROL_HEAD + _CONTROL_SYNC_DRIVER + _CONTROL_BODY + _CONTROL_TAIL
ASYNC_CONTROL = (_CONTROL_HEAD + _CONTROL_ASYNC_DRIVER + _CONTROL_BODY
                 + _CONTROL_ASYNC_TAIL + _CONTROL_TAIL)

# These helpers are emitted only for programs using the corresponding syntax.
LAZY = r"""(() => {
    const send=(fn,...args)=>new $bounce(fn,args);
    class Cell {
        constructor(value,ready=false) { this.value=value; this.ready=ready; }
        root() {
            let p=this;
            while (p.parent) {
                if (p.parent.parent) p.parent=p.parent.parent;
                p=p.parent;
            }
            return p;
        }
    }
    function force(k,p) {
        if (!(p instanceof Cell)) return send(k,p);
        const node=p.root();
        if (node.ready) return send(k,node.value);
        return send(node.value,result=>{
            const a=node.root();
            if (!a.ready) {
                if (!(result instanceof Cell)) throw TypeError("expected promise");
                const b=result.root();
                if (a!==b) {
                    a.value=b.value; a.ready=b.ready;
                    b.parent=a; b.value=undefined;
                }
            }
            return send(force,k,a);
        });
    }
    return {
        PROMISE:(k,x,ready)=>send(k,new Cell(x,ready)),
        FORCE:$checked(force,1,1,1),
        PROMISE_Q:$checked((k,x)=>send(k,x instanceof Cell),1,1,1),
        MAKE_PROMISE:$checked((k,x)=>send(k,x instanceof Cell ? x : new Cell(x,true)),1,1,1)
    };
})()"""

RECORDS = r"""(() => {
    const send=(fn,...args)=>new $bounce(fn,args);
    class Record {
        constructor(type) { this.type=type; this.fields=new Map(); }
    }
    function field(type,key) {
        if (!type.has(key)) throw TypeError("unknown field");
        return obj=>{
            if (!(obj instanceof Record && obj.type===type)) throw TypeError("wrong record type");
            return obj.fields;
        };
    }
    return {
        MAKE_RECORD_TYPE:(k,name,fields)=>{
            const keys=$array(fields), type=new Set(keys);
            if (type.size!==keys.length) throw TypeError("duplicate record field");
            return send(k,type);
        },
        RECORD_CONSTRUCTOR:(k,type,name,fields)=>{
            const keys=$array(fields);
            keys.forEach(key=>field(type,key));
            return send(k,$checked((target,...xs)=>{
                const obj=new Record(type);
                keys.forEach((key,i)=>obj.fields.set(key,xs[i]));
                return send(target,obj);
            },keys.length,keys.length,1));
        },
        RECORD_PREDICATE:(k,type)=>send(k,$checked((t,x)=>
            send(t,x instanceof Record && x.type===type),1,1,1)),
        RECORD_ACCESSOR:(k,type,name,key)=>{
            const read=field(type,key);
            return send(k,$checked((t,x)=>send(t,read(x).get(key)),1,1,1));
        },
        RECORD_MODIFIER:(k,type,name,key)=>{
            const read=field(type,key);
            return send(k,$checked((t,x,v)=>{read(x).set(key,v);return send(t,false);},2,2,1));
        }
    };
})()"""

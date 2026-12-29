"""JavaScript representation of shared CPS results and dynamic extents.

One active path per generated program. Continuations retain immutable paths,
including shared mutable cells, and never depend on the JS call stack.
"""

CONTROL = r"""(() => {
    const send = (fn,...args) => new $bounce(fn,args);
    class Values { constructor(items) { this.items=items; } }
    const packet = xs => xs.length===1 ? xs[0] : new Values(xs);
    const receive = (consumer,k) => x =>
        send(consumer,k,...(x instanceof Values ? x.items : [x]));

    // One driver per library initialization and one for the main program.
    // Capturing in an exported procedure uses its caller's current driver.
    let boundary;
    function run(entry,done) {
        boundary={};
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
    const extend = (parent,fields) => ({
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
            if (owner!==boundary) throw Error("continuation crossed library initialization");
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
        VALUES:(k,...xs)=>send(k,packet(xs)),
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
    return controls;
})()"""

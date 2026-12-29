"""Cooperative SRFI 290 futures on the standalone JavaScript event loop."""

# Public aliases map to the same runtime procedure, not wrappers.
FUTURE_PROCEDURES = {
    "make-eager-future": "make-eager-future",
    "spawn": "make-eager-future",
    "make-lazy-future": "make-lazy-future",
    "touch": "touch",
    "await": "touch",
    "await-all": "await-all",
    "future?": "future?",
    "future-ready?": "future-ready?",
    "future-on-ready!": "future-on-ready!",
}

FUTURE_OPERATIONS = {
    "make-eager-future": ("eager", 1, 1),
    "make-lazy-future": ("lazy", 1, 1),
    "touch": ("touch", 1, 3),
    "await-all": ("all", 1, 1),
    "future?": ("isFuture", 1, 1),
    "future-ready?": ("ready", 1, 1),
    "future-on-ready!": ("observe", 2, 2),
    "promise->future": ("fromPromise", 1, 1),
    "future->promise": ("toPromise", 1, 1),
}

PROMISE_BRIDGES = ("promise->future", "future->promise")

# Outcomes are private packets. A failed future never produces an unhandled
# rejected native Promise merely because no Scheme task has touched it yet.
FUTURES = r"""(() => {
    const send=(fn,...args)=>new $bounce(fn,args);
    const ok=value=>({ok:true,value});
    const fail=value=>({ok:false,value});
    const error=message=>new $control.SchemeError(new $text([...message]));
    // The control driver intentionally throws a host Error at a forbidden
    // continuation boundary. A future publishes that as a Scheme error, not
    // an unwrapped host object. Ordinary Scheme raised values are unchanged.
    const taskFailure=value=>fail(value instanceof Error ? error(value.message) : value);
    const requirement=(fn,message)=>{
        if (typeof fn!=="function") throw TypeError(message);
    };
    class Future {
        constructor(thunk=null,cells=null) {
            this.thunk=thunk;
            this.cells=cells;
            this.started=false;
            this.outcome=null;
            this.observers=new Set();
            this.wait=new Promise(resolve=>{this.resolve=resolve;});
        }
        publish(outcome) {
            if (this.outcome!==null) return;
            this.outcome=outcome;
            this.resolve(outcome);
            for (const observer of this.observers) queueMicrotask(observer);
            this.observers.clear();
        }
        start() {
            if (this.started) return;
            this.started=true;
            const thunk=this.thunk, cells=this.cells;
            this.thunk=null; this.cells=null;
            queueMicrotask(()=>{
                try {
                    const value=$control.task(thunk,cells);
                    if (value instanceof Promise)
                        value.then(x=>this.publish(ok(x)),e=>this.publish(taskFailure(e)));
                    else this.publish(ok(value));
                } catch (e) { this.publish(taskFailure(e)); }
            });
        }
    }
    function requireFuture(value) {
        if (!(value instanceof Future)) throw TypeError("expected a Scheme future");
        return value;
    }
    function create(k,thunk,eager) {
        requirement(thunk,"expected a future thunk");
        const f=new Future(thunk,$control.snapshot());
        if (eager) f.start();
        return send(k,f);
    }
    const timedOut=Symbol(), noTimeoutThunk=Symbol();
    function timeout(value) {
        if (value===false) return false;
        // Scheme numeric values only; an arbitrary JS object or boolean is
        // not a duration. The browser timer has a finite representable range.
        if (!$numbers.isReal(value)) throw TypeError("invalid future timeout");
        const seconds=Number($numbers.asInexact($numbers.real(value)));
        if (!Number.isFinite(seconds)||seconds<0) throw TypeError("invalid future timeout");
        if (seconds*1000>2147483647)
            throw RangeError("future timeout exceeds JavaScript timer range");
        return seconds;
    }
    function touch(k,value,limit=false,onTimeout=noTimeoutThunk) {
        const f=requireFuture(value), seconds=timeout(limit);
        if (onTimeout!==noTimeoutThunk) requirement(onTimeout,"expected a timeout thunk");
        const expired=()=>onTimeout===noTimeoutThunk
            ? send($control.RAISE,k,error("future wait timed out"))
            : send(onTimeout,k);
        function finish(outcome) {
            if (outcome===timedOut) return expired();
            return outcome.ok ? send(k,outcome.value) : send($control.RAISE,k,outcome.value);
        }
        f.start();
        if (f.outcome!==null) return finish(f.outcome);
        if (seconds===0) return expired();
        let pending=f.wait;
        if (seconds!==false) {
            pending=new Promise(resolve=>{
                const observer=()=>{
                    clearTimeout(timer);
                    resolve(f.outcome);
                };
                const timer=setTimeout(()=>{
                    f.observers.delete(observer);
                    resolve(timedOut);
                },seconds*1000);
                f.observers.add(observer);
            });
        }
        return $control.suspend(pending,finish);
    }
    function all(k,tasks) {
        const futures=$array(tasks).map(requireFuture);
        for (const f of futures) f.start();
        function next(i,results) {
            if (i===futures.length) return send(k,$list($array(results).reverse()));
            return send(touch,value=>next(i+1,new $pair($control.single(value),results)),futures[i]);
        }
        return next(0,null);
    }
    function observe(k,value,proc) {
        const f=requireFuture(value);
        requirement(proc,"future-on-ready! expects a procedure");
        let cancelled=false;
        const observer=()=>{
            if (cancelled) return;
            cancelled=true;
            try {
                const result=$control.invoke(proc,f);
                if (result instanceof Promise) result.catch(()=>{});
            } catch {}
        };
        if (f.outcome!==null) queueMicrotask(observer);
        else f.observers.add(observer);
        return send(k,$checked(target=>{
            cancelled=true; f.observers.delete(observer);
            return send(target,undefined);
        },0,0,1));
    }
    return {
        Future, requireFuture, ok, fail,
        eager:(k,thunk)=>create(k,thunk,true),
        lazy:(k,thunk)=>create(k,thunk,false),
        touch, all, observe,
        isFuture:(k,x)=>send(k,x instanceof Future),
        ready:(k,x)=>send(k,requireFuture(x).outcome!==null)
    };
})()"""

# Only programs that use the explicit native Promise adapters emit these
# helpers. Ordinary Scheme futures need no JavaScript FFI.
PROMISES = r"""(() => {
    const send=(fn,...args)=>new $bounce(fn,args);
    function fromPromise(k,value) {
        if (!$ffi.isForeign(value))
            throw TypeError("promise->future expects a native Promise or thenable");
        const raw=$ffi.unwrap(value);
        if (raw===null || (typeof raw!=="object" && typeof raw!=="function"))
            throw TypeError("promise->future expects a native Promise or thenable");
        let then;
        try { then=raw.then; }
        catch (cause) {
            throw TypeError("JavaScript Promise then access: "+String(cause?.message ?? cause),{cause});
        }
        if (typeof then!=="function")
            throw TypeError("promise->future expects a native Promise or thenable");
        const f=new $futures.Future();
        f.started=true;
        // Assimilate thenables once, including those from a different realm.
        // Invoke the captured then method asynchronously as Promise.resolve does.
        new Promise((resolve,reject)=>queueMicrotask(()=>{
            try { Reflect.apply(then,raw,[resolve,reject]); }
            catch (e) { reject(e); }
        })).then(
            x=>f.publish($futures.ok($ffi.fromHost(x))),
            e=>f.publish($futures.fail($ffi.fromHost(e))));
        return send(k,f);
    }
    function toPromise(k,value) {
        const f=$futures.requireFuture(value);
        f.start();
        const promise=f.wait.then(outcome=>{
            if (!outcome.ok)
                throw ($ffi.isForeign(outcome.value) ? $ffi.unwrap(outcome.value) : outcome.value);
            const x=$control.single(outcome.value);
            return x===undefined ? undefined : $ffi.toHost(x);
        });
        return send(k,$ffi.wrap(promise));
    }
    return {fromPromise,toPromise};
})()"""

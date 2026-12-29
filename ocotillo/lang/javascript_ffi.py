"""Target-only JavaScript interoperation, independent of the Scheme expander.

Foreign values never masquerade as Scheme strings, numbers, vectors or procedures.
The direct and CPS emitters share the operations; only callback entry differs.
"""

# Scheme name -> (runtime operation, minimum arity, maximum arity).
FFI_PROCEDURES = {
    "js-global": ("global", 1, 1),
    "js-ref": ("ref", 2, 2),
    "js-set!": ("set", 3, 3),
    "js-call": ("call", 1, None),
    "js-invoke": ("invoke", 2, None),
    "js-new": ("construct", 1, None),
    "js-callback": ("callback", 1, 1),
    "js-value?": ("isForeign", 1, 1),
    "js-null": ("nullValue", 0, 0),
    "js-undefined": ("undefinedValue", 0, 0),
    "js-null?": ("isNull", 1, 1),
    "js-undefined?": ("isUndefined", 1, 1),
    "js-eq?": ("equal", 2, 2),
    "scheme->js": ("fromScheme", 1, 1),
    "scheme->js-number": ("fromNumber", 1, 1),
    "js->scheme": ("toScheme", 1, 1),
    "vector->js-array": ("fromVector", 1, 1),
    "js-array->vector": ("toVector", 1, 1),
}

# Separate the callback driver from the operations. Importing an unused binding
# does not emit the FFI, and direct code does not pull in the CPS runtime.
FFI = r"""(() => {
    const values = new WeakMap(), objects = new WeakMap();
    class Foreign {
        [Symbol.toPrimitive]() {
            throw TypeError("opaque JavaScript value; use js->scheme");
        }
    }
    const isForeign = x => typeof x === "object" && x !== null && values.has(x);
    function wrap(value) {
        const object = value !== null && (typeof value === "object" || typeof value === "function");
        if (object && objects.has(value)) return objects.get(value);
        const foreign = Object.freeze(new Foreign());
        values.set(foreign, value);
        if (object) objects.set(value, foreign);
        return foreign;
    }
    function unwrap(value) {
        if (!isForeign(value)) throw TypeError("expected a JavaScript value; use scheme->js");
        return values.get(value);
    }
    function key(value) {
        if (!(value instanceof $text)) throw TypeError("expected a Scheme string property name");
        return value.toString();
    }
    function native(operation, fn) {
        try { return fn(); }
        catch (cause) {
            throw TypeError("JavaScript " + operation + ": " + String(cause?.message ?? cause),
                            {cause});
        }
    }
    const host = (operation, fn) => wrap(native(operation, fn));
    function target(value) {
        const obj = unwrap(value);
        if (obj === null || obj === undefined) throw TypeError("JavaScript property access on null or undefined");
        return obj;
    }
    function fromScheme(value) {
        if (value instanceof $text) return wrap(value.toString());
        if (["boolean", "number", "bigint", "string"].includes(typeof value)) return wrap(value);
        throw TypeError("scheme->js requires a boolean, string, character, integer or inexact real");
    }
    function fromNumber(value) {
        if (typeof value === "number") return wrap(value);
        if (typeof value === "bigint" && Number.isSafeInteger(Number(value))) return wrap(Number(value));
        throw TypeError("scheme->js-number requires an inexact real or a safe exact integer");
    }
    function toScheme(value) {
        const raw = unwrap(value);
        if (typeof raw === "string") return new $text([...raw]);
        if (["boolean", "number", "bigint"].includes(typeof raw)) return raw;
        throw TypeError("js->scheme requires a JavaScript string, boolean, Number or BigInt");
    }
    function assertOperands(args) {
        if (args.some(isForeign)) throw TypeError("opaque JavaScript value; use js->scheme");
    }
    return {
        wrap, unwrap, isForeign, assertOperands,
        global: name => {
            const k = key(name);
            return host("global", () => {
                if (!Reflect.has(globalThis, k)) throw ReferenceError("unknown global: " + k);
                return Reflect.get(globalThis, k);
            });
        },
        ref: (value, name) => {
            const obj = target(value), k = key(name);
            return host("property read", () => Reflect.get(Object(obj), k, obj));
        },
        set: (value, name, item) => {
            const obj = target(value), k = key(name), raw = unwrap(item);
            return host("property write", () => {
                if (!Reflect.set(obj, k, raw)) throw TypeError("property is not writable: " + k);
                return undefined;
            });
        },
        call: (fn, ...args) => {
            const raw = unwrap(fn), items = args.map(unwrap);
            return host("call", () => Reflect.apply(raw, undefined, items));
        },
        invoke: (value, name, ...args) => {
            const obj = target(value), k = key(name), items = args.map(unwrap);
            return host("method call", () => Reflect.apply(Reflect.get(Object(obj), k, obj), obj, items));
        },
        construct: (ctor, ...args) => {
            const raw = unwrap(ctor), items = args.map(unwrap);
            return host("construction", () => Reflect.construct(raw, items));
        },
        nullValue: () => wrap(null),
        undefinedValue: () => wrap(undefined),
        isNull: x => isForeign(x) && unwrap(x) === null,
        isUndefined: x => isForeign(x) && unwrap(x) === undefined,
        equal: (a,b) => Object.is(unwrap(a), unwrap(b)),
        fromScheme, fromNumber, toScheme,
        fromVector: xs => {
            if (!Array.isArray(xs)) throw TypeError("vector->js-array requires a Scheme vector");
            return wrap(xs.map(unwrap));
        },
        toVector: x => {
            const raw = unwrap(x);
            return native("array conversion", () => {
                if (!Array.isArray(raw)) throw TypeError("js-array->vector requires a JavaScript array");
                return Array.from(raw, wrap);
            });
        }
    };
})()"""

CALLBACK = r"""(driver => {
    const callbacks = new WeakMap();
    return fn => {
        if (typeof fn !== "function") throw TypeError("js-callback requires a Scheme procedure");
        if (!callbacks.has(fn)) {
            callbacks.set(fn, $ffi.wrap((...args) => $ffi.unwrap(driver(fn, ...args.map($ffi.wrap)))));
        }
        return callbacks.get(fn);
    };
})"""

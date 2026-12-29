"""Target-only JavaScript interoperation, independent of the Scheme expander.

Scalars cross the host boundary automatically; foreign objects remain opaque.
The direct and CPS emitters share the operations; only callback entry differs.
"""

# Scheme name -> (runtime operation, minimum arity, maximum arity).
FFI_PROCEDURES = {
    "attribute-ref": ("ref", 2, 2),
    "attribute-ref/default": ("refDefault", 3, 3),
    "attribute-set!": ("set", 3, 3),
    "attribute-exists?": ("exists", 2, 2),
    "attribute-delete!": ("delete", 2, 2),
    "method-ref": ("method", 2, 2),
    "call-method": ("invoke", 2, None),
    "make-object": ("construct", 1, None),
    "item-ref": ("itemRef", 2, 2),
    "item-set!": ("itemSet", 3, 3),
    "item-delete!": ("itemDelete", 2, 2),
    "js-global": ("global", 1, 1),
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
FFI = r"""(driver => {
    const values = new WeakMap(), objects = new WeakMap(), callbacks = new WeakMap();
    class Foreign {
        [Symbol.toPrimitive]() {
            throw TypeError("opaque JavaScript value; use js->scheme");
        }
    }
    const isForeign = x => (typeof x === "object" || typeof x === "function") && x !== null && values.has(x);
    function wrap(value) {
        const object = value !== null && (typeof value === "object" || typeof value === "function");
        if (object && objects.has(value)) return objects.get(value);
        const foreign = Object.freeze(typeof value === "function"
            ? (...args) => callNative(value, args)
            : new Foreign());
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
    const host = (operation, fn) => fromHost(native(operation, fn));
    function target(value) {
        const obj = toHost(value);
        if (obj === null || obj === undefined) throw TypeError("JavaScript property access on null or undefined");
        return obj;
    }
    function fromHost(value) {
        if (typeof value === "string") return new $text([...value]);
        if (["boolean", "number", "bigint"].includes(typeof value)) return value;
        return wrap(value);
    }
    function callback(fn) {
        if (typeof fn !== "function") throw TypeError("js-callback requires a Scheme procedure");
        if (!callbacks.has(fn)) {
            callbacks.set(fn, (...args) => {
                const result = driver(fn, ...args.map(fromHost));
                return result === undefined ? undefined : toHost(result);
            });
        }
        return callbacks.get(fn);
    }
    function toHost(value) {
        if (isForeign(value)) return unwrap(value);
        if (value instanceof $text) return value.toString();
        if (["boolean", "number", "string"].includes(typeof value)) return value;
        if (typeof value === "bigint") {
            const n = Number(value);
            if (Number.isSafeInteger(n)) return n;
            throw TypeError("JavaScript Number requires a safe exact integer; use scheme->js for BigInt");
        }
        if (typeof value === "function") return callback(value);
        throw TypeError("unsupported Scheme value at JavaScript boundary; convert explicitly");
    }
    function fromScheme(value) {
        if (isForeign(value)) return value;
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
        if (!isForeign(value)) {
            if (value instanceof $text || ["boolean", "number", "bigint", "string"].includes(typeof value))
                return value;
            throw TypeError("js->scheme requires a JavaScript string, boolean, Number or BigInt");
        }
        const raw = unwrap(value);
        if (["string", "boolean", "number", "bigint"].includes(typeof raw)) return fromHost(raw);
        throw TypeError("js->scheme requires a JavaScript string, boolean, Number or BigInt");
    }
    function itemKey(value) {
        const raw = toHost(value);
        if (!["string", "number", "bigint", "symbol"].includes(typeof raw))
            throw TypeError("JavaScript item key must be a string, number or symbol");
        return raw;
    }
    function get(value, k) {
        const obj = target(value);
        return host("property read", () => Reflect.get(Object(obj), k, obj));
    }
    function set(value, k, item) {
        const obj = target(value), raw = toHost(item);
        return host("property write", () => {
            if (!Reflect.set(obj, k, raw)) throw TypeError("property is not writable: " + String(k));
            return undefined;
        });
    }
    function del(value, k) {
        const obj = target(value);
        return host("property delete", () => {
            if (!Reflect.deleteProperty(obj, k)) throw TypeError("property is not deletable: " + String(k));
            return undefined;
        });
    }
    function callNative(raw, args) {
        return host("call", () => Reflect.apply(raw, undefined, args.map(toHost)));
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
        ref: (value, name) => get(value, key(name)),
        refDefault: (value, name, fallback) => {
            const obj = target(value), k = key(name);
            return native("property read", () => Reflect.has(Object(obj), k)
                ? fromHost(Reflect.get(Object(obj), k, obj)) : fallback);
        },
        exists: (value, name) => {
            const obj = target(value), k = key(name);
            return native("property existence", () => Reflect.has(Object(obj), k));
        },
        set: (value, name, item) => set(value, key(name), item),
        delete: (value, name) => del(value, key(name)),
        itemRef: (value, k) => get(value, itemKey(k)),
        itemSet: (value, k, item) => set(value, itemKey(k), item),
        itemDelete: (value, k) => del(value, itemKey(k)),
        method: (value, name) => {
            const obj = target(value), k = key(name);
            return host("method reference", () => {
                const fn = Reflect.get(Object(obj), k, obj);
                if (typeof fn !== "function") throw TypeError("property is not a method: " + k);
                return Function.prototype.bind.call(fn, obj);
            });
        },
        invoke: (value, name, ...args) => {
            const obj = target(value), k = key(name), items = args.map(toHost);
            return host("method call", () => Reflect.apply(Reflect.get(Object(obj), k, obj), obj, items));
        },
        construct: (ctor, ...args) => {
            const raw = unwrap(ctor), items = args.map(toHost);
            return host("construction", () => Reflect.construct(raw, items));
        },
        callback: fn => isForeign(fn) && typeof fn==="function" ? fn : wrap(callback(fn)),
        nullValue: () => wrap(null),
        undefinedValue: () => wrap(undefined),
        isNull: x => isForeign(x) && unwrap(x) === null,
        isUndefined: x => isForeign(x) && unwrap(x) === undefined,
        equal: (a,b) => Object.is(toHost(a), toHost(b)),
        fromScheme, fromNumber, toScheme,
        fromVector: xs => {
            if (!Array.isArray(xs)) throw TypeError("vector->js-array requires a Scheme vector");
            return wrap(xs.map(toHost));
        },
        toVector: x => {
            const raw = unwrap(x);
            return native("array conversion", () => {
                if (!Array.isArray(raw)) throw TypeError("js-array->vector requires a JavaScript array");
                return Array.from(raw, fromHost);
            });
        }
    };
})"""

# The driver returns a native Promise only when a Scheme invocation suspends.
ASYNC_FFI = FFI.replace(
    "return result === undefined ? undefined : toHost(result);",
    "const convert = x => x === undefined ? undefined : toHost(x);\n"
    "                return result instanceof Promise ? result.then(convert) : convert(result);",
).replace("wrap, unwrap, isForeign, assertOperands,",
          "wrap, unwrap, isForeign, assertOperands, fromHost, toHost,")

# Callable native values participate in the same application protocol as
# Scheme procedures. Their raw identity and argument conversion stay in FFI.
def ffi_fragment(cps, asynchronous=False):
    source = ASYNC_FFI if asynchronous else FFI
    if cps:
        source = source.replace(
            "(...args) => callNative(value, args)",
            "(k,...args) => new $bounce(k,[callNative(value,args)])",
        )
    return source + ("($control.invoke)" if cps else "($call)")

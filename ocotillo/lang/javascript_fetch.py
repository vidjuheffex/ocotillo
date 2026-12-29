"""Native Fetch transport with Scheme-owned SRFI 291 records and CPS suspension.

No FFI or futures runtime is needed by a program that only imports Fetch.
The host owns HTTP, streams and abort signals; records, validation, body
ownership and the JSON value representation belong to Scheme.
"""

# Name -> (operation, minimum arity, maximum arity). A None maximum is variadic.
FETCH_OPERATIONS = {
    "fetch": ("fetch", 1, 2),
    "make-request": ("makeRequest", 1, 2),
    "request?": ("isRequest", 1, 1),
    "request-url": ("requestUrl", 1, 1),
    "request-method": ("requestMethod", 1, 1),
    "request-headers": ("requestHeaders", 1, 1),
    "request-clone": ("requestClone", 1, 1),
    "request-body": ("requestBody", 1, 1),
    "request-body-used?": ("requestUsed", 1, 1),
    "request-bytevector": ("requestBytes", 1, 1),
    "request-text": ("requestText", 1, 1),
    "request-json": ("requestJson", 1, 1),
    "request-form-data": ("requestForm", 1, 1),
    "request-signal": ("requestSignal", 1, 1),
    "make-abort-controller": ("makeController", 0, 0),
    "abort-controller?": ("isController", 1, 1),
    "abort-controller-signal": ("controllerSignal", 1, 1),
    "abort!": ("abort", 1, 1),
    "abort-signal?": ("isSignal", 1, 1),
    "abort-signal-aborted?": ("aborted", 1, 1),
    "abort-signal-timeout": ("timeoutSignal", 1, 1),
    "abort-signal-any": ("anySignal", 1, 1),
    "abort-error?": ("isAbortError", 1, 1),
    "timeout-error?": ("isTimeoutError", 1, 1),
    "make-form-data": ("makeForm", 0, 0),
    "form-data?": ("isForm", 1, 1),
    "form-data-append!": ("formAppend", 3, 3),
    "form-data-set!": ("formSet", 3, 3),
    "form-data-delete!": ("formDelete", 2, 2),
    "form-data-ref": ("formRef", 2, 2),
    "form-data-values": ("formValues", 2, 2),
    "form-data->alist": ("formAlist", 1, 1),
    "make-form-file": ("makeFile", 2, 3),
    "form-file?": ("isFile", 1, 1),
    "form-file-name": ("fileName", 1, 1),
    "form-file-type": ("fileType", 1, 1),
    "form-file-bytevector": ("fileBytes", 1, 1),
    "make-headers": ("makeHeaders", 0, 1),
    "headers?": ("isHeaders", 1, 1),
    "headers-ref": ("headerRef", 2, 2),
    "headers-values": ("headerValues", 2, 2),
    "headers-contains?": ("headerContains", 2, 2),
    "headers->alist": ("headerAlist", 1, 1),
    "headers-append!": ("headerAppend", 3, 3),
    "headers-set!": ("headerSet", 3, 3),
    "headers-delete!": ("headerDelete", 2, 2),
    "response?": ("isResponse", 1, 1),
    "response-url": ("responseUrl", 1, 1),
    "response-status": ("responseStatus", 1, 1),
    "response-status-text": ("responseStatusText", 1, 1),
    "response-ok?": ("responseOk", 1, 1),
    "response-redirected?": ("responseRedirected", 1, 1),
    "response-headers": ("responseHeaders", 1, 1),
    "response-body": ("responseBody", 1, 1),
    "response-body-used?": ("responseUsed", 1, 1),
    "response-bytevector": ("responseBytes", 1, 1),
    "response-text": ("responseText", 1, 1),
    "response-json": ("responseJson", 1, 1),
    "response-form-data": ("responseForm", 1, 1),
    "response-clone": ("responseClone", 1, 1),
    "fetch-error?": ("isFetchError", 1, 1),
}
FETCH_PARAMETERS = {
    "fetch-redirect-mode": "redirectMode",
    "fetch-redirect-limit": "redirectLimit",
    "fetch-max-response-bytes": "maxBytes",
}
# Fetch JSON consumers share these SRFI 180 bindings. The standalone target
# does not yet implement the general SRFI 180 port/generator API.
JSON_OPERATIONS = {
    "json-null?": ("isJsonNull", 1, 1),
    "json-error?": ("isJsonError", 1, 1),
    "json-error-reason": ("jsonReason", 1, 1),
}
JSON_PARAMETERS = {
    "json-number-of-character-limit": "jsonChars",
    "json-nesting-depth-limit": "jsonDepth",
}
JSON_UNSUPPORTED = (
    "json-generator", "json-fold", "json-read", "json-lines-read",
    "json-sequence-read", "json-accumulator", "json-write",
)
SUSPENDING = {
    "fetch", "requestBytes", "requestText", "requestJson", "requestForm", "requestClone",
    "responseBytes", "responseText", "responseJson", "responseForm", "responseClone",
}

FETCH = r"""(() => {
    const send=(fn,...args)=>new $bounce(fn,args);
    const text=x=>new $text([...x]);
    const str=x=>{
        if (!(x instanceof $text)) throw TypeError("expected a Scheme string");
        return x.toString();
    };
    const symbol=x=>Symbol.for(x);
    const nonnegative=x=>{
        if (typeof x!=="bigint" || x<0n) throw TypeError("expected a nonnegative exact integer");
        return x;
    };
    const byteLimit=x=>x===false ? false : nonnegative(x);
    const jsonLimit=x=>x===Infinity ? x : nonnegative(x);
    const mode=x=>{
        if (![symbol("follow"),symbol("manual"),symbol("error")].includes(x))
            throw TypeError("expected Fetch redirect mode follow, manual or error");
        return x;
    };
    const parameter=(initial,validate)=>$control.run(
        k=>$control.MAKE_PARAMETER(k,initial,(k,x)=>send(k,validate(x))),x=>x);
    const redirectMode=parameter(symbol("follow"),mode);
    const redirectLimit=parameter(20n,nonnegative);
    const maxBytes=parameter(false,byteLimit);
    const jsonChars=parameter(Infinity,jsonLimit), jsonDepth=parameter(Infinity,jsonLimit);
    class Failure extends $control.SchemeError {
        constructor(message,kind="fetch") { super(text(message)); this.kind=kind; }
    }
    class JsonError extends $control.SchemeError {
        constructor(message) { super(text(message)); }
    }
    const failure=(e,signal=false)=>{
        if (e instanceof $control.SchemeError) return e;
        const reason=signal && signal.native.aborted ? signal.native.reason : e;
        const kind=reason?.name==="TimeoutError" ? "timeout" :
                   reason?.name==="AbortError" ? "abort" : "fetch";
        return new Failure(String(reason?.message ?? reason),kind);
    };
    const wait=(k,promise,signal=false)=>$control.suspend(
        promise.then(value=>({value}),e=>({error:failure(e,signal)})),
        result=>"error" in result ? send($control.RAISE,k,result.error) : send(k,result.value));
    const fail=(k,message)=>send($control.RAISE,k,new Failure(message));
    const require=(x,cls,name)=>{
        if (!(x instanceof cls)) throw TypeError("expected "+name);
        return x;
    };
    const token=/^[!#$%&'*+.^_`|~0-9A-Za-z-]+$/;
    function headerName(x) {
        const s=str(x);
        if (!token.test(s)) throw TypeError("invalid HTTP header name");
        return s.toLowerCase();
    }
    function headerValue(x) {
        const s=str(x);
        if (/[\x00-\x08\x0a-\x1f\x7f]|[^\x00-\xff]/.test(s))
            throw TypeError("invalid HTTP header value");
        return s.replace(/^[ \t]+|[ \t]+$/g,"");
    }
    class HeadersRecord {
        constructor(entries=[],mutable=true) { this.entries=entries; this.mutable=mutable; }
    }
    const headers=x=>require(x,HeadersRecord,"Fetch headers");
    const pairs=xs=>$array(xs).map(x=>{
        if (!(x instanceof $pair)) throw TypeError("expected association list entries");
        return [x.car,x.cdr];
    });
    const alist=xs=>$list(xs.map(([a,b])=>new $pair(text(a),b)));
    function makeHeaders(init=null) {
        return new HeadersRecord(pairs(init).map(([n,v])=>[headerName(n),headerValue(v)]));
    }
    const values=(h,n)=>{
        const name=headerName(n);
        return headers(h).entries.filter(([k])=>k===name).map(([,v])=>v);
    };
    const editable=h=>{
        if (!headers(h).mutable) throw TypeError("fetched response headers are immutable");
        return h.entries;
    };
    function headerAppend(h,n,v) { editable(h).push([headerName(n),headerValue(v)]); }
    function headerSet(h,n,v) {
        const entries=editable(h), name=headerName(n), value=headerValue(v);
        const index=entries.findIndex(([k])=>k===name);
        h.entries=entries.filter(([k])=>k!==name);
        h.entries.splice(index<0 ? h.entries.length : index,0,[name,value]);
    }
    function headerDelete(h,n) {
        const entries=editable(h), name=headerName(n);
        h.entries=entries.filter(([k])=>k!==name);
    }
    function nativeHeaders(h) {
        const result=new Headers();
        for (const [n,v] of h.entries) {
            if (["host","content-length","transfer-encoding"].includes(n))
                throw TypeError("the Fetch transport sets the "+n+" header");
            // Browsers silently ignore these request headers. Do not pretend
            // that a request which asked for them was sent as specified.
            if (typeof document!=="undefined" && (
                /^(?:proxy-|sec-)/.test(n) ||
                ["accept-charset","accept-encoding","access-control-request-headers",
                 "access-control-request-method","connection","cookie","cookie2","date",
                 "expect","keep-alive","origin","referer","set-cookie","te","trailer","upgrade","via",
                 "user-agent"].includes(n) ||
                (["x-http-method","x-http-method-override","x-method-override"].includes(n) &&
                    v.split(",").some(x=>["CONNECT","TRACE","TRACK"].includes(x.trim().toUpperCase())))))
                throw TypeError("browser Fetch controls the "+n+" header");
            result.append(n,v);
        }
        return result;
    }
    function readHeaders(native) {
        const entries=[];
        for (const [n,v] of native.entries()) {
            if (n==="set-cookie" && typeof native.getSetCookie==="function") continue;
            entries.push([n,v]);
        }
        if (typeof native.getSetCookie==="function")
            for (const v of native.getSetCookie()) entries.push(["set-cookie",v]);
        return new HeadersRecord(entries,false);
    }
    class Controller {
        constructor() { this.native=new AbortController(); this.signal=new Signal(this.native.signal); }
    }
    class Signal { constructor(native) { this.native=native; } }
    const signal=x=>require(x,Signal,"Fetch abort signal");
    const controller=x=>require(x,Controller,"Fetch abort controller");
    function timeoutSignal(x) {
        if (!$numbers.isReal(x)) throw TypeError("expected a finite nonnegative real timeout in seconds");
        const seconds=Number($numbers.asInexact($numbers.real(x)));
        if (!Number.isFinite(seconds)||seconds<0 || seconds*1000>2147483647)
            throw RangeError("abort timeout outside JavaScript timer range");
        if (seconds===0) {
            const c=new AbortController();
            c.abort(new DOMException("Fetch timeout","TimeoutError"));
            return new Signal(c.signal);
        }
        return new Signal(AbortSignal.timeout(Math.ceil(seconds*1000)));
    }
    class Form { constructor(entries=[]) { this.entries=entries; } }
    class FileRecord {
        constructor(name,data,type) { this.name=name; this.data=data; this.type=type; }
    }
    const form=x=>require(x,Form,"Fetch form data");
    const file=x=>require(x,FileRecord,"Fetch form file");
    const formValue=x=>x instanceof FileRecord ? x : str(x);
    const schemeValue=x=>typeof x==="string" ? text(x) : x;
    function makeFile(name,data,type=text("application/octet-stream")) {
        if (!(data instanceof Uint8Array)) throw TypeError("expected a Scheme bytevector");
        const mime=str(type);
        if (!/^[^\s/;]+\/[^\s/;]+(?:\s*;[^\r\n]*)?$/.test(mime) || /[^\x20-\x7e]/.test(mime))
            throw TypeError("invalid file content type");
        return new FileRecord(str(name),data.slice(),mime);
    }
    function formSet(f,n,v) {
        const entries=form(f).entries, name=str(n), value=formValue(v);
        const index=entries.findIndex(([k])=>k===name);
        f.entries=entries.filter(([k])=>k!==name);
        f.entries.splice(index<0 ? f.entries.length : index,0,[name,value]);
    }
    function nativeForm(f) {
        const native=new FormData();
        for (const [name,value] of form(f).entries)
            if (typeof value==="string") native.append(name,value);
            else native.append(name,new Blob([value.data],{type:value.type}),value.name);
        return native;
    }
    async function decodeForm(bytes,h) {
        const type=values(h,text("content-type")).join(", ");
        const raw=await new Response(bytes,{headers:{"Content-Type":type}}).formData();
        const entries=[];
        for (const [n,v] of raw.entries()) entries.push([n,typeof v==="string" ? v :
            new FileRecord(v.name,new Uint8Array(await v.arrayBuffer()),v.type)]);
        return new Form(entries);
    }
    function url(x) {
        let target;
        try { target=new URL(str(x)); }
        catch { throw TypeError("Fetch expects an absolute HTTP(S) URL"); }
        if (!["http:","https:"].includes(target.protocol) || target.username || target.password)
            throw TypeError("Fetch expects an HTTP(S) URL without credentials");
        return target.href;
    }
    function method(x) {
        const s=str(x), upper=s.toUpperCase();
        if (!token.test(s)||["CONNECT","TRACE","TRACK"].includes(upper))
            throw TypeError("invalid or forbidden Fetch method");
        return ["DELETE","GET","HEAD","OPTIONS","POST","PUT"].includes(upper) ? upper : s;
    }
    function options(init) {
        const result=new Map();
        for (const [key,value] of pairs(init)) {
            const name=typeof key==="symbol" ? Symbol.keyFor(key) : null;
            if (!["method","headers","body","signal","redirect","redirect-limit","max-response-bytes"].includes(name))
                throw TypeError("unknown or malformed Fetch option");
            if (result.has(name)) throw TypeError("duplicate Fetch option: "+name);
            result.set(name,value);
        }
        return result;
    }
    class RequestRecord {
        constructor(url,method,headers,body,signal,config) {
            Object.assign(this,{url,method,headers,body,signal,config});
        }
    }
    class ResponseRecord {
        constructor(native,limit,signal,h=readHeaders(native.headers)) {
            Object.assign(this,{native,limit,signal,headers:h});
        }
    }
    const request=x=>require(x,RequestRecord,"Fetch request");
    const response=x=>require(x,ResponseRecord,"Fetch response");
    const copyHeaders=h=>new HeadersRecord(headers(h).entries.map(x=>x.slice()));
    class Body {
        constructor(native,multipart=false) { this.native=native; this.multipart=multipart; }
        clone() { return new Body(this.native.clone(),this.multipart); }
    }
    function payload(target,m,h,value) {
        if (value===false) return false;
        if (m==="GET"||m==="HEAD") throw TypeError(m+" requests cannot have a body");
        let body,multipart=false;
        if (value instanceof $text) body=str(value);
        else if (value instanceof Uint8Array) body=value.slice();
        else if (value instanceof Form) {
            if (values(h,text("content-type")).length)
                throw TypeError("form-data generates its own Content-Type");
            body=nativeForm(value);
            multipart=true;
        } else throw TypeError("Fetch body must be a string, bytevector or form data; binary input ports are not supported by JavaScript");
        const native=new Request(target,{method:"POST",body});
        const type=native.headers.get("content-type");
        if (type!==null && !values(h,text("content-type")).length)
            h.entries.push(["content-type",type]);
        return new Body(native,multipart ? type : false);
    }
    function build(input,init) {
        const overrides=options(init), previous=input instanceof RequestRecord ? input : null;
        const target=previous ? previous.url : url(input);
        const get=(n,fallback)=>overrides.has(n) ? overrides.get(n) : fallback;
        const m=method(get("method",text(previous?.method ?? "GET")));
        const fields=get("headers",previous?.headers ?? null);
        const h=fields instanceof HeadersRecord ? copyHeaders(fields) : makeHeaders(fields);
        const s=get("signal",previous?.signal ?? false);
        if (s!==false) signal(s);
        const config=new Map(previous?.config);
        for (const [key,validate] of [["redirect",mode],["redirect-limit",nonnegative],["max-response-bytes",byteLimit]])
            if (overrides.has(key)) config.set(key,validate(overrides.get(key)));
        const b=!previous || overrides.has("body") ? payload(target,m,h,get("body",false)) : previous.body;
        if (b && (m==="GET"||m==="HEAD")) throw TypeError(m+" requests cannot have a body");
        if (b?.multipart && (values(h,text("content-type")).length!==1 ||
                              values(h,text("content-type"))[0]!==b.multipart))
            throw TypeError("multipart Content-Type must match the encoded body");
        return new RequestRecord(target,m,h,b,s,config);
    }
    const used=native=>native!==false && native.bodyUsed;
    const bodyPort=native=>{
        if (native===false || native.body===null) return false;
        throw TypeError("Fetch binary input ports are not supported by the JavaScript target; use text, bytevector, JSON or form-data consumers");
    };
    async function bytes(native,limit=false) {
        if (native===false||native.body===null) return new Uint8Array();
        if (native.bodyUsed) throw new Failure("Fetch body has already been consumed");
        if (limit===false) return new Uint8Array(await native.arrayBuffer());
        const reader=native.body.getReader(), chunks=[];
        let size=0;
        try {
            while (true) {
                const {done,value}=await reader.read();
                if (done) break;
                size+=value.byteLength;
                if (BigInt(size)>limit) {
                    void reader.cancel().catch(()=>{});
                    throw new Failure("decoded response exceeds fetch-max-response-bytes");
                }
                chunks.push(value);
            }
        } finally { reader.releaseLock(); }
        const result=new Uint8Array(size);
        let index=0;
        for (const chunk of chunks) { result.set(chunk,index); index+=chunk.byteLength; }
        return result;
    }
    const decode=raw=>new TextDecoder().decode(raw);
    function parseJSON(source,chars,depth) {
        // JSON.parse on the entire object loses duplicate keys and exact
        // integers. Parse the grammar, delegating only string escapes to it.
        let i=0;
        const error=()=>{throw new JsonError("invalid JSON at character "+i);};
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
            if (source[i]==='"') return text(string());
            if (source[i]==="["||source[i]==="{") {
                if (depth!==Infinity && BigInt(level)>=depth) throw new JsonError("JSON nesting depth limit");
                const object=source[i++]==="{", close=object ? "}" : "]", items=[];
                ws();
                if (source[i]===close) { i++; return object ? null : items; }
                while (true) {
                    ws();
                    if (object) {
                        const key=string(); ws();
                        if (source[i++]!==":") error();
                        items.push(new $pair(symbol(key),value(level+1)));
                    } else items.push(value(level+1));
                    ws();
                    if (source[i]===close) { i++; return object ? $list(items) : items; }
                    if (source[i++]!==",") error();
                }
            }
            for (const [word,result] of [["true",true],["false",false],["null",symbol("null")]])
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
            if (e instanceof RangeError) throw new JsonError("JSON exceeds JavaScript parser depth");
            throw e;
        }
        if (chars!==Infinity && BigInt([...source.slice(0,i)].length)>chars)
            throw new JsonError("JSON character limit");
        ws();
        if (i!==source.length) error();
        return result;
    }
    function consume(k,r,kind,isResponse) {
        const native=isResponse ? response(r).native : request(r).body?.native ?? false;
        const limit=isResponse ? r.limit : false;
        const sgn=isResponse ? r.signal : false;
        const run=(chars=Infinity,depth=Infinity)=>wait(k,(async()=>{
            if (sgn && sgn.native.aborted) throw sgn.native.reason;
            const raw=await bytes(native,limit);
            if (sgn && sgn.native.aborted) throw sgn.native.reason;
            if (kind==="bytes") return raw;
            if (kind==="form") return decodeForm(raw,r.headers);
            const s=decode(raw);
            return kind==="json" ? parseJSON(s,chars,depth) : text(s);
        })(),sgn);
        return kind==="json" ? send(jsonChars,c=>send(jsonDepth,d=>run(c,d))) : run();
    }
    function fetch(k,input,init=null) {
        const r=build(input,init);
        const h=nativeHeaders(r.headers);
        return send(redirectMode,m=>send(redirectLimit,l=>send(maxBytes,b=>{
            const mode=r.config.get("redirect")??m, limit=r.config.get("redirect-limit")??l;
            const max=r.config.get("max-response-bytes")??b;
            if (limit!==20n && mode===symbol("follow"))
                return fail(k,"native Fetch cannot configure redirect-limit (only 20 is supported)");
            if (r.signal && r.signal.native.aborted)
                return send($control.RAISE,k,failure(r.signal.native.reason,r.signal));
            return wait(k,(async()=>{
                const upload=r.body ? await bytes(r.body.native) : undefined;
                const raw=await globalThis.fetch(r.url,{method:r.method,headers:h,body:upload,
                    redirect:Symbol.keyFor(mode),signal:r.signal ? r.signal.native : undefined});
                if (raw.type==="opaqueredirect" || raw.type==="opaque")
                    throw new Failure("browser Fetch does not expose opaque response status, headers or body");
                return new ResponseRecord(raw,max,r.signal);
            })(),r.signal);
        })));
    }
    const result={
        fetch, redirectMode, redirectLimit, maxBytes, jsonChars, jsonDepth,
        makeRequest:(u,init=null)=>{str(u);return build(u,init);},
        isRequest:x=>x instanceof RequestRecord, requestUrl:r=>text(request(r).url),
        requestMethod:r=>text(request(r).method), requestHeaders:r=>request(r).headers,
        requestClone:(k,r)=>{
            request(r);
            if (r.body?.native.bodyUsed) return fail(k,"Fetch body has already been consumed");
            return send(k,new RequestRecord(r.url,r.method,copyHeaders(r.headers),
                r.body ? r.body.clone() : false,r.signal,new Map(r.config)));
        },
        requestBody:r=>bodyPort(request(r).body?.native??false),
        requestUsed:r=>used(request(r).body?.native??false),
        requestSignal:r=>request(r).signal,
        makeController:()=>new Controller(), isController:x=>x instanceof Controller,
        controllerSignal:x=>controller(x).signal, abort:x=>{controller(x).native.abort();},
        isSignal:x=>x instanceof Signal, aborted:x=>signal(x).native.aborted,
        timeoutSignal, anySignal:xs=>new Signal(AbortSignal.any($array(xs).map(x=>signal(x).native))),
        isAbortError:x=>x instanceof Failure && ["abort","timeout"].includes(x.kind),
        isTimeoutError:x=>x instanceof Failure && x.kind==="timeout",
        makeForm:()=>new Form(), isForm:x=>x instanceof Form,
        formAppend:(f,n,v)=>{form(f).entries.push([str(n),formValue(v)]);},
        formSet, formDelete:(f,n)=>{const key=str(n);form(f).entries=f.entries.filter(([k])=>k!==key);},
        formRef:(f,n)=>{const key=str(n),found=form(f).entries.find(([k])=>k===key);return found ? schemeValue(found[1]) : false;},
        formValues:(f,n)=>{const key=str(n);return $list(form(f).entries.filter(([k])=>k===key).map(([,v])=>schemeValue(v)));},
        formAlist:f=>alist(form(f).entries.map(([k,v])=>[k,schemeValue(v)])),
        makeFile, isFile:x=>x instanceof FileRecord,
        fileName:f=>text(file(f).name), fileType:f=>text(file(f).type), fileBytes:f=>file(f).data.slice(),
        makeHeaders, isHeaders:x=>x instanceof HeadersRecord,
        headerRef:(h,n)=>{const v=values(h,n);return v.length ? text(v.join(", ")) : false;},
        headerValues:(h,n)=>$list(values(h,n).map(text)),
        headerContains:(h,n)=>values(h,n).length!==0,
        headerAlist:h=>alist(headers(h).entries.map(([k,v])=>[k,text(v)])),
        headerAppend, headerSet, headerDelete,
        isResponse:x=>x instanceof ResponseRecord,
        responseUrl:r=>text(response(r).native.url), responseStatus:r=>BigInt(response(r).native.status),
        responseStatusText:r=>text(response(r).native.statusText), responseOk:r=>response(r).native.ok,
        responseRedirected:r=>response(r).native.redirected, responseHeaders:r=>response(r).headers,
        responseBody:r=>bodyPort(response(r).native), responseUsed:r=>used(response(r).native),
        responseClone:(k,r)=>{
            response(r);
            if (r.native.bodyUsed) return fail(k,"Fetch body has already been consumed");
            return send(k,new ResponseRecord(r.native.clone(),r.limit,r.signal,r.headers));
        },
        isFetchError:x=>x instanceof Failure,
        isJsonNull:x=>x===symbol("null"), isJsonError:x=>x instanceof JsonError,
        jsonReason:x=>require(x,JsonError,"JSON error").message
    };
    for (const [suffix,type] of [["Bytes","bytes"],["Text","text"],["Json","json"],["Form","form"]]) {
        result["request"+suffix]=(k,r)=>consume(k,r,type,false);
        result["response"+suffix]=(k,r)=>consume(k,r,type,true);
    }
    return result;
})()"""

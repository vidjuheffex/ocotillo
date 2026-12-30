# Fetch, Futures & Executors

Ocotillo provides these networking and concurrency libraries:

- `(srfi 291)` or `(ocotillo fetch)` for HTTP requests, responses and streaming bodies.
- `(ocotillo futures)` for concurrent Scheme computations, including
  operations unrelated to HTTP.
- `(ocotillo executors)` for bounded concurrency and graceful shutdown.
- `(ocotillo workers)` for isolated calls to named Scheme procedures.

[Fetch](#fetch) · [Futures](#futures) · [Executors](#executors) · [Workers](#workers) · [Using them together](#using-them-together)

## Fetch

`(srfi 291)` provides synchronous HTTP(S) requests following the
[SRFI 291 draft](https://srfi.schemers.org/srfi-291/).
`(ocotillo fetch)` re-exports the same bindings, so requests, responses
and parameter settings are shared across both imports. The
request, redirect, and response semantics use the
[WHATWG Fetch snapshot of 30 November 2026](https://fetch.spec.whatwg.org/commit-snapshots/d6b1dec85d149401525a3b0f16fe1022a8733218/)
as the comparison baseline.

### Send JSON

```scheme
(import (scheme base) (srfi 291) (srfi 180))

(define (save-score url score)
  (let ((out (open-output-string)))
    (json-write (list (cons 'score score)) out)
    (let ((r (fetch url
                `((method . "POST")
                  (headers . (("content-type" . "application/json")))
                  (body . ,(get-output-string out))))))
      (if (response-ok? r)
          (response-json r)
          (error "Score upload failed" (response-status r) (response-text r))))))
```

`response-json` is included with `(srfi 291)`. This example imports
`(srfi 180)` to write the outgoing JSON.

### Requests and responses

- `(fetch url-or-request [options])` takes an absolute HTTP(S) URL string or a request
  record. It returns a response record as soon as the final headers arrive.
  Requests default to GET. HTTP statuses, including 404 and 500, are available
  through `response-status`. `response-ok?` recognizes statuses 200 through 299.
  Network and TLS failures raise Scheme exceptions. A failure while reading
  the body reaches the consuming procedure.
- Request and response headers use a headers record with case-insensitive
  names and support for repeated fields. Fetched response headers are
  immutable. Request bodies accept UTF-8 strings, bytevectors, form data, or binary
  input ports. GET and HEAD reject a supplied body.
- `(make-request url [options])` accepts the same options association list
  as `fetch`, but constructs a request without sending it. Unknown and
  duplicate options are errors. The request copies headers and snapshots
  bytevectors and form data. A string body gets a default Content-Type of
  `text/plain;charset=UTF-8`. The caller retains ownership of binary upload
  ports. The transport sets Host, Content-Length and Transfer-Encoding.
- Use `request?`, `request-url`, `request-method`, and `request-headers` to
  inspect requests. Responses provide `response?`, `response-url`,
  `response-redirected?`, `response-status-text`, and `response-headers`.
- `make-headers` accepts an optional association list. `headers-ref` returns
  the combined field value or `#f` when absent. `headers-values` returns
  each value separately. `headers-contains?` tests for presence, even when
  the value is empty. `headers->alist` preserves repeated fields.
  Use `headers?`, `headers-set!`, `headers-append!`, and `headers-delete!`
  to inspect the type or edit request headers.
- Follow redirects by default, up to 20 hops. Support a configurable limit,
  error mode, and manual mode returning the actual redirect response. Apply
  Fetch's method rewriting and removal of credentials on cross-origin
  redirects. For a streamed upload, 303 can discard the body and continue
  with GET. Following the other redirect statuses raises a Fetch error.
- This server-side profile excludes browser CORS enforcement, service
  workers, browser caching, and an automatic cookie store. Manual redirect
  handling and configurable transport limits follow server-side precedents.
  [node-fetch API](https://github.com/node-fetch/node-fetch#api) ·
  [node-fetch differences](https://github.com/node-fetch/node-fetch/blob/main/docs/v3-LIMITS.md) ·
  [Undici compliance](https://github.com/nodejs/undici#specification-compliance)
- In a browser, under Pyodide, urllib3 sends the request through the page.
  The browser enforces CORS, sends its own Accept-Encoding, and follows
  redirects before the response is seen, so the redirect limit, error mode
  and manual mode have no effect there. On the page's main thread the
  request blocks until the whole body has arrived. Live cancellation and
  nonzero timed signals are not supported by this browser adapter.

### Standalone JavaScript target

The same `(ocotillo fetch)` and `(srfi 291)` bindings work in compiled ES
modules. Both imports are discoverable by target-aware `cond-expand` on
Python and JavaScript; applications do not need a conditional import to
select the transport. Both `fetch` and body consumers suspend transparently using the
shared asynchronous CPS driver; the host's native Fetch API performs the
HTTP exchange. They can be used in ordinary procedures or in SRFI 290
futures. Request URLs still require an absolute HTTP(S) URL.

```scheme
(import (scheme base) (ocotillo fetch) (ocotillo futures))

(define (load-data url)
  (response-json (fetch url)))

(await (async (load-data "https://example.com/data")))
```

- Request, response, headers, abort controller/signal and form data/file
  records remain Scheme-owned. String, bytevector and multipart uploads
  are snapshotted; native multipart serialization is used. Buffered
  consumers support text, bytevectors, JSON and form data, with one-shot
  body ownership, cloning, abort and decoded response-size limits.
- JSON uses SRFI 180's Scheme representation (symbol-keyed alists,
  vectors, exact integers and the symbol `null`), including duplicate
  object keys and error predicates and dynamic decoder limits. The
  [SRFI 180 interface](javascript-experiment.md#json) also works independently
  with textual ports, generators and accumulators.
- In-memory binary ports are available for Scheme data. Fetch does not
  connect those ports to network streams.
  Nonempty `request-body` and `response-body` port access and port uploads
  raise explicit errors; a null body returns `#f`. Buffered consumers
  do not block the browser while reading.
- The host controls HTTP policy, redirects, framing, cookies and caching.
  Browser CORS and response-header exposure restrictions still apply.
  Fetched headers preserve only the values exposed by native Headers;
  coalesced repeated fields cannot be recovered (Node's visible
  Set-Cookie values are preserved when available). Explicit transport
  headers which browsers cannot set are rejected.
- Native follow mode uses the host redirect limit of 20; a different
  limit in follow mode raises a Fetch error rather than being ignored.
  Manual redirects work when the host exposes a response; an opaque
  redirect response in a browser raises a Fetch error instead of
  returning invented status or header values.
- Abort timeout arguments are seconds; durations outside the native
  timer range are rejected. Abort of an HTTP request is separate from
  cancelling a Scheme future or a worker.

### Request options

Both constructors take a proper association list with symbol keys.

| Option | Value | Default |
| --- | --- | --- |
| `method` | HTTP method string | `"GET"` |
| `headers` | Headers record or alist | Empty headers |
| `body` | String, bytevector, form data, binary input port, or `#f` | `#f` |
| `signal` | Abort signal or `#f` | `#f` |
| `redirect` | `'follow`, `'manual`, `'error` | `(fetch-redirect-mode)` |
| `redirect-limit` | Nonnegative exact integer | `(fetch-redirect-limit)` |
| `max-response-bytes` | Nonnegative exact integer or `#f` | `(fetch-max-response-bytes)` |

Per-call options override stored request options, which override dynamic
parameter defaults at fetch time. Headers and bodies are replaced rather
than merged. An inherited body retains its one-shot state; replacing it
does not consume the original. The original request's metadata is unchanged.

### URL syntax and origins

Fetch follows the [WHATWG URL Standard, December 8, 2026 revision](https://github.com/whatwg/url/blob/a08ef586d5425254f5555838ab91ef80445b5843/url.bs)
for parsing, serialization, international hostnames, origins and relative
redirect references. It uses the pure-Python `pywhatwgurl` parser.

Initial requests require a URL parseable without a base, with an HTTP or
HTTPS scheme and no nonempty username or password. A validation error
that WHATWG treats as recoverable is not a parse failure. Legacy IPv4
spellings are canonicalized, spaces in paths are escaped, and already
escaped octets need not represent UTF-8. Encoded dot segments participate
in path normalization. IDNA hostnames are converted according to WHATWG URL.
Default ports are omitted; port zero is preserved in metadata but fails
when attempting a network request.

`request-url` includes the serialized fragment. The request target and
`response-url` exclude it. An empty path is serialized as `/`; an
explicit empty query remains distinguishable from an absent query.
Redirects inherit fragments as specified by Fetch. Origins compare
the canonical scheme, host and effective port. Cross-origin redirects
remove Authorization, Cookie and Proxy-Authorization.

The immutable parsed HTTP target is the single source for URL metadata,
origin checks, and connection selection. Pooled connections are used only
when urllib3's encoding step leaves the serialized request target unchanged;
otherwise a direct connection avoids its additional normalization.
Browser networking remains subject to the page's restrictions described above.

### Consuming a body

`request-body` and `response-body` expose a binary port or `#f`. Sending
a request with a body claims it for that send. To repeat a POST, clone it
before the first send. A request with an absent body can be reused.
`request-body-used?`, `request-bytevector`, `request-text`, `request-json`,
and `request-form-data` work like their response counterparts.

Direct port reads and the bytevector, text, and JSON consumers share the
same one-shot body. A whole-body consumer raises if reading has already
started. Reading to EOF releases the connection. Closing a partially read
port discards the remaining response and releases its transport resources.
Whole-body helpers perform that cleanup on errors as well.

Use `response-body-used?` to check consumption, `response-bytevector` to
download bytes, and `response-text` to decode UTF-8. A null body produces
an empty bytevector or string. A JSON parse error satisfies SRFI 180's
`json-error?`. Network, redirect-policy, decoded-size, and consumed-body
failures satisfy `fetch-error?`.

`response-json` is available with the single `(ocotillo fetch)` import. It consumes
the complete decoded body, applies Fetch UTF-8 decoding (including initial BOM
handling), and returns the SRFI 180 representation. Empty input, a second
top-level value, or trailing non-whitespace raises a JSON error. Content-Type
does not gate parsing. Standalone `json-read` deliberately leaves subsequent
input on its port. To send JSON, serialize a Scheme value with `json-write`
and set the request Content-Type to `application/json`.

### Cloning and cancellation

`(request-clone r)` and `(response-clone r)` preserve metadata and give each
copy an independently readable body. Request headers are copied. Stream
cloning is lazy, so cloning a response returns before the server finishes
sending it. A slower reader buffers the bytes its sibling has read. Close
an unused branch to release its buffer. Cloning a used or closed body raises
a Fetch error. [Fetch body cloning](https://fetch.spec.whatwg.org/#concept-body-clone)

```scheme
(import (scheme base) (ocotillo fetch) (ocotillo futures))

(define controller (make-abort-controller))
(define download
  (async
    (response-text (fetch level-url `((signal . ,(abort-controller-signal controller)))))))

;; When the player leaves the loading screen:
(abort! controller)
(guard (e ((abort-error? e) 'cancelled)) (touch download))
```

A signal can govern several requests, their redirects, and their cloned
responses. `abort!` is idempotent and wakes blocked HTTP readers, including
ones waiting for response headers. Aborting during DNS or TLS setup releases
the caller while the connector finishes and closes. Signalled requests use
a dedicated connection; neither signalled nor ordinary native requests
impose a separate fixed connection deadline. Caller-owned upload ports govern
their own blocking reads. An abort error also satisfies `fetch-error?`. Use `abort-controller?`, `abort-signal?`, and
`abort-signal-aborted?` to inspect these objects. `request-signal` returns
the attached signal or `#f`. An explicit signal passed to `fetch` applies
to that call.

`(abort-signal-timeout seconds)` creates a deadline using monotonic elapsed
time. Fractional nonnegative seconds are allowed, and zero returns an
already-aborted signal. The deadline begins at signal creation, covers
redirects and body consumption, and raises a condition satisfying
`timeout-error?`, `abort-error?` and `fetch-error?`.

```scheme
(define controller (make-abort-controller))
(define signal
  (abort-signal-any
    (list (abort-controller-signal controller)
          (abort-signal-timeout 5))))

(guard (e ((timeout-error? e) 'timed-out)
          ((abort-error? e) 'cancelled))
  (response-json (fetch url `((signal . ,signal)))))
```

`abort-signal-any` combines a proper list of signals. The first abort
determines the cause; if several are already aborted, the first in list
order wins. Cancelling one does not cancel the other inputs. An empty
list produces a signal that never aborts.

### Form data

```scheme
(define form (make-form-data))
(form-data-append! form "level" "four")
(form-data-append! form "asset" (make-form-file "tiles.bin" tile-bytes))
(define uploaded (fetch upload-url `((method . "POST") (body . ,form))))
```

Pass a form as the request body to generate a multipart Content-Type with
its matching boundary. Do not supply a Content-Type header with a form-data
body or change the generated header before sending the request.
`form-data-append!` preserves duplicate names.
`form-data-set!` replaces all entries for a name at its first position,
and `form-data-delete!` removes them. `form-data-ref` returns the first
value or `#f`. `form-data-values` returns all values for a name and
`form-data->alist` returns all entries in order.

`(make-form-file filename bytevector [media-type])` snapshots the bytes.
Its media type defaults to `application/octet-stream`; a supplied media type
must have valid HTTP syntax and printable ASCII characters. Read files with
`form-file-name`, `form-file-type`, and `form-file-bytevector`. Use
`form-file?` and `form-data?` to distinguish these values.

`response-form-data` and `request-form-data` consume the body and use its
Content-Type to parse multipart or URL-encoded forms. Text fields decode
as UTF-8. URL-encoded forms split the original bytes into fields, replace
plus signs with spaces, and percent-decode names and values before UTF-8
decoding with replacement (without stripping a BOM), as required by WHATWG
URL. File fields preserve their bytes. Generated boundaries are checked against
the parts. As with HTML multipart encoding, literal percent sequences
`%22`, `%0D` and `%0A` in names and filenames are ambiguous with
escaped quotes and line endings. The decoder interprets these as escapes;
use manually encoded bytes when exact handling of such names is needed.

### Transport

The adapter uses urllib3 with TLS certificate verification, streaming
gzip/deflate decoding, and explicit handling of redirects and connection
cleanup. Connections are selected from immutable WHATWG HTTP targets,
without silently rewriting their origin-form request target. Three Scheme
parameters apply to each new fetch:

| Parameter | Default | Values |
| --- | --- | --- |
| `fetch-redirect-mode` | `'follow` | `'follow`, `'manual`, `'error` |
| `fetch-redirect-limit` | `20` | Nonnegative integer |
| `fetch-max-response-bytes` | `#f` | Nonnegative integer, or `#f` for unlimited |

The response captures the byte limit at fetch time. Both direct port reads
and whole-body helpers count bytes after decompression. Native transport
decodes gzip (including concatenated members) and zlib-wrapped deflate,
including supported coding chains; an unsupported chain remains encoded.
Malformed or incomplete compressed streams raise a Fetch error. Received
Content-Length and Content-Encoding headers are not rewritten. Interim
HTTP statuses are skipped, and protocol upgrades are unsupported.

Native HTTP/1.1 validates message framing before exposing the response.
Identical Content-Length values are accepted (including a combined list);
invalid or conflicting lengths, simultaneous Content-Length and
Transfer-Encoding, and unsupported transfer codings for a response body
raise a Fetch error. Chunked bodies require valid chunk sizes, extensions,
CRLF delimiters and a complete trailer section. Trailers are discarded,
not merged into response headers. Received header values have surrounding
spaces and tabs removed, and obsolete folded lines are unfolded.

```scheme
(define (download-asset url max-bytes)
  (parameterize ((fetch-max-response-bytes max-bytes))
    (response-bytevector (fetch url))))
```

The Scheme integration suite uses loopback HTTP servers to exercise these
behaviors, including credential removal when the origin changes.
[urllib3 streaming](https://urllib3.readthedocs.io/en/stable/advanced-usage.html#streaming-and-i-o) ·
[Fetch conformance tests](https://github.com/web-platform-tests/wpt/tree/master/fetch)

## Futures

`(ocotillo futures)` re-exports the bindings of `(srfi 290)` following the
[proposed revision](https://srfi-email.schemers.org/srfi-290/msg/45823341/).
On desktop, `async` follows the current host scheduler. Without an explicit
host it uses a running asyncio loop, falling back to SRFI 18 workers.
The browser REPL uses JSPI. The standalone [JavaScript compilation target](javascript-experiment.md#futures-and-native-promises)
implements the same futures interface on the native JavaScript event loop,
with explicit Promise adapters and no desktop threads.

### Creating and awaiting futures

```scheme
(import (scheme base) (ocotillo futures))

(define calculation (async (* 6 7)))
(await calculation) ; 42

(define deferred (make-lazy-future (lambda () (+ 20 22))))
(future-ready? deferred) ; #f
(touch deferred)         ; 42
```

| Operation | Purpose |
| --- | --- |
| `async` | Evaluate a body asynchronously and return an eager future. |
| `make-lazy-future` | Defer a thunk until the first demand. |
| `make-eager-future`, `spawn` | Start a thunk eagerly. |
| `await`, `touch` | Return the future's values or raise its exception; optionally time out. |
| `await-all` | Start all lazy futures in a list, then collect one value from each in list order. |
| `future-ready?` | Check completion without waiting or starting a lazy future. |
| `future-on-ready!` | Register a one-shot notification and return a withdrawal procedure. |
| `future?` | Test whether an object is a future. |

`spawn` aliases `make-eager-future` and `await` aliases `touch`. Lazy futures start when demanded by
`await`, `touch` or `await-all`. Both policies inherit parameter bindings at
creation time. Completed outcomes are retained for subsequent waits.

### Desktop thread reuse

When `async` runs on a desktop worker, it shares the same idle thread
cache as `spawn` and `make-eager-future`. An idle thread can run the next
job. If all threads are busy, Ocotillo starts another one. A parent can
therefore wait for a nested future even when every existing worker is
busy. Use [an explicit executor](#executors) to limit concurrency.

Each interpreter currently keeps up to eight idle threads for up to 30
seconds each. These are implementation choices. There is no guarantee
that two jobs will run on the same thread. Each job gets a fresh Scheme
thread identity, its own parameter bindings and a fresh Python context.
Python `threading.local` objects can survive between jobs. Clear any
request-specific thread-local data before returning from a Python callback.

This cache leaves lazy futures, explicit SRFI 18 threads, browser tasks
and event-loop selection unchanged.

### Desktop event loops

A standalone script can [start asyncio with `(run-asyncio main)`](python.md#running-a-standalone-asyncio-program)
from `(ocotillo python)`. The runner lets `main` await SRFI 290 futures
directly and closes the loop when `main` exits.

In a Python application with a running asyncio loop, write the ordinary
Scheme procedure and use `async` to delimit the work that can suspend.

```scheme
(import (scheme base) (srfi 290))

(define (read-result job)
  (+ 1 (await job)))

(define (load-data job)
  (async (read-result job)))
```

When `job` is pending, the loop can run other callbacks. It resumes the
same call once the job finishes. A ready result needs no extra loop turn.
A worker can complete a future from another thread. Scheme parameters
are copied at task creation and local changes survive each wait.

Use `spawn` or `make-eager-future` for blocking desktop work such as
synchronous HTTP or a Python function that waits on a lock. CPU work and
blocking Python calls inside a loop task occupy the loop until they return.
A Qt host can run a signal body on its own event loop and keep producers
on desktop workers. No asyncio loop is required by Qt.

The compiler retains resumable entries in modules importing futures,
including renamed and re-exported bindings. Direct calls use the regular
Python entry. A pending wait cannot suspend arbitrary Python callback stacks
or an independently compiled synchronous library that calls back into Scheme.
Such a wait inside a task raises an error. Return a future across that
boundary and await it back in the Scheme task. Outside a resumable body,
`touch` remains synchronous. A loop thread cannot block waiting on its own
pending task. Python hosts can subscribe with `future-on-ready!` instead.

### Supplying a host scheduler from Scheme

Use `(ocotillo scheduler)` when a desktop application already owns an event
loop. Importing the library does not start a loop or change the current one.
A host supplies three ordinary Scheme procedures. No class is required.

```scheme
(import (scheme base) (ocotillo scheduler) (srfi 290))

(define (make-dispatch enqueue post start-timer)
  (let ((host (make-scheduler enqueue post start-timer)))
    (lambda (thunk)
      (with-scheduler host
        (lambda () (async (thunk)))))))
```

The returned procedure accepts a zero-argument Scheme procedure and returns
a future immediately. The host keeps processing events. Each scheduled
procedure can use `await` and resume on the host thread.

| Argument | What the host provides |
| --- | --- |
| `(enqueue thunk)` | Queue the thunk for a later turn on the owner thread. |
| `(post thunk)` | Queue the thunk on that same thread, safely from **any** thread. |
| `(start-timer seconds thunk)` | Schedule a one-shot callback and return a zero-argument procedure to cancel it. Cancellation must be safe after firing. |

Always queue callbacks, even when called on the owner thread. The scheduler
will ignore late notifications for a completed wait.

`(current-scheduler)` returns the bound host, the running desktop asyncio
loop, or `#f` when neither is present. `(with-scheduler host thunk)` calls
the thunk immediately and returns its values. It restores the previous
binding on return, error or escape. New `async` tasks capture the selected
host. A task already in progress keeps its original loop for resumptions.
Use `async` as shown above to start a resumable task from a synchronous
callback. A binding alone cannot suspend a synchronous caller.

Reactive Qt supplies its own scheduler at signal and mount boundaries.
Rebinding that current scheduler preserves its worker policy. Browser
tasks continue using JSPI. In the browser `current-scheduler` returns
`#f` and `with-scheduler` rejects desktop bindings.

### Supplying a host scheduler from Python

A host binds its scheduler at the point where an event enters Scheme.

For high-frequency callbacks, a host can check `(scheduler-required? proc)`
from `(ocotillo scheduler)` once at registration. A false result means the
compiler proved the body contains no calls, so the host may invoke it
directly. Keep any separate batching, profiling and lifetime management.
Calls through helpers, mutable bindings and unknown Python procedures
conservatively return true. A true result does not predict whether a
particular invocation will suspend.

Importing a library leaves the active event loop alone. An asyncio loop
already satisfies the `ocotillo.scheduler.Scheduler` protocol. A different
host implements three operations on its existing loop.

| Operation | Contract |
| --- | --- |
| `call_soon(callback)` | Queue a zero-argument callback for a later turn on the owner thread. |
| `call_soon_threadsafe(callback)` | Queue it on that thread from any thread, including a worker finishing a future. |
| `call_later(seconds, callback)` | Schedule it once after a relative delay and return a handle with `cancel()`. |

A scheduler created by [`make-scheduler`](#supplying-a-host-scheduler-from-scheme)
also implements this protocol. Ocotillo wraps the Scheme cancellation
procedure in a timer handle for Python.

Callbacks must be queued even if the caller is already on the loop thread.
A signal adapter creates a handler on the owner thread, calls it with
a Scheme thunk for each event and closes it when the owner goes away.

```python
from ocotillo.scheduler import ScheduledHandler

def connect(scheduler, signal, owner, scheme_thunk):
    handler = ScheduledHandler(scheduler, worker_producers=True)
    signal.connect(lambda *_: handler(scheme_thunk))
    owner.destroyed.connect(handler.close)
    return handler
```

The first turn runs immediately. Every subsequent turn re-enters the
same Python context and scheduler. Pass `batch=run_in_batch` when a host
needs to wrap each turn. The wrapper must call its step once synchronously.
Closing the handler on the owner thread withdraws its pending waits and
runs Scheme cleanup. Other waiters can still receive the same result.

By default, `async` bodies queue on the bound host. Reactive Qt selects
`worker_producers=True` so blocking producers can run on workers while the
signal resumes on Qt. A Python host can also use
`with use_scheduler(scheduler):` around calls that create futures. This
binding takes priority over ambient asyncio. `current_scheduler()` reports
the selected host, or `None` for the desktop worker fallback. Both functions
are in `ocotillo.scheduler`. Leaving a scope restores the previous binding.
The context manager alone does not turn an arbitrary Python stack into a
resumable handler.

### Readiness notifications

Ocotillo is testing `future-on-ready!` in `(srfi 290)`. The same procedure is
available through `(ocotillo futures)`. It is outside the published draft.

```scheme
(import (scheme base) (scheme write) (srfi 290)
        (only (srfi 18) make-mutex mutex-lock! mutex-unlock!))

(define delivered (make-mutex))
(define job (async (* 6 7)))
(mutex-lock! delivered)
(define withdraw
  (future-on-ready! job
    (lambda (ready)
      (write (await ready))
      (newline)
      (mutex-unlock! delivered))))

;; Keep this short program alive until the observer has printed 42.
(mutex-lock! delivered)
```

Registration leaves a lazy future dormant. Each registration receives the
future once when it succeeds or fails. The outcome is already available, so
`await` inside the observer can return all values or raise the original
exception. A late observer can run before registration returns.

Call `(withdraw)` to remove just that registration. Repeating the call is
safe. It cannot cancel the job or recall a notification already claimed for
delivery. Waiting for a result does not wait for observers to finish.

Keep observers short and thread-safe. Delivery order, thread and parameter
bindings are unspecified. Send UI work to the event loop. Ocotillo ignores
observer return values and catches observer exceptions so other registrations
and the stored outcome are unaffected. Use `guard` in the observer if you
need to report a failure.

### Timeouts and failures

```scheme
(define job (async (* 6 7)))
(await job 0.1 (lambda () 'pending))
```

On timeout, `touch` and `await` raise an exception by default. If you supply
a timeout thunk, the waiting caller tail-calls it in its own dynamic
environment. It can return any number of values or raise. Neither path
cancels the computation. A later wait can retrieve the result. The timeout may be
a relative number of seconds, an absolute SRFI 18 time object, or `#f` to
wait indefinitely. Even a zero-timeout wait starts a lazy future; polling
with `future-ready?` does not.

Worker exceptions are raised by `await`. If a task fails, `await-all` raises
its error when it reaches that task; other tasks continue running.

See the
[full API reference](https://vidjuheffex.github.io/ocotillo/docs/reference/ocotillo_futures/)
for signatures and binding details.

### Browser scheduling

The browser REPL uses WebAssembly JavaScript Promise Integration (JSPI).
Each task runs on its own stack in the session's interpreter. A task gives
other tasks a turn when it waits for a future, yields, sleeps, waits for a
mutex or suspends for network I/O. Scheme closures share mutable objects.
Tasks inherit parameter bindings at creation and have their own exception
handlers.

Use `(thread-yield!)` from `(srfi 18)` in a long loop if other tasks need
a turn. A loop that repeatedly checks `future-ready?` without yielding can
prevent completion. Timers also need a turn, so a timeout cannot interrupt
a CPU-bound loop. Use [workers](#workers) for parallel computation.

The browser must support JSPI and the host must enter Pyodide on a
suspendable stack. The REPL does this for you. Starting a task or trying
to suspend from an unsupported call raises an error.

## Executors

Use `(ocotillo executors)` to limit concurrent jobs. A suspended browser
task keeps its slot until it finishes. This example reserves
two execution slots and allows up to four more jobs to wait in FIFO order.

```scheme
(import (scheme base) (ocotillo executors) (ocotillo futures))

(call-with-executor (make-bounded-executor 2 4)
  (lambda (pool)
    (await-all
      (map (lambda (n)
             (executor-submit! pool (lambda () (* n n))))
           '(1 2 3 4 5)))))
;; => (1 4 9 16 25)
```

Use `current-executor` to run ordinary eager futures on a pool. This
also applies to helpers that call `async`, `spawn` or `make-eager-future`
without taking a pool argument.

```scheme
(import (scheme base) (ocotillo executors) (srfi 290))

(define (square-later n) (async (* n n)))

(call-with-executor (make-bounded-executor 2)
  (lambda (pool)
    (parameterize ((current-executor pool))
      (await-all (map square-later '(1 2 3 4 5))))))
;; => (1 4 9 16 25)
```

The default `#f` leaves scheduling to the host and runtime. An explicit
pool takes precedence over asyncio and host schedulers for the producer.
The caller still resumes on its own scheduler. Lazy futures keep their
usual demand behavior. Explicit `executor-submit!` uses its pool argument.
Parameterizing selects a pool without taking ownership of its lifetime.

Eager creation raises immediately if the selected executor is closed or
its bounded queue is full. Use `executor-submit!` for timed admission.
Jobs inherit the parameter, so nested eager work uses the same pool.
A worker in a single-slot pool cannot wait indefinitely for another job
queued on that pool. Such a wait raises and the queued job remains accepted.
Timed waits and polls retain their usual behavior. Larger pools can also
stall if every worker waits for queued work. Submit independent jobs from
the caller and collect their results there.

Omit the second bound or use `#f` for an unlimited queue. Use zero for
direct admission only. Pass zero as the third argument of `executor-submit!`
to return `#f` immediately if full. A successful submission returns a future.
The timeout limits admission. Use `await` separately to limit retrieval.
Both waits accept seconds, an absolute SRFI 18 time or `#f` for no deadline.
A queued future stays queued even if you demand it. For example,
`(await job 0 (lambda () 'pending))` returns `pending` while it waits for a
slot. Admission and termination still return `#f` on timeout.

Desktop executors start native job threads on demand, up to the slot
count. An idle thread can run another job until the executor shuts down.
Each job still has a distinct Scheme thread identity, its own exception
context and the parameter bindings captured at submission. Python
`threading.local` data can persist on the underlying thread. Do not assume
a particular thread will run a job. The browser continues to use
cooperative tasks.

An executor with pending readiness observers can start one additional
desktop thread to deliver notifications after releasing execution slots.
Keep observers short because they share that delivery thread.

`executor-shutdown!` closes admission and lets accepted jobs finish.
Further submissions raise. `executor-await-termination!` waits for closure
and publication of every result, including completion of job-worker
cleanup. Observer delivery and observer cleanup may finish later. `call-with-executor` shuts down and waits on
exit, including on an exception or continuation escape. Job failures
are raised when their futures are retrieved.

### Worker-local resources

`(make-worker-local initialize cleanup)` returns a zero-argument procedure.
Define it once, outside the jobs. Calling it on a worker runs `initialize`
on first use and returns that worker's value on subsequent calls.

```scheme
(import (scheme base) (only (scheme bytevector) bytevector-fill!)
        (ocotillo executors) (srfi 290))

(define buffer
  (make-worker-local
    (lambda () (make-bytevector 4096 0))
    (lambda (bytes) (bytevector-fill! bytes 0))))

(call-with-executor (make-bounded-executor 2)
  (lambda (pool)
    (parameterize ((current-executor pool))
      (await-all (list (async (bytevector-length (buffer)))
                       (async (bytevector-length (buffer))))))))
;; => (4096 4096)
```

A desktop pool reuses each thread's values across jobs. Eager background
threads keep theirs until retirement. A dedicated Scheme thread or browser
task has its own values for that single run. Direct calls on the main thread
share values until normal interpreter shutdown. This includes asyncio tasks
and Qt callbacks on that thread. Avoid holding an exclusive resource across
a suspension. No value is copied into a new worker.

If initialization raises, the next call retries. A successful `#f` is cached.
On retirement the owner calls `cleanup` once per initialized value in reverse
order of initialization. Failures are logged and remaining cleanups continue.
A cleanup can use a still-open dependency but cannot initialize a new value.
Keep cleanup synchronous and avoid waiting for the owning pool to terminate.

Use `call-with-executor` when cleanup must finish before returning. Dropping
the getter does not release the resource early. Active daemon jobs at process
exit and threads owned by external hosts have no guaranteed cleanup.

## Workers

The experimental `(ocotillo workers)` library runs named Scheme exports in
reusable, isolated workers. Desktop CPython 3.14 uses subinterpreters.
Desktop Python 3.12 and 3.13 use spawned processes. The browser REPL
uses JSPI and nested Web Workers. Each child loads Pyodide on first use,
so allow for startup time and memory per active worker.

```scheme
(import (scheme base) (ocotillo workers) (ocotillo futures))

(call-with-worker-pool (make-worker-pool 2 4)
  (lambda (pool)
    (let* ((a (worker-submit! pool '(scheme base) '* '(6 7)))
           (b (worker-submit! pool '(scheme base) '+ '(20 5))))
      (await-all (list a b)))))
;; => (42 25)
```

Pass a library name, an exported procedure name and a proper argument list.
Desktop workers use the pool creator's library paths. The browser REPL's workers load
the bundled Scheme libraries and a snapshot of the verified Scheme
packages installed when the pool was created. Each has its own virtual filesystem.
Console definitions, session files and Python packages installed with
micropip stay in the parent. Other apps can [register their own loader](#embedding-browser-workers).

Library state persists between jobs in that worker. A job can run on any
worker. Pass all inputs explicitly, including values that would otherwise
come from caller parameters. Create a fresh pool to pick up source changes.

A submission copies its arguments before returning. Do not mutate them
during submission. Use `worker-transferable?` to check a value. Supported
data includes booleans, numbers, characters, strings, symbols, pairs, lists,
vectors, bytevectors and SRFI 160 numeric vectors. Sharing and cycles within
a snapshot are preserved, subject to serialization limits. Procedures, ports
and arbitrary records cannot cross the boundary. Use trusted libraries only.
Desktop workers share external resources such as the filesystem.

A successful submission returns an ordinary future. Poll with
`future-ready?` or retrieve with `await`. Repeated retrieval returns the same
local objects. Invalid arguments fail in the submitter. Library lookup,
worker exceptions and unsupported results produce failed futures with local
diagnostics.

The optional second constructor argument bounds the backlog. The default
is unlimited. With two slots and four waiting places, six jobs can be
outstanding. An optional final submission timeout limits the wait for space.
Zero returns `#f` if full. A closed pool rejects submissions with an exception.

`worker-shutdown!` closes admission and lets accepted jobs drain.
`worker-cancel-pending!` removes still-queued jobs and returns the count.
Their futures raise on retrieval. Already dispatched work continues. When
replacing a pool, close it, cancel pending jobs and ignore stale results.
`worker-await-termination!` waits for closure and publication of every
outcome. It accepts seconds, an SRFI 18 deadline or `#f` and returns `#f`
on timeout. `call-with-worker-pool` closes and drains on dynamic exit.

When embedding Ocotillo in Python with the process backend, create pools
under the usual `if __name__ == "__main__":` guard in an importable script.

### Embedding browser workers

A Pyodide app supplies a dedicated JavaScript Worker and a loader for each
child. Ocotillo handles the messages, Scheme export lookup, argument and
result copies, errors, reuse and termination. The app needs neither the
REPL nor a top-level Python adapter.

Serve the helper from the same wheel you install in the parent and child.
For example, copy it into the directory containing your app's scripts.

```sh
unzip -p ocotillo_scheme-*.whl ocotillo/browser_workers.js > browser_workers.js
```

Load `browser_workers.js` with a script tag or a side-effect import.
Register the factory on the parent's Pyodide instance before Scheme
creates any pools. Here `appWheelPath` points to the wheel already installed
in `py`. Use a **module worker** for Pyodide 314.0.8. Its loader rejects
classic workers. This example also works with Pyodide 0.27.7.

```js
const wheel = new URL(appWheelPath, location.href).href;
OcotilloWorkers.registerWorkerFactory(
  py,
  size => new Worker("./child.js", { type: "module", name: `scheme-pool-${size}` }),
  size => ({ wheel, size }),
  { startupRetries: 1 }, // Optional. Defaults to zero.
);

const calculate = py.runPython(`
from ocotillo import Session
def calculate():
    session = Session()
    session.eval("""
      (import (scheme base) (ocotillo workers) (ocotillo futures))
      (define answer
        (call-with-worker-pool (make-worker-pool 1)
          (lambda (pool)
            (await (worker-submit! pool '(scheme base) '* '(6 7))))))
    """)
    return session["answer"]
calculate
`);
try {
  console.log(await calculate.callPromising()); // 42
} finally {
  calculate.destroy();
}
```

Use a JSPI-capable entry such as `callPromising` so Scheme can suspend
while waiting. Without registration, `make-worker-pool` raises
`no browser worker host registered` and names the registration function.

In `child.js`, install the handler synchronously. Do the asynchronous
bootstrap inside the loader so the first call waits for the interpreter.

```js
import "./browser_workers.js";
import { loadPyodide } from "./pyodide/pyodide.mjs";

OcotilloWorkers.serveWorker(async ({ wheel }) => {
  const py = await loadPyodide({
    indexURL: new URL("./pyodide/", self.location.href).href,
  });
  await py.loadPackage(wheel);
  // Mount any compiled libraries and application assets here.
  return py;
});
```

For example, after writing compiled modules to `/app` with `py.FS`, run
`py.runPython("from ocotillo import libraries; libraries.configure(prebuilt='/app')")`
before returning the child. Install any dependencies the app needs there too.

- `registerWorkerFactory(py, createWorker, snapshot, options)` registers a host for
  new pools in this interpreter. The optional synchronous `snapshot(size)`
  runs once at pool creation and returns structured-cloneable data.
- `createWorker(size)` synchronously returns one fresh Worker per requested
  child. Both callbacks receive the pool's slot count. Ocotillo starts
  children on demand up to that bound. Each child gets a private copy of
  the pool snapshot. Replacing the registration leaves existing pools alone.
- `serveWorker(load)` calls `load(snapshot)` once per child. The optional
  `startupRetries` setting is a nonnegative safe integer. It allows that
  many extra attempts per job if construction throws or the child reports
  a failure before invoking the export. The pool discards the failed child,
  prefers an idle worker and otherwise starts a replacement with the same
  snapshot. Loaders may run repeatedly, so make initialization safe to repeat.
  Exhaustion fails the original future with the attempt count and last error.
- Scheme errors leave the child available for the next call. Crashes and
  invalid replies discard the child. None of these failures trigger a retry.
  A silent worker can still leave a call pending. Shutdown drains accepted calls.
- The helper enters `ocotillo.browser_workers.invoke_packed(packet)` through
  JSPI. This public child entry takes one opaque packet and returns its
  opaque reply. Use it only on a private, trusted channel between matching
  adapters. Packets contain pickled values. Never accept them from an
  untrusted source or share the Worker's message channel with other code.

## Using them together

SRFI 291 `fetch` and its body readers are synchronous. Wrapping them in
`async` on an asyncio loop would occupy the loop thread. Use `spawn` to
run each request and its body consumer together on a desktop worker.
In the browser REPL, urllib3 uses JSPI to suspend for JavaScript Fetch
and body reads. Other tasks can run during these waits.

```scheme
(import (scheme base) (ocotillo fetch) (ocotillo futures))

(define (fetch-three url-a url-b url-c)
  (await-all (list (spawn (lambda () (response-json (fetch url-a))))
                   (spawn (lambda () (response-json (fetch url-b))))
                   (spawn (lambda () (response-json (fetch url-c)))))))
```

Results are returned in URL order. If only `fetch` runs inside each future,
the results are responses whose bodies have not necessarily been read.
Use an abort controller to cancel an HTTP request; an `await` timeout alone
does not cancel it. In the browser, Fetch is subject to the browser adapter's
CORS, redirect, buffering and cancellation restrictions described above.

;;> Binary64 flonums with IEEE signed-zero, NaN, infinity and subnormal
;;> behavior. Exact-operand fallback for fused multiply-add; remquo uses
;;> three signed quotient bits. Bessel functions use portable series,
;;> asymptotic expansions and recurrence, without a native extension.
;;> Bessel regression cases cover roots, turning points, subnormals, overflow,
;;> orders through 1000 and arguments through 1e308. Extremely large orders
;;> comparable to the argument can still require long recurrence evaluation.
;;> The optional flsubnormal? alias follows the 2026 post-finalization note.
(define-library (srfi 144)
  (export fl-e
          fl-1/e
          fl-e-2
          fl-e-pi/4
          fl-log2-e
          fl-log10-e
          fl-log-2
          fl-1/log-2
          fl-log-3
          fl-log-pi
          fl-log-10
          fl-1/log-10
          fl-pi
          fl-1/pi
          fl-2pi
          fl-pi/2
          fl-pi/4
          fl-2/sqrt-pi
          fl-pi-squared
          fl-degree
          fl-2/pi
          fl-sqrt-2
          fl-sqrt-3
          fl-sqrt-5
          fl-sqrt-10
          fl-1/sqrt-2
          fl-cbrt-2
          fl-cbrt-3
          fl-4thrt-2
          fl-phi
          fl-log-phi
          fl-1/log-phi
          fl-euler
          fl-e-euler
          fl-sin-1
          fl-cos-1
          fl-gamma-1/2
          fl-gamma-1/3
          fl-gamma-2/3
          (rename FL_GREATEST fl-greatest)
          (rename FL_LEAST fl-least)
          (rename FL_EPSILON fl-epsilon)
          (rename FL_FAST_FMA fl-fast-fl+*)
          (rename FL_EXP_ZERO fl-integer-exponent-zero)
          (rename FL_EXP_NAN fl-integer-exponent-nan)
          flonum
          fladjacent
          flcopysign
          (rename make_flonum make-flonum)
          (rename flinteger_fraction flinteger-fraction)
          flexponent
          (rename flinteger_exponent flinteger-exponent)
          (rename flnormalized_fraction_exponent flnormalized-fraction-exponent)
          (rename flsign_bit flsign-bit)
          (rename flonum_q flonum?)
          (rename fl_eq fl=?)
          (rename fl_lt fl<?)
          (rename fl_gt fl>?)
          (rename fl_le fl<=?)
          (rename fl_ge fl>=?)
          (rename flunordered_q flunordered?)
          flmax
          flmin
          (rename flinteger_q flinteger?)
          (rename flzero_q flzero?)
          (rename flpositive_q flpositive?)
          (rename flnegative_q flnegative?)
          (rename flodd_q flodd?)
          (rename fleven_q fleven?)
          (rename flfinite_q flfinite?)
          (rename flinfinite_q flinfinite?)
          (rename flnan_q flnan?)
          (rename flnormalized_q flnormalized?)
          (rename fldenormalized_q fldenormalized?)
          (rename fladd fl+)
          (rename flmul fl*)
          (rename flfma fl+*)
          (rename flsub fl-)
          (rename fldiv fl/)
          flabs
          flabsdiff
          flposdiff
          flsgn
          flnumerator
          fldenominator
          flfloor
          flceiling
          flround
          fltruncate
          flexp
          flexp2
          (rename flexpm1 flexp-1)
          flsquare
          flsqrt
          flcbrt
          flhypot
          flexpt
          fllog
          (rename fllog1p fllog1+)
          fllog2
          fllog10
          (rename make_fllog_base make-fllog-base)
          flsin
          flcos
          fltan
          flasin
          flacos
          flatan
          flsinh
          flcosh
          fltanh
          flasinh
          flacosh
          flatanh
          flquotient
          flremainder
          flremquo
          flgamma
          flloggamma
          (rename flfirst_bessel flfirst-bessel)
          (rename flsecond_bessel flsecond-bessel)
          flerf
          flerfc
          (rename fldenormalized_q flsubnormal?))
  (import (scheme base)
          (only ocotillo.runtime.flonums
                FL_GREATEST FL_LEAST FL_EPSILON FL_FAST_FMA FL_EXP_ZERO FL_EXP_NAN flonum fladjacent flcopysign make_flonum flinteger_fraction flexponent flinteger_exponent flnormalized_fraction_exponent flsign_bit flonum_q fl_eq fl_lt fl_gt fl_le fl_ge flunordered_q flmax flmin flinteger_q flzero_q flpositive_q flnegative_q flodd_q fleven_q flfinite_q flinfinite_q flnan_q flnormalized_q fldenormalized_q fladd flmul flfma flsub fldiv flabs flabsdiff flposdiff flsgn flnumerator fldenominator flfloor flceiling flround fltruncate flexp flexp2 flexpm1 flsquare flsqrt flcbrt flhypot flexpt fllog fllog1p fllog2 fllog10 make_fllog_base flsin flcos fltan flasin flacos flatan flsinh flcosh fltanh flasinh flacosh flatanh flquotient flremainder flremquo flgamma flloggamma flfirst_bessel flsecond_bessel flerf flerfc))
  (include "144.constants.scm"))

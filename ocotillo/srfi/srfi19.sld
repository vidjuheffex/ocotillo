(define-library (srfi 19)
  (import (scheme base) (scheme char) (scheme cxr) (scheme write)
          (scheme read) (srfi 8)
          (only ocotillo.runtime.system_interface clock-ticks clock-resolution local-offset))
  (export
    time? make-time time-type time-second time-nanosecond set-time-type!
    set-time-second! set-time-nanosecond! date? make-date date-nanosecond
    date-second date-minute date-hour date-day date-month date-year
    date-zone-offset time-tai time-utc time-monotonic time-thread time-process
    time-duration copy-time time-resolution current-time time=? time>? time<?
    time>=? time<=? time-difference time-difference! add-duration add-duration!
    subtract-duration subtract-duration! time-tai->time-utc time-tai->time-utc!
    time-utc->time-tai time-utc->time-tai! time-monotonic->time-utc
    time-monotonic->time-utc! time-monotonic->time-tai time-monotonic->time-tai!
    time-utc->time-monotonic time-utc->time-monotonic! time-tai->time-monotonic
    time-tai->time-monotonic! time-tai->date time-utc->date time-monotonic->date
    date->time-utc date->time-tai date->time-monotonic leap-year? date-year-day
    date-week-day date-week-number current-date date->julian-day
    date->modified-julian-day time-utc->julian-day time-utc->modified-julian-day
    time-tai->julian-day time-tai->modified-julian-day
    time-monotonic->julian-day time-monotonic->modified-julian-day
    julian-day->time-utc julian-day->time-tai julian-day->time-monotonic
    julian-day->date modified-julian-day->date modified-julian-day->time-utc
    modified-julian-day->time-tai modified-julian-day->time-monotonic
    current-julian-day current-modified-julian-day date->string string->date)
  (include "19.scm"))

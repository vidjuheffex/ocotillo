;;; emacs-smoke.el --- Exercise the documented Ocotillo Dape configuration -*- lexical-binding: t; -*-

(require 'cl-lib)
(require 'ert)
(require 'dape)
(require 'scheme)

(defconst ocotillo-test-guide
  (expand-file-name "../../docs/debugger.md" (file-name-directory load-file-name)))

(defmacro ocotillo-test-eventually (condition)
  "Wait for CONDITION while allowing real Dape process events to arrive."
  (declare (indent 0))
  `(progn
     (with-timeout (30 (ert-fail (list 'timeout ',condition)))
       (while (not ,condition)
         (accept-process-output nil 0.05)))
     (should ,condition)))

(defun ocotillo-test-write (directory file contents)
  (let ((path (expand-file-name file directory)))
    (with-temp-file path (insert contents))
    path))

(defun ocotillo-test-load-config ()
  ;; Evaluate the actual example in the published documentation.
  (with-temp-buffer
    (insert-file-contents ocotillo-test-guide)
    (re-search-forward "^```elisp$")
    (eval (read (current-buffer)) t)))

(defun ocotillo-test-request (conn command arguments)
  (let (done result failure)
    (dape-request conn command arguments
                  (lambda (body error)
                    (setq result body failure error done t)))
    (ocotillo-test-eventually done)
    (should-not failure)
    result))

(defun ocotillo-test-frame-at (conn file line)
  (when-let* ((frame (dape--current-stack-frame conn)))
    (and (equal (plist-get (plist-get frame :source) :path) file)
         (eql (plist-get frame :line) line)
         frame)))

(ert-deftest ocotillo-dape-included-library ()
  (let* ((root (file-name-as-directory (make-temp-file "ocotillo-dape-" t)))
         (default-directory root)
         (main (ocotillo-test-write
                root "main.scm"
                "(import (scheme base) (scheme write) (scheme process-context) (calc))\n(write (calculate 4))\n(newline)\n(write (cadr (command-line)))\n(newline)\n"))
         (library (ocotillo-test-write
                   root "calc.sld"
                   "(define-library (calc) (export calculate) (import (scheme base))\n  (include \"fragment.scm\"))\n"))
         (fragment (ocotillo-test-write
                    root "fragment.scm"
                    "(define (calculate value)\n  (let ((next-value (+ value 1)))\n    (+ next-value 2)))\n"))
         (buffer (find-file-noselect fragment))
         (process-environment (copy-sequence process-environment))
         (dape-configs (copy-tree dape-configs))
         (dape-start-hook '(dape-repl))
         (dape-stopped-hook nil)
         (dape-update-ui-hook nil)
         (dape-debug t)
         conn)
    (ignore library)
    (setenv "OCOTILLO_PREBUILT" nil)
    (setenv "OCOTILLO_LIBRARY_PATH" nil)
    (setenv "OCOTILLO_BUILD_DIR" (expand-file-name "cache" root))
    (unwind-protect
        (progn
          (ocotillo-test-load-config)
          (should (executable-find "ocotillo"))
          (switch-to-buffer buffer)
          (scheme-mode)
          (goto-char (point-min))
          (forward-line 1)
          (dape-breakpoint-toggle)
          ;; Launch the entry point while visiting the included source.
          (dape (dape--config-eval 'ocotillo
                                  (list :program main :cwd root :args ["sample"])))
          (ocotillo-test-eventually
            (setq conn (dape--live-connection 'stopped t)))
          (ocotillo-test-eventually (ocotillo-test-frame-at conn fragment 2))
          (let* ((frame (dape--current-stack-frame conn))
                 (marker (dape--object-to-marker conn frame)))
            (should (equal (plist-get frame :name) "calculate"))
            (should (eq (marker-buffer marker) buffer))
            (should (= (with-current-buffer buffer
                         (line-number-at-pos (marker-position marker))) 2)))
          (dape-next conn)
          (ocotillo-test-eventually
            (and (dape--live-connection 'stopped t)
                 (ocotillo-test-frame-at conn fragment 3)))
          (let* ((frame (dape--current-stack-frame conn))
                 (body (ocotillo-test-request conn :scopes
                                              (list :frameId (plist-get frame :id))))
                 (scope (cl-find "Locals" (plist-get body :scopes)
                                 :test #'string-equal
                                 :key (lambda (s) (plist-get s :name))))
                 (values (plist-get
                          (ocotillo-test-request
                           conn :variables
                           (list :variablesReference (plist-get scope :variablesReference)))
                          :variables))
                 (value (cl-find "next-value" values :test #'equal
                                 :key (lambda (v) (plist-get v :name)))))
            (should value)
            (should (equal (plist-get value :value) "5")))
          (dape-continue conn)
          (ocotillo-test-eventually (not (dape--live-connection 'parent t)))
          (with-current-buffer "*dape-repl*"
            (should (string-match-p "7\n\"sample\"\n" (buffer-string))))
          (should-not (file-exists-p (expand-file-name "cache" root))))
      (when (dape--live-connection 'parent t)
        (dape-kill (dape--live-connection 'parent t))
        (with-timeout (5)
          (while (dape--live-connection 'parent t)
            (accept-process-output nil 0.05))))
      (dape-breakpoint-remove-all)
      (when (buffer-live-p buffer) (kill-buffer buffer))
      (delete-directory root t))))

;;; emacs-smoke.el ends here

"""Launch policy for Scheme source debugging.

debugpy's file rules apply both to stepping and stack traces, before it
paginates frames. Exclude the installed Ocotillo Python implementation,
not Scheme sources or arbitrary Python dependencies. No step events or
synthetic frames are manufactured here.
"""

from pathlib import PurePath

from ocotillo import package_dir


def configure_launch(message):
    """Set local Scheme-launch defaults, preserving explicit client rules."""
    if message.get("type") != "request" or message.get("command") != "launch":
        return
    args = message.get("arguments", {})
    program = args.get("program")
    program_args = args.get("args", [])
    # Ordinary DAP clients can launch a Scheme entry point directly. The
    # actual debuggee is still Ocotillo's usual command in source mode.
    # Keep the existing explicit module form for clients that need CLI flags.
    if (isinstance(program, str) and PurePath(program).suffix.lower() == ".scm"
            and not args.get("module") and not args.get("code")
            and isinstance(program_args, list)
            and all(isinstance(arg, str) for arg in program_args)
            and not args.get("argsCanBeInterpretedByShell")):
        args.pop("program")
        args["module"] = "ocotillo"
        args["args"] = program_args = ["--source-libraries", "--", program, *program_args]
    if (args.get("module") != "ocotillo" or not isinstance(program_args, list)
            or "--source-libraries" not in program_args):
        return

    # This is our option, not part of debugpy's launch request.
    if args.pop("showRuntimeFrames", False):
        return

    rules = args.get("rules", [])
    if not isinstance(rules, list):
        # Let debugpy report invalid launch configuration normally.
        return
    # The adapter and program must use the same local Python environment.
    # Restrict the rule to this installation's Python implementation; a
    # directory-only filter would also hide its bundled Scheme libraries.
    pattern = str(package_dir().resolve() / "**" / "*.py")
    rule = {"path": pattern, "include": False}
    if rule not in rules:
        args["rules"] = [*rules, rule]

"""Restore the kernel ABI on all functions created by FilPizlonator."""

import re
import sys

s = open(sys.argv[1]).read()
if "pizlonatedFIP" not in s or "filc_stack_overflow_failure" not in s:
    raise SystemExit("missing Fil-C lowering")
# Clang -cc1 -disable-llvm-passes compiles this IR exactly once.
# Also constrain thunks/getters, which have no target-features attribute.
s = re.sub(
    r"^attributes #(\d+) = \{ (.*) \}$",
    lambda m: "attributes #"
    + m[1]
    + " = { noredzone "
    + ("" if '"target-features"' in m[2] else '"target-features"="-sse,-sse2,-mmx,-x87" ')
    + m[2].replace("noredzone ", "")
    + " }",
    s,
    flags=re.M,
)
for line in s.splitlines():
    if line.startswith("define ") and not re.search(r"#\d+ \{$", line):
        raise SystemExit("unrecognized IR function " + line)
print(s)

from datetime import datetime, timezone
import frontmatter
import pytest
from mem.vault import parse

NOW = datetime(2026, 1, 2, tzinfo=timezone.utc)
RAW = """---
project: alpha
author: codex
created: 2026-01-01T10:30:00
expires: 2026-01-08
type: working
status: unverified
---
## Completed
done
## Pending
## Decisions (with reasons)
## Next step
verify
"""


def test_roundtrip():
    post = parse(RAW, now=NOW)
    assert parse(frontmatter.dumps(post)).metadata == post.metadata


@pytest.mark.parametrize("bad", [
    RAW.replace("alpha", "../bad"), RAW.replace("unverified", "confirmed"),
    RAW.replace("author:", "author: gemini\nauthor:"), RAW.replace("2026-01-08", "2026-02-09"),
    RAW.replace("2026-01-08", "2026-01-02"), RAW.replace("author: codex", ""),
    RAW.replace("done", "").replace("verify", ""), RAW + "## Facts (auto)\nlie",
    RAW.replace("working", "[]"), RAW.replace("alpha", "!!python/object:Foo {}"),
])
def test_invalid(bad):
    with pytest.raises(ValueError):
        parse(bad, now=NOW)

"""Discard only the legacy generated labels proved to come from Sc."""
import re

STATIC_ID = re.compile(r"\bSc\s*=\s*(\d+)\b")
SUCCESS_ID = re.compile(r"\bOA\s*(?:==|=)\s*(\d+)\b")
GENERATED_SUCCESS = "Succes requis: "


def legacy_static_labels(expression, names):
    """Leave opaque conditions, real successes, and authored prose alone."""
    def labels(pat):
        return {GENERATED_SUCCESS + names.get(int(i), "#" + i)
                for i in pat.findall(str(expression))}
    return labels(STATIC_ID) - labels(SUCCESS_ID)

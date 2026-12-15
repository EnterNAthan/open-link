"""Text comparison: no case, no accents, whole words. No synonym list on purpose."""

import re
import unicodedata

# Keeps "c++", "c#" and ".net" apart from "c" and "net".
_WORD = re.compile(r"(?:(?<![^\W_])\.)?[^\W_]+[+#]*")


def words(text: str) -> list[str]:
    decomposed = unicodedata.normalize("NFKD", text)
    plain = "".join(char for char in decomposed if not unicodedata.combining(char))
    return _WORD.findall(plain.casefold())


def contains(text: str, value: str) -> bool:
    """True if the words of value appear in text, next to each other and in order."""
    haystack, needle = words(text), words(value)
    size = len(needle)
    return size > 0 and any(
        haystack[start : start + size] == needle for start in range(len(haystack) - size + 1)
    )

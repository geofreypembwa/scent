"""Fuzzy search engine ported from macKali Settings.

This is a Python port of macKali's ``rust/mackali-settings/src/search.rs``.
It keeps the same three structures and scoring rules:

1. A prefix Trie over tokenized titles, metadata, and keywords.
2. Optimal String Alignment (Damerau-Levenshtein) edit distance for typos.
3. Ordered subsequence matching for abbreviations such as ``dck`` -> ``dock``.

Every query token must match somewhere, and hits are ordered by score.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Optional


def tokenize(text: str) -> list[str]:
    lowered = text.lower()
    tokens: list[str] = []
    current: list[str] = []
    for char in lowered:
        if char.isalnum():
            current.append(char)
        elif current:
            tokens.append("".join(current))
            current = []
    if current:
        tokens.append("".join(current))
    return tokens


def damerau_levenshtein(a: str, b: str) -> int:
    """Optimal String Alignment distance (insert, delete, replace, transpose)."""
    left = list(a)
    right = list(b)
    m, n = len(left), len(right)
    if m == 0:
        return n
    if n == 0:
        return m
    if abs(m - n) > 3:
        return abs(m - n)
    dp = [[0] * (n + 1) for _ in range(m + 1)]
    for i in range(m + 1):
        dp[i][0] = i
    for j in range(n + 1):
        dp[0][j] = j
    for i in range(1, m + 1):
        for j in range(1, n + 1):
            cost = 0 if left[i - 1] == right[j - 1] else 1
            value = min(
                dp[i - 1][j] + 1,
                dp[i][j - 1] + 1,
                dp[i - 1][j - 1] + cost,
            )
            if (
                i > 1
                and j > 1
                and left[i - 1] == right[j - 2]
                and left[i - 2] == right[j - 1]
            ):
                value = min(value, dp[i - 2][j - 2] + 1)
            dp[i][j] = value
    return dp[m][n]


def is_subsequence(needle: str, haystack: str) -> bool:
    position = 0
    for char in needle:
        position = haystack.find(char, position)
        if position == -1:
            return False
        position += 1
    return True


@dataclass
class _TrieNode:
    children: dict[str, "_TrieNode"] = field(default_factory=dict)
    docs: list[int] = field(default_factory=list)


@dataclass
class _SearchItem:
    page: str
    group: str
    title: str
    title_lower: str
    title_tokens: list[str]
    meta_tokens: list[str]
    keyword_tokens: list[str]


@dataclass(frozen=True)
class SearchHit:
    id: str
    title: str
    score: int


class SearchIndex:
    """Small in-memory ranked search index."""

    def __init__(self) -> None:
        self._items: list[_SearchItem] = []
        self._ids: list[str] = []
        self._root = _TrieNode()

    def _insert(self, token: str, doc_id: int) -> None:
        node = self._root
        for char in token:
            node = node.children.setdefault(char, _TrieNode())
            if not node.docs or node.docs[-1] != doc_id:
                node.docs.append(doc_id)

    def _lookup_prefix(self, prefix: str) -> list[int]:
        node = self._root
        for char in prefix:
            child = node.children.get(char)
            if child is None:
                return []
            node = child
        return node.docs

    def add(
        self,
        item_id: str,
        title: str,
        *,
        page: str = "",
        group: str = "",
        keywords: Iterable[str] = (),
    ) -> None:
        doc_id = len(self._items)
        title_lower = title.lower()
        title_tokens = tokenize(title)
        meta_tokens = tokenize(page) + tokenize(group)
        keyword_tokens: list[str] = []
        for keyword in keywords:
            keyword_tokens.extend(tokenize(keyword))
        seen: set[str] = set()
        for token in (*title_tokens, *meta_tokens, *keyword_tokens):
            if token not in seen:
                seen.add(token)
                self._insert(token, doc_id)
        self._items.append(
            _SearchItem(
                page=page,
                group=group,
                title=title,
                title_lower=title_lower,
                title_tokens=title_tokens,
                meta_tokens=meta_tokens,
                keyword_tokens=keyword_tokens,
            )
        )
        self._ids.append(item_id)

    def search(self, query: str) -> list[SearchHit]:
        trimmed = " ".join(query.strip().lower().split())
        if not trimmed:
            return []
        tokens = tokenize(trimmed)
        if not tokens:
            return []

        candidates: set[int] = set()
        need_fuzzy_scan = False
        for token in tokens:
            prefix_hits = self._lookup_prefix(token)
            if not prefix_hits:
                need_fuzzy_scan = True
            else:
                candidates.update(prefix_hits)

        if need_fuzzy_scan or not candidates:
            ids: Iterable[int] = range(len(self._items))
        else:
            ids = candidates

        hits: list[tuple[int, SearchHit]] = []
        for doc_id in ids:
            item = self._items[doc_id]
            score = _score_item(item, trimmed, tokens)
            if score is not None:
                hits.append(
                    (
                        doc_id,
                        SearchHit(
                            id=self._ids[doc_id], title=item.title, score=score
                        ),
                    )
                )
        hits.sort(key=lambda pair: (-pair[1].score, len(pair[1].title), pair[1].title))
        return [hit for _doc_id, hit in hits]


def _best_token_score(query: str, tokens: list[str], base_weight: int) -> int:
    best = 0
    q_len = len(query)
    for token in tokens:
        if token == query:
            return base_weight + 40
        if token.startswith(query):
            best = max(best, base_weight + 20)
            continue
        if q_len >= 2 and query in token:
            best = max(best, base_weight)
            continue
        if q_len >= 3:
            max_dist = 2 if q_len >= 6 else 1
            distance = damerau_levenshtein(query, token)
            if distance <= max_dist:
                typo_score = max(base_weight - 20 - distance * 18, 15)
                best = max(best, typo_score)
                continue
            if len(token) > q_len:
                prefix = token[:q_len]
                if damerau_levenshtein(query, prefix) <= 1:
                    best = max(best, max(base_weight - 30, 12))
                    continue
        if q_len >= 3 and is_subsequence(query, token):
            best = max(best, max(base_weight - 45, 10))
    return best


def _score_item(
    item: _SearchItem, full_query: str, query_tokens: list[str]
) -> Optional[int]:
    total = 0
    if item.title_lower == full_query:
        total += 250
    elif item.title_lower.startswith(full_query):
        total += 140
    elif full_query in item.title_lower:
        total += 80
    for token in query_tokens:
        best = max(
            _best_token_score(token, item.title_tokens, 100),
            _best_token_score(token, item.keyword_tokens, 75),
            _best_token_score(token, item.meta_tokens, 55),
        )
        if best <= 0:
            return None
        total += best
    return total

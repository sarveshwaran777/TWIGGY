from __future__ import annotations

import re
from typing import Any, Dict, Tuple


THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
UNCLOSED_THINK_RE = re.compile(r"<think>.*$", re.DOTALL | re.IGNORECASE)

# Explicit self-referential monologue prefixes seen in Qwen3 output when think=false leaks into content.
# Carefully scoped to avoid matching legitimate customer-facing phrasing (e.g. "Okay, here are 3 dishes...").
MONOLOGUE_PREFIX_RE = re.compile(
    r"^(?:"
    r"Hmm,\s*(?:the user|let's|let me|wait|so the user|they want|this is|i need to|i should)[^.!?\n]*(?:[.!?]['\"]*)?\s*"
    r"|(?:Okay|Alright|So|Wait|However),?\s*(?:the (?:user|request|instruction) (?:just |is )?(?:asked|wants|asking|said|says|is to)|let me|let's|i should|note:)[^.!?\n]*(?:[.!?]['\"]*)?\s*"
    r"|(?:According to the rules|As Twiggy,\s*I must:|We are (?:in|to|given)|The user (?:asked|asks|says|wrote|only|wants|mentioned)|The query says|Let me (?:think|check|re-read|recall|phrase|see|figure)|Since we are|Since (?:the user|I'm Twiggy)|Now,\s*the user|First,\s*I (?:need to|should|recall)|Also,\s*the (?:system|instruction)|Important:|The problem:|However,\s*note:|But wait:|The key:|I think the intended meaning|\s*-\s*(?:Answer concisely|Use only|Treat catalog|Rely ONLY|Enforce Allergy|Propose cart))[^\n]*(?:\n|$)"
    r"|(?:Need\s+(?:to|\d+)\b)[^\n]*(?:\n|$)"
    r"|(?:Thinking Process|Internal reasoning|Reasoning)\s*:?[^.!?\n]*(?:[.!?\n]['\"]*)?\s*"
    r"|(?:That's straightforward\.|They (?:just )?want (?:a|an|to)[^.!?\n]*(?:[.!?]['\"]*)?)\s*"
    r")+",
    re.IGNORECASE,
)

# Secondary guard when unclosed meta-reasoning dominates the whole response without </think>
UNCLOSED_META_MARKERS = re.compile(
    r"(?:/no_think|never output internal reasoning|the instruction says|the system says|rely only on verified tool|according to the rules|chain[- ]of[- ]thought|internal reasoning|thinking process|system prompt|developer instruction|the user wants|the query says|let me recall the previous|let me phrase:|budget_inr=|\*checks character count\*|also,\s*must\s+avoid|let's think of\b|\bconstraints\s*:|\bideas\s+for\s+[a-z\s]+dishes|\banother\s+idea\s*:|\bcross-contamination\s+if\s+possible|\blet's\s+pick\s+(?:a|two)\s+dish)",
    re.IGNORECASE,
)

# Extra opening suspicion markers used during buffered streaming before emitting first tokens.
STREAM_SUSPECT_START_RE = re.compile(
    r"^(?:\s)*(?:"
    r"(?:thinking\s*process|internal\s*reasoning|chain\s*of\s*thought|thought|analysis|scratchpad|reasoning)\s*:"
    r"|we\s+are\s+(?:in\s+the\s+role|supposed\s+to|given|instructed|answering|in\s+[a-z]+)"
    r"|the\s+(?:user|query)\s+(?:is\s+asking|just\s+(?:asked|said)|asked|asks|wants|wrote|only|says|mentioned)"
    r"|according\s+to\s+(?:the\s+)?(?:rules|instructions|prompt|guidelines|system)"
    r"|let\s+me\s+(?:think|analyze|re-read|recall|phrase|check\s+the\s+rules)"
    r"|(?:first,\s*i\s+(?:need|should|recall)|now,\s*the\s+user|since\s+i'?m\s+twiggy)"
    r"|need\s+(?:\d+|to)\s+"
    r"|(?:okay|alright|so|wait|hmm)[,:\s]+(?:the\s+(?:user|request|instruction)|let\s+me\s+(?:think|recall|check)|let'?s\s+(?:see|think|check\s+the\s+rules)|i\s+must\s+follow|note:)"
    r"|note\s+to\s+self\s*:"
    r")",
    re.IGNORECASE,
)

SAFE_FILTER_FALLBACK = (
    "I'm ready to help with safe restaurant recommendations, menu checks, and your cart. "
    "What would you like to order?"
)


def sanitize_customer_response(raw_content: Any, thinking_field: Any = None) -> Tuple[str, Dict[str, bool]]:
    """
    Remove internal reasoning (`message.thinking`, <think>...</think>, and obvious chain-of-thought prefixes)
    without stripping legitimate customer-facing answers.
    """
    flags = {
        "had_thinking_field": bool(thinking_field),
        "had_think_tags": False,
        "had_unclosed_think": False,
        "had_monologue_prefix": False,
        "replaced_pure_monologue": False,
    }

    text = str(raw_content or "")
    if THINK_BLOCK_RE.search(text):
        flags["had_think_tags"] = True
        text = THINK_BLOCK_RE.sub("", text)

    # Ollama qwen3 template emits a bare leading `<think>\n`; when it gets trimmed upstream,
    # an unpaired closing `</think>` separates leaked internal reasoning from the real answer.
    low_t = text.lower()
    if "</think>" in low_t:
        flags["had_think_tags"] = True
        end_pos = low_t.rfind("</think>") + len("</think>")
        text = text[end_pos:]

    if "<think>" in text.lower():
        flags["had_think_tags"] = True
        flags["had_unclosed_think"] = True
        text = UNCLOSED_THINK_RE.sub("", text)

    stripped = text.strip()
    m = MONOLOGUE_PREFIX_RE.match(stripped)
    if m:
        flags["had_monologue_prefix"] = True
        remainder = stripped[m.end() :].strip()
        if remainder and not UNCLOSED_META_MARKERS.search(remainder):
            stripped = remainder
        else:
            flags["replaced_pure_monologue"] = True
            stripped = SAFE_FILTER_FALLBACK
    elif UNCLOSED_META_MARKERS.search(stripped):
        flags["had_monologue_prefix"] = True
        flags["replaced_pure_monologue"] = True
        stripped = SAFE_FILTER_FALLBACK

    return stripped, flags


class StreamingThinkFilter:
    """Incremental chunk filter that suppresses <think>...</think> spans during NDJSON streaming."""

    def __init__(self) -> None:
        self._in_think = False
        self._buffer = ""
        self.saw_think = False

    def feed(self, chunk: str) -> str:
        if not chunk:
            return ""
        self._buffer += chunk
        out_parts: list[str] = []

        while self._buffer:
            if self._in_think:
                end_idx = self._buffer.lower().find("</think>")
                if end_idx == -1:
                    # Keep short tail only for partial closing tag detection
                    self._buffer = self._buffer[-8:] if len(self._buffer) > 8 else self._buffer
                    break
                self._in_think = False
                self._buffer = self._buffer[end_idx + len("</think>") :]
            else:
                start_idx = self._buffer.lower().find("<think>")
                close_idx = self._buffer.lower().find("</think>")
                if close_idx != -1 and (start_idx == -1 or close_idx < start_idx):
                    self.saw_think = True
                    out_parts.append(self._buffer[:close_idx])
                    self._buffer = self._buffer[close_idx + len("</think>") :]
                    continue
                if start_idx == -1:
                    # Guard against partial "<think" or "</think" split across chunks
                    partial_pos = self._buffer.rfind("<")
                    if partial_pos != -1:
                        tail_low = self._buffer[partial_pos:].lower()
                        if "<think>".startswith(tail_low) or "</think>".startswith(tail_low):
                            out_parts.append(self._buffer[:partial_pos])
                            self._buffer = self._buffer[partial_pos:]
                            break
                    out_parts.append(self._buffer)
                    self._buffer = ""
                else:
                    self.saw_think = True
                    out_parts.append(self._buffer[:start_idx])
                    self._in_think = True
                    self._buffer = self._buffer[start_idx + len("<think>") :]

        return "".join(out_parts)

    def flush(self) -> str:
        if self._in_think:
            self._buffer = ""
            return ""
        rem = self._buffer
        self._buffer = ""
        return rem


def _has_partial_think_tail(buf: str) -> bool:
    pos = buf.rfind("<")
    if pos == -1:
        return False
    tail = buf[pos:].lower()
    return "<think>".startswith(tail) or "</think>".startswith(tail)


class SafeBufferedStreamFilter:
    """
    Phase C buffered streaming reasoning filter.
    Buffers opening tokens until either `hold_chars` of safe non-reasoning text is validated
    or a closing `</think>` boundary passes. Suppresses `<think>...</think>` even when split
    across NDJSON chunks, and fails closed (`SAFE_FILTER_FALLBACK`) if suspected internal
    reasoning cannot be safely classified before flush.
    """

    def __init__(self, hold_chars: int = 128) -> None:
        self.hold_chars = max(32, hold_chars)
        self._state = "OPENING"  # OPENING | SUSPECTED | SAFE
        self._opening_buf = ""
        self._suspect_buf = ""
        self._in_think_tag = False
        self._safe_filter = StreamingThinkFilter()
        self.emitted_any = False
        self.saw_think = False
        self.stripped_reasoning = False
        self.failed_closed = False

    @property
    def had_filtered_reasoning(self) -> bool:
        return self.saw_think or self.stripped_reasoning or self.failed_closed or self._safe_filter.saw_think

    def _is_suspected_opening(self, text: str) -> bool:
        stripped = text.lstrip()
        if not stripped:
            return False
        if MONOLOGUE_PREFIX_RE.match(stripped):
            return True
        if STREAM_SUSPECT_START_RE.match(stripped):
            return True
        if UNCLOSED_META_MARKERS.search(stripped):
            return True
        return False

    def feed(self, chunk: str) -> str:
        if not chunk:
            return ""

        if self._state == "SAFE":
            out = self._safe_filter.feed(chunk)
            if out:
                self.emitted_any = True
            return out

        out_parts: list[str] = []
        if self._state == "SUSPECTED":
            self._suspect_buf += chunk
        else:
            self._opening_buf += chunk

        # Process state machine deterministically (may transition SUSPECTED -> OPENING -> SAFE)
        while True:
            if self._state == "SUSPECTED":
                low = self._suspect_buf.lower()
                close_idx = low.find("</think>")
                if close_idx != -1:
                    self.saw_think = True
                    self.stripped_reasoning = True
                    remainder = self._suspect_buf[close_idx + len("</think>") :].lstrip()
                    self._suspect_buf = ""
                    self._in_think_tag = False
                    self._state = "OPENING"
                    self._opening_buf = remainder
                    continue
                # Retain only tail if inside giant unclosed think block to bound memory while preserving </think> split checks
                if len(self._suspect_buf) > 4096:
                    self._suspect_buf = self._suspect_buf[-256:]
                break

            if self._state == "OPENING":
                buf = self._opening_buf
                if not buf:
                    break
                low = buf.lower()

                # Unpaired closing </think> (from Ollama leading <think> template omission)
                close_idx = low.find("</think>")
                open_idx = low.find("<think>")
                if close_idx != -1 and (open_idx == -1 or close_idx < open_idx):
                    self.saw_think = True
                    self.stripped_reasoning = True
                    self._opening_buf = buf[close_idx + len("</think>") :].lstrip()
                    continue

                if open_idx != -1:
                    self.saw_think = True
                    self.stripped_reasoning = True
                    before = buf[:open_idx]
                    after = buf[open_idx + len("<think>") :]
                    if before.strip() and not self._is_suspected_opening(before) and not _has_partial_think_tail(before):
                        if len(before) >= self.hold_chars:
                            self._state = "SAFE"
                            safe_out = self._safe_filter.feed(before + "<think>" + after)
                            self._opening_buf = ""
                            if safe_out:
                                self.emitted_any = True
                                out_parts.append(safe_out)
                            break
                    # Otherwise suppress until closing </think>
                    self._state = "SUSPECTED"
                    self._in_think_tag = True
                    self._suspect_buf = after
                    self._opening_buf = ""
                    continue

                if _has_partial_think_tail(buf):
                    break

                if self._is_suspected_opening(buf):
                    self.stripped_reasoning = True
                    self._state = "SUSPECTED"
                    self._suspect_buf = buf
                    self._opening_buf = ""
                    continue

                # Only emit safely once enough opening context is inspected
                if len(buf.lstrip()) < self.hold_chars:
                    break

                # Safe opening verified; switch to mid-stream tag-guarded SAFE mode
                self._state = "SAFE"
                safe_out = self._safe_filter.feed(buf)
                self._opening_buf = ""
                if safe_out:
                    self.emitted_any = True
                    out_parts.append(safe_out)
                break

            break

        return "".join(out_parts)

    def flush(self) -> str:
        if self._state == "SAFE":
            rem = self._safe_filter.flush()
            if rem:
                self.emitted_any = True
            return rem

        if self._state == "SUSPECTED":
            # Suspected reasoning or unclosed <think> never reached </think> -> fail closed
            self._suspect_buf = ""
            self.stripped_reasoning = True
            if not self.emitted_any:
                self.failed_closed = True
                self.emitted_any = True
                return SAFE_FILTER_FALLBACK
            return ""

        # OPENING state on short (< hold_chars) response
        raw = self._opening_buf
        self._opening_buf = ""
        if not raw or not raw.strip():
            return ""

        if _has_partial_think_tail(raw):
            # Incomplete opening/closing think tag treated fail-closed
            cut = raw.rfind("<")
            raw = raw[:cut].strip()
            self.stripped_reasoning = True
            if not raw:
                self.failed_closed = True
                self.emitted_any = True
                return SAFE_FILTER_FALLBACK

        if self._is_suspected_opening(raw):
            self.stripped_reasoning = True
            self.failed_closed = True
            self.emitted_any = True
            return SAFE_FILTER_FALLBACK

        cleaned, flags = sanitize_customer_response(raw)
        if flags.get("had_think_tags") or flags.get("had_unclosed_think") or flags.get("had_monologue_prefix"):
            self.stripped_reasoning = True
        if flags.get("replaced_pure_monologue"):
            self.failed_closed = True
            self.emitted_any = True
            return SAFE_FILTER_FALLBACK

        if cleaned:
            self.emitted_any = True
        return cleaned

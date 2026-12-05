"""
    pygments.review
    ~~~~~~~~~~~~~~~

    Review-mode support for spotting invisible direction control characters.

    Direction control characters (the Unicode bidi controls and the Arabic
    letter mark) are invisible or nearly invisible in most editors, which
    makes them a useful vehicle for malicious source code lookalikes.  This
    module locates every occurrence of those characters in the *original*
    source string and tracks which of them are dropped by the lexer's filter
    chain (currently only the ``gobble`` filter removes characters).

    The character offsets reported here always refer to the original ``code``
    string passed by the caller.  Lexer preprocessing -- BOM removal,
    CRLF/CR normalization, whitespace stripping and tab expansion -- does not
    shift these offsets.

    :copyright: Copyright 2006-2025 by the Pygments team, see AUTHORS.
    :license: BSD, see LICENSE for details.
"""

from pygments.filters import GobbleFilter, TokenMergeFilter
from pygments.lexers import PythonLexer

__all__ = ['REVIEW_CONTROL_CHARACTERS', 'lex_review',
           'review_tokens', 'highlight_review', 'source_line_of']


#: The direction control characters that review mode makes visible.
#:
#: * U+061C ARABIC LETTER MARK
#: * U+200E LEFT-TO-RIGHT MARK and U+200F RIGHT-TO-LEFT MARK
#: * U+202A..U+202E LRE, RLE, PDF, LRO and RLO
#: * U+2066..U+2069 LRI, RLI, FSI and PDI
REVIEW_CONTROL_CHARACTERS = frozenset(
    [0x061C]
    + list(range(0x200E, 0x2010))       # U+200E..U+200F, endpoints included
    + list(range(0x202A, 0x202F))       # U+202A..U+202E, endpoints included
    + list(range(0x2066, 0x206A))       # U+2066..U+2069, endpoints included
)
assert (0x061C in REVIEW_CONTROL_CHARACTERS
        and 0x200E in REVIEW_CONTROL_CHARACTERS
        and 0x200F in REVIEW_CONTROL_CHARACTERS
        and 0x202A in REVIEW_CONTROL_CHARACTERS
        and 0x202E in REVIEW_CONTROL_CHARACTERS
        and 0x2066 in REVIEW_CONTROL_CHARACTERS
        and 0x2069 in REVIEW_CONTROL_CHARACTERS)
assert len(REVIEW_CONTROL_CHARACTERS) == 1 + 2 + 5 + 4  # 12 codepoints

#: U+FEFF BYTE ORDER MARK, stripped from the lexer input during preprocessing.
_BOM = '\ufeff'


def review_label(codepoint):
    """Return the visible placeholder label for a control character."""
    return '[U+%04X]' % codepoint


def _validate(code, lexer):
    """Validate the public ``lex_review`` arguments and filter chain."""
    if not isinstance(code, str):
        raise ValueError('lex_review() code must be a str')
    if type(lexer) is not PythonLexer:
        raise ValueError('lex_review() lexer must be a PythonLexer instance')
    for filter_ in lexer.filters:
        if type(filter_) is TokenMergeFilter:
            continue
        if type(filter_) is GobbleFilter:
            n = filter_.n
            # ``bool`` is an ``int`` subclass; it is not a valid gobble count.
            if type(n) is not int or n < 0:
                raise ValueError(
                    'gobble filter option n must be a non-negative integer')
            continue
        raise ValueError(
            'lex_review() only supports the built-in tokenmerge and gobble '
            'filters; got %r' % (filter_,))


def _preprocess_with_map(lexer, code):
    """Replay `Lexer._preprocess_lexer_input` while remembering, for every
    character of the preprocessed text, the index of the character it came
    from in the original `code`.

    Every preprocessing step either copies a source character one-to-one or
    inserts a synthetic character (the final appended newline), so the map
    contains one entry per preprocessed character.
    """
    source_map = []
    text = code
    offset = 0
    if text.startswith(_BOM):
        text = text[len(_BOM):]
        offset = len(_BOM)

    # CRLF and bare CR are normalized to LF; the LF keeps the position of the
    # CR, so a CRLF sequence counts as exactly one source line break.
    normalized = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == '\r':
            normalized.append('\n')
            source_map.append(offset + i)
            if i + 1 < len(text) and text[i + 1] == '\n':
                # The LF of a CRLF pair is folded into the single LF above.
                i += 2
                continue
            i += 1
        else:
            normalized.append(ch)
            source_map.append(offset + i)
            i += 1
    text = ''.join(normalized)

    if lexer.stripall:
        stripped = text.strip()
    elif lexer.stripnl:
        stripped = text.strip('\n')
    else:
        stripped = text
    if stripped:
        start = text.index(stripped)
    else:
        start = len(text)
    del source_map[start + len(stripped):]
    del source_map[:start]
    text = stripped

    if lexer.tabsize > 0:
        expanded = text.expandtabs(lexer.tabsize)
        extra = []
        col = 0
        for pos, ch in enumerate(text):
            source_pos = source_map[pos]
            if ch == '\t':
                spaces = lexer.tabsize - (col % lexer.tabsize)
                extra.extend([source_pos] * spaces)
                col += spaces
            else:
                extra.append(source_pos)
                if ch == '\n':
                    col = 0
                else:
                    col += 1
        source_map = extra
        text = expanded

    if lexer.ensurenl and not text.endswith('\n'):
        text += '\n'
        # Synthetic newline: point at the end of the source string.
        source_map.append(len(code))

    return text, source_map


def _annotated_stream(lexer, preprocessed, source_map):
    """Lex the preprocessed text and attach the original source offset to
    every character of every token.

    Yields ``(ttype, value, offsets)`` triples where ``offsets`` is a list of
    source offsets with the same length as ``value``.
    """
    for index, ttype, value in lexer.get_tokens_unprocessed(preprocessed):
        offsets = [source_map[index + i] for i in range(len(value))]
        yield ttype, value, offsets


def _apply_token_merge(stream):
    """Replicate `TokenMergeFilter` on the annotated stream."""
    current_type = None
    current_value = None
    current_offsets = None
    for ttype, value, offsets in stream:
        if ttype is current_type:
            current_value += value
            current_offsets.extend(offsets)
        else:
            if current_type is not None:
                yield current_type, current_value, current_offsets
            current_type = ttype
            current_value = value
            current_offsets = list(offsets)
    if current_type is not None:
        yield current_type, current_value, current_offsets


def _apply_gobble(filter_, stream, removed, filter_index, code):
    """Replicate `GobbleFilter` on the annotated stream, recording every
    review control character that the filter eats.
    """
    n = filter_.n
    left = n  # how many characters are still left to gobble
    for ttype, value, offsets in stream:
        # Split value and its offsets along the newline characters.  The
        # newline separators themselves are never gobbled.
        parts = value.split('\n')
        part_offsets = []
        newline_offsets = []
        cursor = 0
        for part in parts:
            part_offsets.append(offsets[cursor:cursor + len(part)])
            cursor += len(part)
            if cursor < len(offsets):
                newline_offsets.append(offsets[cursor])
                cursor += 1

        new_value, left = filter_.gobble(parts[0], left)
        kept = len(new_value)
        eaten = part_offsets[0][:len(part_offsets[0]) - kept]
        for source_offset in eaten:
            if ord(code[source_offset]) in REVIEW_CONTROL_CHARACTERS:
                removed[source_offset] = filter_index
        result_parts = [new_value]
        result_offsets = [part_offsets[0][len(part_offsets[0]) - kept:]]

        for i in range(1, len(parts)):
            new_value, left = filter_.gobble(parts[i], n)
            kept = len(new_value)
            eaten = part_offsets[i][:len(part_offsets[i]) - kept]
            for source_offset in eaten:
                if ord(code[source_offset]) in REVIEW_CONTROL_CHARACTERS:
                    removed[source_offset] = filter_index
            result_parts.append(new_value)
            result_offsets.append(
                part_offsets[i][len(part_offsets[i]) - kept:])

        new_value = '\n'.join(result_parts)
        new_offsets = []
        for i, part_offset in enumerate(result_offsets):
            if i:
                # Restore the newline separator at its original source offset.
                new_offsets.append(newline_offsets[i - 1])
            new_offsets.extend(part_offset)

        if new_value != '':
            yield ttype, new_value, new_offsets


def _run_pipeline(code, lexer):
    """Run the lexer and the (validated) filter chain on annotated tokens.

    Returns ``(entries, surviving, removed)`` where ``entries`` is the list of
    ``(offset, label, removed_by)`` review records in source order,
    ``surviving`` is the annotated token stream to render and ``removed`` maps
    source offsets to the index of the filter that ate the character.
    """
    preprocessed, source_map = _preprocess_with_map(lexer, code)
    stream = _annotated_stream(lexer, preprocessed, source_map)

    removed = {}
    for filter_index, filter_ in enumerate(lexer.filters):
        if type(filter_) is TokenMergeFilter:
            stream = _apply_token_merge(stream)
        else:  # validation guarantees this is a GobbleFilter
            stream = _apply_gobble(filter_, stream, removed, filter_index,
                                   code)

    surviving = list(stream)

    seen = set()
    entries = []
    for offset, ch in enumerate(code):
        codepoint = ord(ch)
        if codepoint not in REVIEW_CONTROL_CHARACTERS:
            continue
        seen.add(offset)
        entries.append((offset, review_label(codepoint), removed.get(offset)))

    # Every removed control character must be one found in the source scan.
    assert set(removed) <= seen

    return entries, surviving, removed


def lex_review(code, lexer):
    """Locate direction control characters in Python source code.

    `code` must be a :class:`str` and `lexer` must be a direct instance of
    the built-in :class:`~pygments.lexers.PythonLexer`.  The lexer's filter
    chain may only contain built-in ``tokenmerge`` filters and ``gobble``
    filters whose ``n`` option is a non-negative integer; filters may be
    omitted, repeated (the same instance may occur more than once) and given
    in any order.  Anything else raises :class:`ValueError`.

    The function returns a list of ``(offset, label, removed_by)`` triples,
    one for every occurrence of a reviewed direction control character, in
    original source order:

    * ``offset`` is the zero-based index of the character in `code`;
    * ``label`` is the visible placeholder ``"[U+XXXX]"`` with uppercase
      hexadecimal digits;
    * ``removed_by`` is the zero-based index, within the filter chain, of the
      filter that deleted the character, or ``None`` if it survived.

    Offsets always refer to the original `code`: BOM removal, CRLF
    normalization, whitespace stripping and tab expansion do not shift them.

    .. sourcecode:: pycon

        >>> from pygments.lexers import PythonLexer
        >>> lexer = PythonLexer()
        >>> lex_review('x = 1 \\u200e\\n', lexer)
        [(6, '[U+200E]', None)]
        >>> lexer.add_filter('gobble', n=1)
        >>> lex_review('\\u200ex = 1\\n', lexer)
        [(0, '[U+200E]', 0)]
    """
    _validate(code, lexer)
    entries, _surviving, _removed = _run_pipeline(code, lexer)
    return entries


def review_tokens(code, lexer):
    """Run the full review pipeline used by the HTML formatter.

    Returns ``(entries, surviving, removed)`` as produced internally by
    :func:`lex_review`, where ``surviving`` is the filtered token stream with
    a source offset attached to each character and ``removed`` maps source
    offsets to the removing filter index.
    """
    _validate(code, lexer)
    return _run_pipeline(code, lexer)


def source_line_of(code, offset):
    """Return the one-based original source line number of `offset`.

    Both ``\\r\\n`` and bare ``\\r`` count as a single line break, so the
    line numbering matches the CRLF-aware numbering used by the formatter.
    """
    line = 1
    i = 0
    while i < offset:
        if code[i] == '\r':
            line += 1
            if i + 1 < len(code) and code[i + 1] == '\n':
                i += 2
                continue
        elif code[i] == '\n':
            line += 1
        i += 1
    return line


def highlight_review(code, lexer, formatter, outfile=None):
    """Render `code` in review mode through an HTML formatter.

    This is the review-mode counterpart of :func:`pygments.highlight`.  It
    lexes the code with the same machinery as :func:`lex_review`, then hands
    the annotated token stream and the review records to the formatter, which
    replaces surviving direction control characters with visible placeholder
    spans and appends one span per deleted character after the code.
    """
    from io import StringIO
    from pygments import format as pygments_format

    _validate(code, lexer)
    entries, surviving, removed = _run_pipeline(code, lexer)
    formatter.set_review_data(code, entries, surviving, removed)
    if outfile is None:
        realoutfile = StringIO()
        pygments_format(surviving, formatter, realoutfile)
        return realoutfile.getvalue()
    pygments_format(surviving, formatter, outfile)
    return None
